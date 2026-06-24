#!/bin/bash
# context-anchor.sh — SessionStart hook (matcher: compact).
# After context compaction the agent loses hard rules that were squeezed out.
# This re-injects a compact core of them. Fail-silent: any error → exit 0, empty
# output. Text to stdout only, never takes an action.
#
# CUSTOMIZE: add your own non-negotiable rules to the list below (the ones you'd
# hate the agent to forget after a compaction). Keep it short — it's re-injected.

main() {
  local input source
  input=$(cat) || return 0
  source=$(printf '%s' "$input" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("source",""))' 2>/dev/null) || return 0
  [ "$source" = "compact" ] || return 0

  cat <<'EOF'
⚓ CONTEXT-ANCHOR (context was compacted — restoring hard rules):
- Dates/times → get_today() BEFORE writing; reflections/sessions → logical_today (03:00 boundary)
- Asking the user → dual-channel (send_telegram_question + text in VS Code); NEVER AskUserQuestion / ExitPlanMode
- dashboard.md → update_dashboard() only, NEVER write_vault (it overwrites everything)
- Arithmetic / money → compute with python3, never in your head
- MEMORY.md = index of routing hooks: scan it for the task; before writing to memory ask "routing or content?" (content → vault)
- Vault: keep bidirectional links + update the folder's context file when adding a note
EOF
}

main 2>/dev/null || true
exit 0
