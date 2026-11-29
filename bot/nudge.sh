#!/bin/zsh
# Proactive messages for the assistant bot: types an instruction into the bot's tmux pane,
# the bot does it and messages the owner on Telegram.
#
# Lessons built in (see docs/bot.md):
#   - type ONLY into an idle, empty input box (allow-list of what "idle" looks like); anything
#     unrecognized counts as "not idle" -> we send late, never mis-click a permission menu
#   - delivery is confirmed by finding a random tag in the bot's transcript, not by "keys sent"
#   - one sender at a time (lock file); no sending while the network is down
#   - morning/evening briefs are sent once per day, and a missed morning brief is sent late
#
# Usage: zsh bot/nudge.sh            # auto: morning brief 08:30-17:59, evening brief 21:00-23:59 (once each)
#        zsh bot/nudge.sh morning|evening|test
#        zsh bot/nudge.sh raw "<message>"   # used by remind.py
# Exit: 0 delivered (or nothing to do); 1 not sent (bot busy/dialog/not running/offline); 2 typed but unconfirmed.
# Lives in bot/: launchd runs it outside the guard, so the guard forbids the bot from editing bot/.
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
zmodload zsh/system

HERE="${0:A:h}"
WORKSPACE="${AGENT_WORKSPACE:-${HERE:h}}"
SESSION="${BOT_SESSION:-assistant}"
OPS="${AGENT_OPS:-$HOME/.agent-newsroom/ops}"
STATE="$OPS/state"
LOG="$OPS/logs/nudge.log"
# Claude Code stores transcripts under ~/.claude/projects/<path with non-alphanumerics replaced by ->
TRANSCRIPTS="${AGENT_TRANSCRIPTS:-$HOME/.claude/projects/${WORKSPACE//[^A-Za-z0-9]/-}}"
mkdir -p "$STATE" "$OPS/logs"

log() { print -r -- "$(date '+%F %T') $*" >> "$LOG"; }

KIND="${1:-auto}"
NOWM=$(( 10#$(date +%H) * 60 + 10#$(date +%M) ))
TODAY=$(date +%F)
if [[ "$KIND" == auto ]]; then
  if (( NOWM >= 510 && NOWM < 1080 )) && [[ ! -e "$STATE/morning-$TODAY" ]]; then KIND=morning
  elif (( NOWM >= 1260 )) && [[ ! -e "$STATE/evening-$TODAY" ]]; then KIND=evening
  else exit 0
  fi
fi

TO='Send it with the Telegram reply tool to the owner (the allowFrom chat in ~/.claude/channels/telegram/access.json).'
case "$KIND" in
  morning)
    LATE=""; (( NOWM >= 660 )) && LATE=" (this is a LATE morning brief; say so in the first line)"
    MSG="[scheduler: morning brief, not a Telegram message]${LATE} 0) git pull --rebase (if it fails, use the local copy and say so). 1) Follow the 'Morning brief' section of your rules. 2) Run python3 bot/remind.py brief and add reminders for anything with a deadline that has none. 3) If $OPS/logs/watchdog.log shows failures or restarts in the last day, add a warning line. Max 8 lines, overdue/today/tomorrow first. ${TO} Nothing new: send one line saying so. Never send mail." ;;
  evening)
    MSG="[scheduler: evening brief, not a Telegram message] git pull --rebase, then follow the 'Evening brief' section of your rules and python3 bot/remind.py list for tomorrow. Max 5 lines, tomorrow's deadlines first. ${TO} Never send mail." ;;
  test)
    MSG="[scheduler: test, not a Telegram message] ${TO} Content, one line: 'Proactive message test: I will brief you at 08:30 and 21:00.' Do nothing else." ;;
  raw)
    MSG="${2:-}"; [[ -z "$MSG" ]] && { log "failed: raw without a message"; exit 1; } ;;
  *) log "unknown kind: $KIND"; exit 1 ;;
esac

STAMP="$STATE/$KIND-$TODAY"
if [[ "$KIND" == (morning|evening) && -e "$STAMP" ]]; then log "skip: $KIND already sent today"; exit 0; fi

# one nudge at a time (reminders and briefs are separate schedules); zsh flock does not create the file
: >> "$STATE/nudge.lock"
if ! zsystem flock -t 2100 "$STATE/nudge.lock"; then log "failed: $KIND could not get the lock"; exit 1; fi

