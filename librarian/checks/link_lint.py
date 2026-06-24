#!/usr/bin/env python3
"""Link linter for librarian — detect broken wikilinks (vault + memory) and memory orphans.

READ-ONLY: prints a summary report, never modifies files.

Checks two things:
  - Broken [[wikilinks]] inside the Obsidian vault (links that resolve to no .md note,
    mirroring Obsidian's name-only and partial-path resolution).
  - Broken [[links]] and orphaned files inside the Claude memory directory
    (memory files unreachable from the MEMORY.md index or any hub file).

Usage: python3 link_lint.py [--json]

CUSTOMIZE: set VAULT / MEMDIR below to match your layout.
"""
import os
import re
import sys
import json
from collections import defaultdict

# CUSTOMIZE: path to your Obsidian vault and Claude memory directory.
VAULT = os.path.expanduser("~/vault")
MEMDIR = os.path.expanduser("~/.claude/memory")
SKIP_DIRS = {".git", ".brain", ".obsidian", ".trash", ".claude"}
# CUSTOMIZE: folders allowed to contain illustrative/broken links (audit reports, templates).
SKIP_PREFIXES = (
    os.path.join(VAULT, "templates"),
)
WL = re.compile(r"\[\[([^\]\[]+?)\]\]")

# Targets that are NOT note links — the linter indexes only .md notes, so counting
# these as "broken wikilinks" would be a false positive.
ASSET_EXT = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".heic",
    ".pdf", ".mov", ".mp4", ".mp3", ".m4a", ".wav", ".aac", ".webm",
    ".zip", ".xlsx", ".xls", ".csv", ".key", ".numbers", ".pages",
    ".json", ".geojson", ".ipynb", ".txt",
)
# template/code placeholders that appear inside [[...]] in documentation, not real links
PLACEHOLDER_TOKENS = ("yyyy", "...", "…", "{", "}", '"', "<", ">")


def is_note_link(target):
    """True only if target is plausibly a link to a vault .md note.

    Excludes asset/media embeds (the linter has no index for binaries),
    folder references (trailing slash), and template/code placeholders.
    These are not broken note-links and must not inflate the count — what
    matters for vault rot is genuinely-unresolvable .md note links.
    """
    t = target.strip()
    if not t or t.endswith("/"):
        return False
    low = t.lower()
    if low.endswith(ASSET_EXT):
        return False
    if any(tok in low for tok in PLACEHOLDER_TOKENS):
        return False
    # lazily-created planning memos are expected to be missing, not rot.
    base = low.rstrip("/").split("/")[-1]
    if base.endswith("-plan") or base.endswith("-planning-memo"):
        return False
    return True


def suffix_match(target, rel_lower):
    """Mirror Obsidian's partial-path resolution: a pathed link such as
    [[daily/2026-03-31]] or [[../work/.../foo]] resolves to any note whose
    vault-relative path ends with that suffix. The strict resolve() above
    misses these, producing false 'broken' positives the linter shouldn't count.
    """
    cand = target if target.lower().endswith(".md") else target + ".md"
    cand = cand.replace("\\", "/").lower().lstrip("./")
    if not cand:
        return False
    return any(rp == cand or rp.endswith("/" + cand) for rp in rel_lower)


