#!/bin/bash
# Start the assistant bot: a long-running Claude Code in tmux, connected to Telegram.
# Usage: bash bot/start.sh          Watch: tmux attach -t assistant   (detach: Ctrl+B then D)
# Every claude exit is logged with its exit code; 5 exits within 10 minutes -> wait 5 minutes.
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$HOME/.bun/bin:$PATH"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(dirname "$DIR")"
WORKSPACE="${AGENT_WORKSPACE:-$REPO}"
SESSION="${BOT_SESSION:-assistant}"
OPSLOG="${AGENT_OPS:-$HOME/.agent-newsroom/ops}/logs"

# One bot token = one poller. A second instance gets 409 Conflict, so never start twice.
if tmux has-session -t "$SESSION" 2>/dev/null; then
  echo "already running (tmux session ${SESSION}). Watch: tmux attach -t $SESSION"; exit 0
fi
for need in tmux claude bun python3 git; do
  command -v "$need" >/dev/null 2>&1 || { echo "missing: ${need} (see docs/bot.md, setup)"; exit 1; }
done
[ -f "$DIR/settings.json" ] || { echo "copy bot/settings.example.json to bot/settings.json and replace __REPO__ (docs/bot.md)"; exit 1; }
[ -f "$DIR/rules.txt" ] || { echo "copy bot/rules.example.txt to bot/rules.txt and edit it (docs/bot.md)"; exit 1; }
[ -f "$HOME/.claude/channels/telegram/.env" ] || [ -n "${TELEGRAM_BOT_TOKEN:-}" ] || { echo "save the bot token first (docs/bot.md, step 3)"; exit 1; }

cd "$WORKSPACE" || exit 1
mkdir -p "$OPSLOG"
# Pull the latest rules; on conflict roll back instead of starting inside a half-done rebase.
if ! GIT_TERMINAL_PROMPT=0 git pull --rebase --autostash -q; then
  git rebase --abort 2>/dev/null
  echo "$(date '+%F %T') git pull failed, rolled back, starting with the local copy" >> "$OPSLOG/bot.log"
fi
echo "$(date '+%F %T') starting tmux session ${SESSION}" >> "$OPSLOG/bot.log"

# Restart loop inside tmux; caffeinate keeps the Mac awake. --settings scopes the guard and
# permissions to this session only, without touching your other Claude Code projects.
tmux new-session -d -s "$SESSION" -c "$WORKSPACE" \
  "export AGENT_WORKSPACE='$WORKSPACE'; n=0; t0=\$(date +%s); while true; do caffeinate -is claude --settings '$DIR/settings.json' --append-system-prompt-file '$DIR/rules.txt' --channels plugin:telegram@claude-plugins-official --remote-control '$SESSION'; rc=\$?; echo \"\$(date '+%F %T') claude exited rc=\${rc}\" >> '$OPSLOG/bot.log'; now=\$(date +%s); if [ \$((now - t0)) -ge 600 ]; then n=0; t0=\$now; fi; n=\$((n + 1)); if [ \$n -ge 5 ]; then echo '5 exits in 10 min, waiting 5 min (stop: tmux kill-session -t ${SESSION})'; sleep 300; n=0; t0=\$(date +%s); else echo 'claude exited, restarting in 5 s (stop: tmux kill-session -t ${SESSION})'; sleep 5; fi; done"
echo "started. Message your bot on Telegram; watch with: tmux attach -t $SESSION"
