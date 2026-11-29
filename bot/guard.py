#!/usr/bin/env python3
"""Red-line guard for the assistant bot (a Claude Code PreToolUse hook).

Before every tool call, Claude Code pipes {"tool_name", "tool_input"} as JSON to this
script. If a red line is hit, it prints a "deny" decision with a plain reason; Claude
gets the reason and picks another way. Otherwise it prints nothing.

Two roles:
- AGENT_ROLE=bot (set by bot/settings.json): every rule applies, writes are allow-listed,
  and any internal error DENIES (fail closed).
- no role (other agents / CI sharing the same hook): only the system-wide rules apply,
  and errors stay silent so scheduled jobs never get stuck.

Honest limits: this is string matching; it cannot stop every determined bypass. Real
isolation is a separate OS user and a token scoped to one repo (see docs/bot.md).
Must run on the macOS system python (3.9): `/usr/bin/python3 -I -S bot/guard.py`.

Config (environment variables, all optional):
  AGENT_WORKSPACE   repo the bot works in (default: the repo containing this file)
  AGENT_OPS         reminder store / logs dir (default: ~/.agent-newsroom/ops)
  OWNER_EMAILS      comma-separated addresses that MAY appear in PII-guarded files
  PII_FILES         regex of workspace files where other people's addresses are refused
                    (default: (^|/)todo\\.md$)
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

HERE = os.path.dirname(os.path.realpath(__file__))
WORKSPACE = os.path.realpath(os.path.expanduser(os.environ.get("AGENT_WORKSPACE") or os.path.dirname(HERE)))
OPS = os.path.realpath(os.path.expanduser(os.environ.get("AGENT_OPS") or "~/.agent-newsroom/ops"))
OWNER_EMAILS = {e.strip().lower() for e in os.environ.get("OWNER_EMAILS", "").split(",") if e.strip()}
PII_FILES = os.environ.get("PII_FILES") or r"(^|/)todo\.md$"

# Bash red lines: (regex, plain reason, applies to everyone?). True = also for non-bot agents.
# Matched against the command with quote characters removed, so git 'push' is still git push.
BASH_RULES = [
    (r"\bgit\s+\$", "no variables as git subcommands", False),
    (r"\bgit\b.*\s(--force(-with-lease)?|-f)\b|\breset\s+--hard\b", "no --force / reset --hard (they overwrite other people's work)", True),
    # git flags that write arbitrary files or run programs; pulling from outside sources
    (r"--output\b|--upload-pack|--receive-pack|\bext::|\s--exec\b|\bgit\b.*\s-c\s*core\.|\bgit\s+config\b(?!\s+(--get|--list|-l)\b)"
     r"|\bgit\s+(pull|fetch|clone|remote\s+add|submodule)\b.*(https?://|git@|ssh://|file://|\s\.\.?(\s|$)|\s/)",
     "git may not write files, run programs, change config or pull from outside sources", False),
    (r"\bgit\s+add\b.*(\s-A\b|\s--all\b|\s\.(\s|$)|\s\*|bot/)", "git add only the files you changed, by path (no -A, --all, ., * or bot/)", False),
    (r"\bgit\s+stash\s+(drop|clear)\b|\bgit\s+branch\s+.*-[dDmM]\b|\bgit\s+commit\b.*--(amend|author|no-verify)\b",
     "no dropping stashes, deleting branches, rewriting commits or skipping hooks", False),
    # pytest runs any conftest.py, pip runs package install code; -c / -e / eval are ad-hoc code
    (r"\bpip3?\s+install\b|\bpython3?\s+-m\s+(pip|pytest)\b|\bpytest\b|\b(python3?|node|ruby|perl|php)\s+(-[a-zA-Z]*[ce]\b|-\s|-$|<<)"
     r"|\b(ba|z|da|k)?sh\s+-[a-zA-Z]*c\b|\beval\b|(^|[;&|(]\s*)(source|\.)\s+\S",
     "no ad-hoc code or package installs (-c, -e, eval, pytest, pip); run the fixed scripts in the repo", False),
    (r"\bgh\s+(repo\s+(edit|delete|archive|create)|api|secret|auth|workflow|release)\b|--visibility", "no changing GitHub settings, reading secrets or logging in", False),
    (r"\bclaude\s+setup-token\b|\b(wrangler|vercel|netlify)\s+(login|secret|deploy)\b", "logins, deploys and keys are for the human", False),
    (r"\bcast\s+(send|publish|wallet|mktx)\b|eth_send(Raw)?Transaction|\bforge\s+script\b.*--broadcast",
     "no on-chain transactions (testnets included)", True),
    (r"\brm\b(?=.*\s-[a-zA-Z]*r)(?=.*\s-[a-zA-Z]*f)|\brm\b.*--recursive|\bfind\b.*\s-(delete|exec|execdir|ok)\b",
     "no bulk deletes (rm -rf, find -delete/-exec); ask the human", False),
    (r"(^|[;&|(]\s*)(printenv|env|set|export\s+-p|declare\s+-x)\s*($|[;&|)])|/proc/self/environ|os\.environ|\bgit\s+credential\b|\bsecurity\s+(find|dump)-",
     "no reading environment variables or the keychain", False),
    (r"\bcurl\b.*(\s-X\s*(POST|PUT|DELETE|PATCH)|\s-X(POST|PUT|DELETE|PATCH)|--request\s+(POST|PUT|DELETE|PATCH)|\s-d\b|--data|\s-F\b|--form|\s-T\b|--upload)",
     "no sending data with curl (read pages with WebFetch)", False),
    (r"\b(curl|http|https)\b.*(\$\(|`)", "no command output inside URLs", False),
    (r"\b(wget|nc|ncat|socat|telnet|scp|sftp|rsync)\b", "no file transfer or raw network tools (read pages with WebFetch)", False),
    # command position only, so the word "mail" in a commit message or argument is fine
    (r"(^|[;&|(`]\s*|\$\(\s*|\b(xargs|exec|command|nohup|sudo|env)\s+)([\w./~-]*/)?(mail|mailx|sendmail)\b|\bosascript\b|\bopen\s+-a\b",
     "no sending mail or driving other apps", True),
    (r"\b(launchctl|crontab)\b|LaunchAgents", "no installing daemons or schedules; ask the human", False),
]
# Secret files (.env.example is a template and allowed). Case-insensitive: macOS treats .ENV as .env.
SECRET_PATHS = (r"(\.env(?!\.example)(\.[\w-]+)?(?=$|[\s\"'/;|&)])|\.e[\w]*[*?\[]|\.ssh(/|\b)|\.aws/|\.config(/|\b)|\.git-credentials|\.netrc|\.gnupg|Keychains"
                r"|\.claude\.json|\bid_rsa\b|\bid_ed25519\b|\bkeystore\b|\.pem\b|\.p12\b"
                r"|channels/telegram/?(?=$|[\s\"'*;|&)])|channels/telegram/\.e|channels/telegram/[*?\[])")
READERS = (r"\b(cat|less|more|head|tail|grep|egrep|fgrep|rg|ag|sed|awk|cut|sort|uniq|jq|cp|mv|ln|tar|zip|diff|cmp|base64|xxd|od|hexdump|strings"
           r"|open|python3?|node|ruby|perl|source|xargs|dd|find|ls)\b")
# Places Bash may not write: the guard and bot scripts, settings, workflows, the registry,
# CLAUDE.md, git internals, shell startup files, daemons, the reminder store.
PROTECTED_WRITE = (r"(bot/|\.claude/|\.github/|config/agents\.yaml|channels/telegram/|agent-newsroom/ops|\.git/|CLAUDE\.md"
                   r"|\.zprofile|\.zshrc|\.zshenv|\.zlogin|\.bash_profile|\.bashrc|\.profile\b|LaunchAgents)")
WRITERS = r"(>|\btee\b|\bcp\b|\bmv\b|\brm\b|\btruncate\b|\bsed\s+-i|\bperl\s+-[a-z]*i|\bgit\s+(checkout|restore|mv|rm)\b|\bln\b|\bchmod\b|\bchflags\b|\bdd\b|\binstall\b|\btouch\b)"
# Edit/Write allow-list for the bot: inside the workspace except these, or a temp dir.
WRITE_DENY_IN_REPO = r"^(\.git|bot|\.github|\.claude)(/|$)|^config/agents\.yaml$|^claude\.md$"
TEMP_DIRS = ("/tmp/", "/private/tmp/", "/private/var/folders/", "/var/folders/")
MAIL_TOOL = r"^mcp__.*(gmail|mail)"
MAIL_READ_OK = r"__(search_threads|get_thread|get_message|list_labels)$"
DRIVE_WRITE = r"^mcp__.*Google_Drive__(share|create|update|copy|trash|delete|request_access)"
BROWSER_WRITE = r"^mcp__claude-in-chrome__(form_input|file_upload|upload_image)$"
BROWSER_NAV = r"^mcp__claude-in-chrome__navigate$"
# Credentials that show up in mail: never into files, chat or URLs.
# Last line: a Taiwan-style national ID and 15-16 digit card numbers; add your country's formats.
SECRET_TEXT = (r"((密碼|password|passwd|pwd|passcode|驗證碼)\s*[:：=是/]?\s*[A-Za-z0-9!@#$%^&*._/-]{4,})"
               r"|\bsk-ant-[A-Za-z0-9_-]{8,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\bgithub_pat_[A-Za-z0-9_]{20,}|\bAKIA[0-9A-Z]{16}\b"
               r"|\b\d{8,10}:[A-Za-z0-9_-]{30,}\b"
               r"|\b[A-Z][12]\d{8}\b|\b(?:\d[ -]?){15,16}\b")
EMAIL = r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+"
OBFUSCATED_EMAIL = r"[\w.%+-]+\s*(\(at\)|\[at\]|＠|\sat\s)\s*[\w-]+\s*(\.|\(dot\)|\[dot\]|\sdot\s)\s*\w+"
TG_SEND = r"^mcp__plugin_telegram_telegram__(reply|edit_message)$"
MAX_BOT_COMMAND = 4000


def deny(reason: str) -> None:
    """Print the decision Claude Code understands, then exit."""
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": f"[red line] {reason}"}}, ensure_ascii=False))
    sys.exit(0)


def git_subcommands(raw: str) -> list:
    """Every git subcommand in the command (skipping -c X / -C X options), word by word.
    No regex here: the old regex backtracked for 20+ seconds on a long run of -c flags."""
    found = []
    for segment in re.split(r"[;&|()\n]+", raw):
        try:
            words = shlex.split(segment)
        except ValueError:
            words = segment.split()
        i = 0
        while i < len(words):
            if os.path.basename(words[i]) == "git":
                i += 1
                while i < len(words) and words[i].startswith("-"):
                    takes_value = words[i] in ("-c", "-C", "--git-dir", "--work-tree", "--namespace", "--exec-path")
                    i += 2 if takes_value else 1
                if i < len(words):
                    found.append(words[i].lower())
            i += 1
    return found


def normalize(path: str) -> str:
    """Real location (expand ~, follow symlinks), NFC, lowercase."""
    real = os.path.realpath(os.path.expanduser(path)) if path else ""
    return unicodedata.normalize("NFC", real).lower()


def bot_write_allowed(target: str) -> bool:
    real = normalize(target)
    if any(real.startswith(prefix) for prefix in TEMP_DIRS):
        return True
    repo = unicodedata.normalize("NFC", WORKSPACE).lower() + "/"
    if not real.startswith(repo):
        return False
    return not re.search(WRITE_DENY_IN_REPO, real[len(repo):], re.IGNORECASE)


def check_url(url: str) -> None:
    """Long segments or secret-shaped strings in a URL look like exfiltration by injected text."""
    parts = urlsplit(url)
    pieces = [p for p in re.split(r"[/?&=#]", parts.path + "?" + parts.query) if p]
    if len(url) > 600 or any(len(p) > 80 for p in pieces):
        deny("URL carries an unusually long segment (possible data exfiltration)")
    if re.search(SECRET_TEXT, unquote(url), re.IGNORECASE):
        deny("URL contains something that looks like a credential")


def check(event: dict) -> None:
    tool = str(event.get("tool_name", ""))
    args = event.get("tool_input") or {}
    bot = os.environ.get("AGENT_ROLE", "") == "bot"
    if tool == "Bash":
        raw = str(args.get("command", ""))
        if bot and len(raw) > MAX_BOT_COMMAND:
            deny("command longer than 4000 characters; split it into steps")
        plain = re.sub(r"\s+", " ", raw).replace("'", "").replace('"', "").replace("\\", "")
        if bot and "push" in git_subcommands(raw) + git_subcommands(plain):
            deny("the bot does not git push; commit locally and let the human (or CI) push")
        for pattern, reason, everyone in BASH_RULES:
            if (bot or everyone) and re.search(pattern, plain, re.IGNORECASE):
                deny(reason)
        if bot and re.search(SECRET_PATHS, plain, re.IGNORECASE) and re.search(READERS, plain, re.IGNORECASE):
            deny("no reading secret files (.env, keys, credentials, the Telegram config folder)")
        if bot and re.search(PROTECTED_WRITE, plain, re.IGNORECASE) and re.search(WRITERS, plain):
            deny("no changing the guard, bot scripts, settings, workflows, agent registry or shell startup files")
        if bot and re.search(SECRET_TEXT, raw, re.IGNORECASE):
            deny("the command contains a password, token, ID or card number")
    elif tool in ("Read", "Grep", "Glob") and bot:
        values = [str(args.get(k, "")) for k in ("file_path", "path", "pattern", "glob")]
        target = " ".join(values + [normalize(v) for v in values[:2] if v])
        if re.search(SECRET_PATHS, target, re.IGNORECASE):
            deny("no reading secret files (.env, keys, credentials, the Telegram config folder)")
    elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        target = str(args.get("file_path", "") or args.get("notebook_path", ""))
        if bot and not bot_write_allowed(target):
            deny("the bot only writes inside the workspace (not bot/, .git, .github, .claude, CLAUDE.md, config/agents.yaml) or a temp dir")
        if bot and re.search(SECRET_PATHS, target, re.IGNORECASE):
            deny("no writing secret files")
        text = json.dumps(args, ensure_ascii=False)
        if re.search(SECRET_TEXT, text, re.IGNORECASE):
            deny("the content has a password, token, ID or card number; write 'credentials in the original mail' instead")
        if re.search(PII_FILES, target):
            others = [m for m in re.findall(EMAIL, text) if m.lower() not in OWNER_EMAILS]
            if others or re.search(OBFUSCATED_EMAIL, text, re.IGNORECASE):
                deny("no other people's email addresses in this file; name the organization instead")
    elif re.search(MAIL_TOOL, tool, re.IGNORECASE):
        if not re.search(MAIL_READ_OK, tool):
            deny("mail is read-only: no send, reply, forward, drafts, labels, delete or attachment download")
    elif re.search(TG_SEND, tool):
        if re.search(SECRET_TEXT, json.dumps(args, ensure_ascii=False), re.IGNORECASE):
            deny("the message has a password, token, ID or card number; say 'see the original mail' instead")
    elif bot and re.search(DRIVE_WRITE, tool):
        deny("Drive is read-only")
    elif bot and re.search(BROWSER_WRITE, tool):
        deny("the browser is read-only: no forms, no uploads")
    elif bot and (tool == "WebFetch" or re.search(BROWSER_NAV, tool)):
        check_url(str(args.get("url", "")))
    elif bot and tool == "WebSearch":
        if re.search(SECRET_TEXT, str(args.get("query", "")), re.IGNORECASE):
            deny("the search query contains something that looks like a credential")


def main() -> None:
    bot = os.environ.get("AGENT_ROLE", "") == "bot"
    try:
        check(json.loads(sys.stdin.read() or "{}"))
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        if bot:
            deny("the guard hit an error, so it blocks; try a simpler command")


if __name__ == "__main__":
    main()
