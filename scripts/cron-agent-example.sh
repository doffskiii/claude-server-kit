#!/usr/bin/env bash
# cron-agent-example.sh — template for ANY agent you put on a cron timer.
#
# Two cheap habits that save money and noise on scheduled agents:
#   1) HEARTBEAT PREDICATE — a fast bash check "is there actually work?" BEFORE
#      spending a model call. Don't wake the agent on an empty queue (the classic
#      "zombie cron" that burns hundreds of empty sessions a month).
#   2) EXPLICIT --model — run routine jobs on a cheap model (haiku/sonnet), not the
#      flagship. Only escalate the model when the task genuinely needs it.
#
# Copy this, replace has_work() and the prompt, add to crontab. Everything is $HOME-
# relative so it works for any user.
set -euo pipefail

LASTRUN="$HOME/.cron-agent-lastrun"
# Cheap model for routine cron work; override per-job with CRON_AGENT_MODEL.
MODEL="${CRON_AGENT_MODEL:-haiku}"

# --- 1) Heartbeat predicate: return 0 ONLY if there is real work to do. ---
has_work() {
  # EXAMPLE: work exists if the inbox got new files since the last run.
  # Replace with your own cheap check (a queue file, `git status --porcelain`,
  # an unread count, a "since last run" diff…). Keep it model-free and fast.
  [ -e "$LASTRUN" ] || return 0   # first run → there is work
  find "$HOME/vault/inbox" -type f -newer "$LASTRUN" 2>/dev/null | grep -q .
}

if ! has_work; then
  exit 0   # nothing to do — don't burn a model session
fi

# --- 2) Call the agent on an explicit, right-sized model. ---
# env -u CLAUDECODE avoids the "nested session" block if launched from inside Claude.
cd "$HOME" && env -u CLAUDECODE claude -p \
  --model "$MODEL" \
  --max-turns 30 \
  --permission-mode default \
  "Do the scheduled job per its instructions. Keep it short." || true

touch "$LASTRUN"