def index_vault():
    by_base = defaultdict(list)
    all_files = []
    for root, dirs, files in os.walk(VAULT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f.endswith(".md"):
                p = os.path.join(root, f)
                all_files.append(p)
                by_base[f[:-3].lower()].append(p)
    return by_base, all_files


def resolve(src_dir, target, by_base):
    cand = target if target.lower().endswith(".md") else target + ".md"
    # 1) relative to source
    if os.path.isfile(os.path.normpath(os.path.join(src_dir, cand))):
        return True
    # 2) relative to vault root
    if os.path.isfile(os.path.normpath(os.path.join(VAULT, cand))):
        return True
    # 3) by basename (name-only links only — Obsidian resolves those)
    if "/" not in target:
        base = os.path.basename(cand)[:-3].lower()
        if base in by_base:
            return True
    return False


def check_vault(by_base, all_files):
    broken = []
    rel_lower = [os.path.relpath(fp, VAULT).replace(os.sep, "/").lower() for fp in all_files]
    for fp in all_files:
        if fp.startswith(SKIP_PREFIXES):
            continue
        src_dir = os.path.dirname(fp)
        try:
            text = open(fp, encoding="utf-8").read()
        except Exception:
            continue
        for m in WL.finditer(text):
            target = m.group(1).split("|", 1)[0].split("#", 1)[0].strip().rstrip("\\").strip()
            if not target:
                continue
            if not is_note_link(target):
                continue
            # links that escape the vault root point outside what this linter indexes
            # (memory/, node_modules, absolute paths) — it can't validate them, so don't count.
            if not os.path.normpath(os.path.join(src_dir, target)).startswith(VAULT + os.sep):
                continue
            if not resolve(src_dir, target, by_base) and not suffix_match(target, rel_lower):
                broken.append((os.path.relpath(fp, VAULT), m.group(1)))
    return broken


def check_memory():
    if not os.path.isdir(MEMDIR):
        return [], []
    mem_files = {
        f[:-3].lower(): f for f in os.listdir(MEMDIR) if f.endswith(".md") and f != "MEMORY.md"
    }
    # broken [[links]] inside memory files
    broken = []
    for fn in mem_files.values():
        fp = os.path.join(MEMDIR, fn)
        text = open(fp, encoding="utf-8").read()
        for m in WL.finditer(text):
            target = m.group(1).split("|", 1)[0].split("#", 1)[0].strip().rstrip("\\").strip()
            if not target:
                continue
            # memory hooks are bare names; skip placeholders, assets, and any path-bearing
            # target ('/' = cross-vault or relative ref the memory linter can't validate).
            if not is_note_link(target) or "/" in target:
                continue
            cand = target if target.lower().endswith(".md") else target + ".md"
            ok = os.path.isfile(os.path.normpath(os.path.join(MEMDIR, cand)))
            if not ok and "/" not in target and target.lower() in mem_files:
                ok = True
            if not ok and ("vault/" in target or target.startswith("../")):
                # vault-targeting link — resolve from memory dir
                ok = os.path.isfile(os.path.normpath(os.path.join(MEMDIR, cand)))
            if not ok:
                broken.append((fn, m.group(1)))
    # orphans: unreachable BOTH from MEMORY.md index AND from any other memory file.
    # (A file reached via a hub file — e.g. trello.md → feedback_trello-* — is NOT an orphan.)
    idx_path = os.path.join(MEMDIR, "MEMORY.md")
    indexed = set()
    if os.path.isfile(idx_path):
        idx = open(idx_path).read()
        indexed = set(re.findall(r"\]\(([^)]+\.md)\)", idx))
    reachable = set(indexed)
    for fn in mem_files.values():
        s = open(os.path.join(MEMDIR, fn), encoding="utf-8").read()
        for wl in re.findall(r"\[\[([^\]\|#]+)", s):
            base = os.path.basename(wl.strip())
            if not base.endswith(".md"):
                base += ".md"
            if base in mem_files.values():
                reachable.add(base)
        for md in re.findall(r"\]\(([^)]+\.md)\)", s):
            if md in mem_files.values():
                reachable.add(md)
    orphans = sorted(set(mem_files.values()) - reachable)
    return broken, orphans


def main():
    as_json = "--json" in sys.argv
    by_base, all_files = index_vault()
    vault_broken = check_vault(by_base, all_files)
    mem_broken, mem_orphans = check_memory()

    result = {
        "vault_broken_wikilinks": len(vault_broken),
        "memory_broken_links": len(mem_broken),
        "memory_orphans": len(mem_orphans),
        "vault_broken_sample": [f"{f}: [[{l}]]" for f, l in vault_broken[:15]],
        "memory_broken_sample": [f"{f}: [[{l}]]" for f, l in mem_broken[:15]],
        "memory_orphans_list": mem_orphans,
    }
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(f"Vault broken wikilinks: {result['vault_broken_wikilinks']} occurrences")
        print(f"Memory broken [[links]]: {result['memory_broken_links']}")
        print(f"Memory orphans (outside MEMORY.md index): {result['memory_orphans']}")
        if mem_orphans:
            print("  orphans:", ", ".join(mem_orphans))
        if vault_broken:
            print("  vault sample:")
            for line in result["vault_broken_sample"]:
                print("   ", line)


if __name__ == "__main__":
    main()
