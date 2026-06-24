#!/bin/bash
# memory-reminder.sh — UserPromptSubmit hook.
# Every 5th prompt of a session, gently nudge the agent to re-check its MEMORY.md
# routing hooks (agents drift and stop consulting memory in long sessions).
# Counter is per session_id in /tmp. Fail-silent: any error → exit 0, empty output.

main() {
  local input sid f n
  input=$(cat) || return 0
  sid=$(printf '%s' "$input" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("session_id",""))' 2>/dev/null) || return 0
  [ -n "$sid" ] || sid="nosession"
  f="/tmp/cc-memory-reminder-${sid}"
  n=$(cat "$f" 2>/dev/null) || n=0
  case "$n" in (*[!0-9]*|'') n=0;; esac
  n=$((n + 1))
  printf '%s' "$n" > "$f" 2>/dev/null || true
  if [ $((n % 5)) -eq 0 ]; then
    echo "🧠 Reminder: re-check your MEMORY.md routing hooks for the current task (dates → get_today, verify counts before reporting, dual-channel for questions)."
  fi
}

main 2>/dev/null || true
exit 0
