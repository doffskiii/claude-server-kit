#!/usr/bin/env python3
"""Auto-distill memory — the assistant remembers without being told "remember this".

Runs in the background. Reads NEW lines from your Claude Code session transcripts,
asks a cheap model (Haiku) to extract durable, long-lived facts the user stated about
themselves / their work / their preferences, and appends them to a dedicated memory
topic file. The user never has to say "remember this" — useful especially for
non-technical users who won't manage memory by hand.

Why a separate file (not MEMORY.md): MEMORY.md is the always-loaded INDEX and must stay
short. Distilled facts are CONTENT, so they go to `<memory>/auto-distilled.md`, and a
one-line pointer is ensured in MEMORY.md so the agent loads them when relevant.

⚠️ COST: each pass may call the model (Haiku — cheap, but not free if you're on API
billing). It only calls when ≥ MIN_NEW_LINES of fresh conversation accumulated. Opt-in:
wire it on a timer yourself (see README), e.g. cron every 25 min:
    */25 * * * * /usr/bin/python3 $HOME/scripts/auto-distill.py >/dev/null 2>&1
Disable entirely with CLAUDE_AUTODISTILL_DISABLE=1.

Config (env):
  CLAUDE_MEMORY_DIR        — memory dir (default ~/.claude/projects/-root/memory)
  CLAUDE_AUTODISTILL_MODEL — model (default "haiku")
  CLAUDE_AUTODISTILL_DISABLE — set to 1 to no-op
"""
import glob
import json
import os
import subprocess
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
# Claude Code names the project dir after the cwd with "/" → "-" (cwd ~ → "-root" for
# root, "-home-bob" for /home/bob). Derive it from HOME for a portable default.
_PROJ_SLUG = HOME.replace("/", "-")
MEM_DIR = os.environ.get("CLAUDE_MEMORY_DIR", f"{HOME}/.claude/projects/{_PROJ_SLUG}/memory").rstrip("/")
MEM_INDEX = f"{MEM_DIR}/MEMORY.md"
TARGET = f"{MEM_DIR}/auto-distilled.md"            # distilled facts live here (content, not index)
STATE = f"{HOME}/.memory-distill-state.json"
PROJ = f"{HOME}/.claude/projects"
DISTILL_CWD = f"{HOME}/.distill-work"              # distill sessions run here, NOT in a real project
MARKER = "AUTO-DISTILL-MEMORY-PASS"               # appears in the prompt → such sessions are skipped (anti-loop)
POINTER = "### Auto-distilled facts → `auto-distilled.md` (long-lived facts learned automatically; load when relevant to the user/their team/preferences)"
MIN_NEW_LINES = 6
MODEL = os.environ.get("CLAUDE_AUTODISTILL_MODEL", "haiku")

PROMPT = """{marker}
You are the long-term memory of a personal AI assistant. Below is the current memory and \
a fresh chunk of conversation with the user. Write ONLY new, durable, long-lived facts that \
are NOT already in memory:
— about people: who does what, contacts, roles — but ONLY if the user said it themselves;
— the user's decisions and preferences about how they work;
— stable context about the user, their team, their ongoing goals.
Do NOT include: one-off questions, trivia, transient details, or anything already in memory.
Format: short bullet points "- ..." (one fact each). If there is nothing to remember, reply EXACTLY: NOTHING.

=== CURRENT MEMORY ===
{mem}

=== FRESH CONVERSATION ===
{convo}
"""


def has_auth():
    return bool(os.environ.get("CLAUDE_CODE_OAUTH_TOKEN")) or os.path.exists(
        f"{HOME}/.claude/.credentials.json"
    )


def extract_new(path, last):
    lines = open(path, encoding="utf-8", errors="ignore").read().splitlines()
    if len(lines) - last < MIN_NEW_LINES:
        return last, None
    msgs = []
    for l in lines[last:]:
        try:
            d = json.loads(l)
        except Exception:
            continue
        if d.get("type") not in ("user", "assistant"):
            continue
        c = d.get("message", {}).get("content", "")
        if isinstance(c, list):
            c = " ".join(
                x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text"
            )
        c = str(c).strip()
        if c:
            msgs.append(("User" if d["type"] == "user" else "Assistant") + ": " + c)
    if not msgs:
        return len(lines), None
    return len(lines), "\n".join(msgs)


def _all_session_files():
    return set(glob.glob(f"{PROJ}/*/*.jsonl"))


def distill(convo, mem):
    prompt = PROMPT.format(marker=MARKER, mem=mem[:6000], convo=convo[:12000])
    os.makedirs(DISTILL_CWD, exist_ok=True)
    before = _all_session_files()
    try:
        r = subprocess.run(
            ["claude", "-p", prompt, "--model", MODEL],
            cwd=DISTILL_CWD, capture_output=True, text=True, timeout=180,
        )
    except Exception:
        return None
    # delete the session(s) `claude -p` just created so they don't show in history or feed the loop
    for f in _all_session_files() - before:
        try:
            os.remove(f)
        except OSError:
            pass
    out = (r.stdout or "").strip()
    if not out or out.upper().startswith("NOTHING") or len(out) < 4:
        return None
    return out


def ensure_pointer():
    """Make sure MEMORY.md has a one-line pointer to the distilled file (idempotent)."""
    try:
        idx = open(MEM_INDEX, encoding="utf-8").read() if os.path.exists(MEM_INDEX) else ""
        if "auto-distilled.md" not in idx:
            with open(MEM_INDEX, "a", encoding="utf-8") as f:
                f.write("\n" + POINTER + "\n")
    except Exception:
        pass


def main():
    if os.environ.get("CLAUDE_AUTODISTILL_DISABLE") == "1":
        return
    if not has_auth():
        return
    os.makedirs(MEM_DIR, exist_ok=True)
    if not os.path.exists(TARGET):
        open(TARGET, "w", encoding="utf-8").write(
            "# Auto-distilled facts\n\nLong-lived facts the assistant learned automatically "
            "from conversations. Pointer lives in MEMORY.md.\n"
        )

    state = {}
    if os.path.exists(STATE):
        try:
            state = json.load(open(STATE))
        except Exception:
            state = {}

    mem = open(TARGET, encoding="utf-8").read()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    changed = False

    for path in glob.glob(f"{PROJ}/*/*.jsonl"):
        if "subagents" in path or "distill-work" in path:
            continue
        try:
            # skip the distiller's own sessions (anti-loop)
            if MARKER in open(path, encoding="utf-8", errors="ignore").read(2000):
                continue
            last = state.get(path, 0)
            newcount, convo = extract_new(path, last)
            if convo is None:
                state[path] = newcount
                continue
            facts = distill(convo, mem)
            if facts:
                block = f"\n## {today} (auto)\n{facts}\n"
                open(TARGET, "a", encoding="utf-8").write(block)
                mem += block
                changed = True
            state[path] = newcount
        except Exception:
            # one unreadable/odd transcript must not abort the whole pass
            continue
        finally:
            # persist progress incrementally so a later failure can't lose it
            try:
                json.dump(state, open(STATE, "w"))
            except Exception:
                pass

    if changed:
        ensure_pointer()
        print("memory updated")


if __name__ == "__main__":
    main()