claude_pid() { pgrep -f '^claude --settings .*bot/settings\.json' | head -1; }
BUSY='esc to interrupt|Esc to cancel|Enter to confirm|Do you want|❯ *[0-9]+\.|\(esc\)|Tab to amend'

# Allow-list: process up, no menu/dialog, not running, and the bottom of the screen is exactly
# "─── / ❯ empty input / ─── / mode line". Unknown screens count as busy.
is_idle() {
  local cp scr bottom box
  tmux has-session -t "$SESSION" 2>/dev/null || return 1
  cp=$(claude_pid); [[ -n "$cp" ]] || return 1
  scr=$(tmux capture-pane -pt "$SESSION")
  print -r -- "$scr" | tail -8 | grep -q -E "$BUSY" && return 1
  bottom=$(print -r -- "$scr" | grep -v -E '^[[:space:]]*$' | tail -4)
  [[ "$(print -r -- "$bottom" | sed -n 1p)" == ─* ]] || return 1
  [[ "$(print -r -- "$bottom" | sed -n 2p)" == ❯* ]] || return 1
  # the input box must be empty; dim text (ESC[2m) is Claude Code's own suggestion ("ghost text"), not typing
  box=$(tmux capture-pane -ept "$SESSION" | grep '❯' | tail -1 | LC_ALL=C sed -E $'s/\x1b\\[2m.*\x1b\\[(0|22)m//; s/\x1b\\[[0-9;]*m//g')
  box="${box#*❯}"; box="${box//$'\xc2\xa0'/}"; box="${box//[[:blank:]]/}"
  [[ -z "$box" ]] || return 1   # someone is typing: wait, never clear their text
  [[ "$(print -r -- "$bottom" | sed -n 3p)" == ─* ]] || return 1
  print -r -- "$bottom" | sed -n 4p | grep -q -E '⏵⏵|shift\+tab|for shortcuts' || return 1
}

# Our own leftover (typed but Enter never pressed) is recognizable by its [nudge- tag; only then clear it
own_leftover() {
  local scr box
  scr=$(tmux capture-pane -pt "$SESSION" 2>/dev/null) || return 1
  print -r -- "$scr" | tail -8 | grep -q -E "$BUSY" && return 1
  box=$(print -r -- "$scr" | awk '/^─/{n++; buf[n]=""; next} {buf[n]=buf[n] $0} END{print buf[n-1]}')
  [[ "$box" == *'[nudge-'* ]]
}
if own_leftover; then tmux send-keys -t "$SESSION" C-u; log "cleared our own unsent nudge text"; sleep 1; fi

for i in {1..30}; do
  is_idle && break
  (( i == 30 )) && { log "failed: $KIND waited 30 min for an idle input box"; exit 1; }
  sleep 60
done

if ! nc -z -G 5 api.anthropic.com 443 >/dev/null 2>&1; then log "skip: $KIND network not up yet"; exit 1; fi

# letters only: if a menu pops up at the last moment, the tag cannot select option 1 or 2
TAG="[nudge-$(LC_ALL=C tr -dc 'a-z' < /dev/urandom | head -c 10)]"
is_idle || { log "failed: $KIND screen changed before sending"; exit 1; }
tmux send-keys -t "$SESSION" -l -- "${MSG} ${TAG}"
sleep 1
if print -r -- "$(tmux capture-pane -pt "$SESSION")" | tail -8 | grep -q -E "$BUSY"; then
  log "failed: $KIND a dialog appeared after typing; Enter not pressed ${TAG}"; exit 1
fi
tmux send-keys -t "$SESSION" Enter

# delivered = the tag shows up in the bot's transcript within 90 s
for i in {1..18}; do
  sleep 5
  if grep -qF -- "$TAG" $TRANSCRIPTS/*.jsonl(Nom[1,3]) 2>/dev/null; then
    [[ "$KIND" == (morning|evening) ]] && touch "$STAMP"
    log "delivered $KIND ${TAG}"
    : > "$STATE/undelivered"
    exit 0
  fi
done
log "failed: $KIND typed but ${TAG} not in the transcript after 90 s"
# leave a marker for watchdog.sh: same claude still deaf after 3 min -> restart it
print -r -- "$(date +%s) $(claude_pid)" > "$STATE/undelivered"
exit 2
