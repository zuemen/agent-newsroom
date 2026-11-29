#!/bin/zsh
# Watchdog for the assistant bot; launchd runs it every 5 minutes.
# start.sh's loop only knows whether tmux exists. This catches "running but useless":
#   1. claude process gone (restart loop spinning) > 10 min      -> log + desktop notification
#   2. stuck on a permission menu / dialog > 30 min               -> log + notification (never clicks for you)
#   3. nudge typed but never confirmed (marker from nudge.sh) > 3 min, screen not busy -> restart claude
#   4. claude exited 5+ times within 10 min (expired login, bad flags after an update) -> log + notification
# Always writes $AGENT_OPS/state/heartbeat.json. Lives in bot/, which the guard protects.
set -u
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

SESSION="${BOT_SESSION:-assistant}"
OPS="${AGENT_OPS:-$HOME/.agent-newsroom/ops}"
STATE="$OPS/state"
LOG="$OPS/logs/watchdog.log"
BOTLOG="$OPS/logs/bot.log"
mkdir -p "$STATE" "$OPS/logs"
NOW=$(date +%s)

log() { print -r -- "$(date '+%F %T') $*" >> "$LOG"; }
notify() { osascript -e "display notification \"$1\" with title \"assistant-bot\"" >/dev/null 2>&1; }
# how long has condition $1 been true? first sighting records the time
since() { local f="$STATE/since-$1"; [[ -s "$f" ]] || print -r -- "$NOW" > "$f"; print -r -- $(( NOW - $(<"$f") )); }
clear_since() { local f; for f in "$@"; do [[ -s "$STATE/since-$f" ]] && : > "$STATE/since-$f"; done; }
once_per_hour() { local f="$STATE/alerted-$1"; if [[ -s "$f" ]] && (( NOW - $(<"$f") < 3600 )); then return 1; fi; print -r -- "$NOW" > "$f"; }

STATUS="ok"; CP=""; SCREEN="none"
if ! tmux has-session -t "$SESSION" 2>/dev/null; then
  STATUS="no-session"   # the launchd keepalive for start.sh brings it back
  clear_since dialog noclaude
else
  CP=$(pgrep -f '^claude --settings .*bot/settings\.json' | head -1)
  SCR=$(tmux capture-pane -pt "$SESSION")
  BOTTOM=$(print -r -- "$SCR" | grep -v -E '^[[:space:]]*$' | tail -4)
  if print -r -- "$SCR" | tail -8 | grep -q -E 'esc to interrupt'; then SCREEN="busy"
  elif [[ "$(print -r -- "$BOTTOM" | sed -n 2p)" == ❯* ]] && print -r -- "$BOTTOM" | sed -n 4p | grep -q -E '⏵⏵|shift\+tab|for shortcuts'; then SCREEN="idle"
  else SCREEN="dialog"
  fi

  if [[ -z "$CP" ]]; then
    STATUS="no-claude"; d=$(since noclaude)
    if (( d >= 600 )) && once_per_hour noclaude; then log "failed: claude missing for $(( d / 60 )) min (see bot.log)"; notify "the bot's claude will not start; tmux attach -t $SESSION"; fi
  else
    clear_since noclaude
  fi

  if [[ -n "$CP" && "$SCREEN" == dialog ]]; then
    STATUS="dialog"; d=$(since dialog)
    if (( d >= 1800 )) && once_per_hour dialog; then log "failed: dialog on screen for $(( d / 60 )) min"; notify "the bot is waiting for you to answer a prompt"; fi
  else
    clear_since dialog
  fi

  if [[ -n "$CP" && -s "$STATE/undelivered" ]]; then
    read -r U_TS U_PID < "$STATE/undelivered"
    if [[ "$U_PID" == "$CP" ]] && (( NOW - U_TS >= 180 )) && [[ "$SCREEN" != dialog && "$SCREEN" != busy ]]; then
      log "restart: nudge unconfirmed for $(( (NOW - U_TS) / 60 )) min, screen not reading input; killing claude pid ${CP}"
      kill -TERM "$CP" 2>/dev/null
      STATUS="restarted"
    fi
    [[ "$U_PID" != "$CP" || "$STATUS" == restarted ]] && : > "$STATE/undelivered"
  fi
fi

if [[ -e "$BOTLOG" ]]; then
  CUTOFF=$(date -r $(( NOW - 600 )) '+%F %T')
  CRASHES=$(grep 'claude exited' "$BOTLOG" | awk -v c="$CUTOFF" '($1" "$2) >= c' | wc -l | tr -d ' ')
  if (( CRASHES >= 5 )) && once_per_hour crashloop; then log "failed: claude exited ${CRASHES} times in 10 min"; notify "the bot keeps crashing; see $BOTLOG"; fi
fi

LAST_NUDGE=$(tail -1 "$OPS/logs/nudge.log" 2>/dev/null | tr '"\\' "'/")
print -r -- "{\"ts\": \"$(date '+%F %T')\", \"status\": \"${STATUS}\", \"screen\": \"${SCREEN}\", \"claude_pid\": \"${CP}\", \"last_nudge\": \"${LAST_NUDGE}\"}" > "$STATE/heartbeat.json"
exit 0
