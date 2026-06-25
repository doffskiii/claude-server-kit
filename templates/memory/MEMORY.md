# Memory

> **What memory is.** This file is an **index of routing hooks**, not a store. Each entry = a trigger ("when I see X") + a pointer ("read Y"). The detailed content — playbooks, facts, commands, how-we-fixed-X — lives in the vault, NOT here. MEMORY.md is loaded into context every session, so keep it short and scannable.

> **As it grows.** When this index gets long (the `lint-memory.py` hook flags it past the line cap — `CLAUDE_MEMORY_CAP_LINES`, default 200), split it into two tiers: keep always-relevant hooks here (Tier 1), and move domain clusters into `_<domain>-index.md` files this index points to (Tier 2 — loaded only when their trigger matches). Detail always lives in topic files / the vault, never inline here.

## Self-correction protocol (read every session)

1. **"You knew about X" / "I told you this before"** → open the relevant topic file, acknowledge it, explain why the hook didn't fire, and patch the hook so it fires next time. Fix the routing, don't just apologize.
2. **A new memory** = trigger + the essence of the rule + a link to where the detail lives. For non-obvious cases: `TRIGGER: ... → Rule: ...`.
3. **Memory-vs-Vault gate (HARD):** memory = routing hooks ONLY. Never put debug playbooks, incidents, PIDs/commands/paths-as-data, or facts here — those go to the vault. The body with details = vault. The hook = "see X → read Y".
4. **Before writing to memory**, ask: "is this a routing trigger, or content?" Content → vault, not memory.
5. Keep each topic file short (≤ ~20 lines, zero code/commands/data). Keep each MEMORY.md index line ≤ 180 chars. When in doubt → don't write to memory.

This discipline is enforced automatically by `lint-memory.py` (a PostToolUse hook, see `settings.json`): a paragraph dump or code block added to a memory file → `exit 2` → the agent rewrites it as a pointer in the same turn.

## Core Rules (always apply)

### Dual-Channel Ask
- **NEVER use AskUserQuestion** — it does NOT reach Telegram
- **NEVER use EnterPlanMode / ExitPlanMode** — plan as text in chat, approve via dual-channel
- **ALL user questions = dual-channel** (VS Code text + Telegram buttons, first answer wins)
- Workflow: `send_telegram_question` → print in VS Code → background poll → first answer wins

### Session Notes
- After ANY significant work session → suggest "Save session notes?"
- Format: conversations/YYYY-MM-DD_slug.md

### Verification — STRICT RULES
- **Dates:** EVERY time you need a date → call `get_today()` first. NEVER compute in head
- **Counts:** after batch-creating files → ALWAYS `list_vault` and count before reporting to user
- **Before saving** documents with deadlines → call `get_today()` and verify ALL dates
- **Numbers from subagents:** when a research subagent returns concrete numbers/specs (versions, pricing, limits, measurements) for a real decision → a second agent (or `WebFetch`) re-verifies each claim verbatim against its source + date. LLMs hallucinate from training memory; an honest "UNVERIFIED" beats confident-wrong

### Day Boundary = 03:00 (not midnight!)
- `get_today()` returns `logical_today` (boundary at 03:00)
- **Reflections and sessions** → use `logical_today`
- **Deadlines, tasks, calendar** → use real date
- Session file `2024-03-06_slug.md` if work continues until 02:59 on March 7th

### Telegram Formatting
- **NEVER use markdown tables** in Telegram — they render as garbage
- NO code blocks in Telegram either
- Use em-dash (—) bullets, bold OK, flat structure
- Tables and code blocks OK in VS Code — restriction is Telegram only

### Calendar Sync (lifecycle)
- Calendar = date projection, NOT task hub. Source of truth = dashboard/task manager
- When adding event with deadline → ALWAYS set `source_type` and `source_id`
- When completing task → `queue_calendar_sync(event_id, "remove")`
- Hourly cron processes queue and verifies against source systems

## Domain Knowledge (load topic file when working on these)

<!-- Add topic files as you build domain knowledge. Examples:
### Whisper → `memory/whisper.md`
### Your Project → `memory/your-project.md`
-->
