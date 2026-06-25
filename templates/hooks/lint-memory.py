#!/usr/bin/env python3
"""PostToolUse hook: keep memory a SHORT routing index — flag fresh bloat.

Fires after Write/Edit/MultiEdit. Only acts on files under the memory dir.

Design: judge the DELTA being written, NOT the file's legacy size. An existing
corpus often has long lines / code snippets that predate the discipline; linting
whole-file size would fire on most edits → alarm fatigue → ignored. Instead inspect
what's being ADDED (Edit.new_string / Write.content / MEMORY.md changed lines).
Trims and small pointer-edits stay silent; paragraph dumps and code blocks bite.

Violation → exit 2 + stderr (Claude Code feeds stderr back so the agent self-corrects
in the same turn).

Config:
  CLAUDE_MEMORY_DIR — absolute path to the memory dir. If unset, any file inside a
  directory named "memory" is treated as a memory file (good default for the kit).
"""
import json
import os
import sys

MEM_DIR = os.environ.get("CLAUDE_MEMORY_DIR", "").rstrip("/")
INDEX_MAX = int(os.environ.get("CLAUDE_MEMORY_INDEX_MAX", "180"))    # MEMORY.md: max chars per line (raise for keyword-dense tier-2 pointers)
ADD_LINE_MAX = 230  # a freshly-added line longer than this = content, not a pointer
CAP_LINES = int(os.environ.get("CLAUDE_MEMORY_CAP_LINES", "200"))    # MEMORY.md total-line ceiling; over → split detail into a domain sub-index


def fail(msg: str):
    sys.stderr.write(
        "⚠️ MEMORY LINT — " + msg +
        "\nMemory = routing hook (trigger + pointer). "
        "Content / commands / explanations → vault or a skill. Shrink it to a pointer.\n"
    )
    sys.exit(2)


def is_memory_file(path: str) -> bool:
    ap = os.path.abspath(path)
    if MEM_DIR:
        return ap == MEM_DIR or ap.startswith(MEM_DIR + os.sep)
    # Heuristic default: some ancestor directory is named "memory"
    parts = ap.split(os.sep)
    return "memory" in parts[:-1]


def added_blocks(tool, ti):
    if tool == "Write":
        return [ti.get("content", "")]
    if tool == "Edit":
        return [ti.get("new_string", "")]
    if tool == "MultiEdit":
        return [e.get("new_string", "") for e in ti.get("edits", [])]
    return []


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:
        sys.exit(0)

    tool = data.get("tool_name")
    if tool not in ("Write", "Edit", "MultiEdit"):
        sys.exit(0)

    ti = data.get("tool_input") or {}
    path = ti.get("file_path", "")
    if not path or not is_memory_file(path):
        sys.exit(0)

    name = os.path.basename(path)
    blocks = added_blocks(tool, ti)

    # --- MEMORY.md index: every freshly-written line must be <= INDEX_MAX chars ---
    if name == "MEMORY.md":
        for blk in blocks:
            for ln in blk.splitlines():
                if len(ln) > INDEX_MAX:
                    fail(f"MEMORY.md: added a {len(ln)}-char line (>{INDEX_MAX}). "
                         f"The index is one short pointer line per topic.")
        try:
            total = sum(1 for _ in open(path, encoding="utf-8"))
        except OSError:
            total = 0
        if total > CAP_LINES:
            fail(f"MEMORY.md has grown to {total} lines (>{CAP_LINES}). "
                 f"Move detail into a domain sub-index and leave a one-line pointer here.")
        sys.exit(0)

    # --- topic files: judge what was just added, not legacy size ---
    for blk in blocks:
        for ln in blk.splitlines():
            if len(ln) > ADD_LINE_MAX:
                fail(f"{name}: added a {len(ln)}-char wall-of-text line (>{ADD_LINE_MAX}). "
                     f"That's content, not a pointer.")
        if "```" in blk:
            fail(f"{name}: added a code block (```). Memory stores no code/commands — "
                 f"only a pointer to where they live.")

    sys.exit(0)


if __name__ == "__main__":
    main()
