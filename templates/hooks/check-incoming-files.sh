#!/bin/bash
# check-incoming-files.sh — UserPromptSubmit hook.
# Surfaces files received via the Telegram bot (Takopi) so the agent sees them
# automatically without being told a path. Reads /tmp/claude-incoming-files.jsonl
# (written by the bot after it saves a file), prints recent entries, then clears it.
# No-op (exit 0) if the marker file doesn't exist — safe without the bot.

NOTIFY_FILE="/tmp/claude-incoming-files.jsonl"

[ -f "$NOTIFY_FILE" ] || exit 0

python3 - "$NOTIFY_FILE" <<'PY' 2>/dev/null || exit 0
import json, time, os, sys

notify = sys.argv[1]
if not os.path.exists(notify):
    sys.exit(0)

entries = []
try:
    with open(notify) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            # Files from the last 30 minutes
            if time.time() - entry.get("timestamp", 0) < 1800:
                entries.append(entry)
except Exception:
    sys.exit(0)

if not entries:
    try:
        os.remove(notify)
    except OSError:
        pass
    sys.exit(0)

for e in entries:
    size = e.get("size", 0)
    if size >= 1024 * 1024:
        size_str = f"{size / 1024 / 1024:.1f}MB"
    elif size >= 1024:
        size_str = f"{size // 1024}KB"
    else:
        size_str = f"{size}B"
    path = e.get("path", "unknown")
    filename = e.get("filename", os.path.basename(path))
    print(f"New file from Telegram: {path} ({size_str}, name: {filename})")

try:
    os.remove(notify)
except OSError:
    pass
PY
exit 0
