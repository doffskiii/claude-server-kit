# Librarian Self-Audit Checks

Three small, **read-only**, dependency-free Python scripts that the weekly
**librarian** agent runs as deterministic pre-checks before its LLM pass. They
never modify anything — they print a summary (human-readable, or `--json`).

The idea: cheap, exact checks (broken links, config drift, exposed ports) are
better done by code than by an LLM. The librarian runs these first, then spends
its reasoning budget interpreting the findings instead of recomputing them.

> **CUSTOMIZE before use.** All paths default to `$HOME` (via
> `os.path.expanduser`) and the example port/cron/server lists are placeholders.
> Each file has `# CUSTOMIZE` comments marking what to edit for your setup.

## The checks

### `link_lint.py` — broken vault links + memory orphans
Scans your Obsidian vault and Claude memory directory for:
- **Broken `[[wikilinks]]`** — links that resolve to no `.md` note. Mirrors
  Obsidian's name-only and partial-path resolution, and skips asset embeds,
  folder refs, and template placeholders so the count reflects real rot.
- **Memory orphans** — memory files unreachable from the `MEMORY.md` index
  *and* from any hub/other memory file (truly disconnected notes).

Configure: `VAULT`, `MEMDIR`, `SKIP_PREFIXES`.

### `mcp_drift.py` — `.mcp.json` vs `settings.json` allowlist drift
Compares the MCP servers declared in `.mcp.json` against the
`mcp__<name>__*` permission wildcards in `settings.json`:
- **Missing from allowlist** — server exists but isn't allowlisted → manual
  approval prompts every session.
- **Phantom in allowlist** — `mcp__<name>__*` wildcard for a server that no
  longer exists → dead permission entry.

Configure: `MCP_JSON`, `SETTINGS`, `ALLOWED_WITHOUT_SERVER` (built-in/hosted
integrations that legitimately have no `.mcp.json` entry, e.g. `context7`).

### `infra_check.py` — public ports / stale crons / pm2 error logs
Three sub-checks on the host:
- **Unexpected public ports** — listeners on `0.0.0.0`/`[::]` not in
  `EXPECTED_PUBLIC` (default: SSH only). Catches accidentally exposed services.
- **Stale crons** — each tracked log must have been written within its expected
  window; a too-old mtime means the job didn't run.
- **PM2 error logs** — tails each service's error log and flags recent
  tracebacks (terminal exception line or `CRITICAL`), ignoring benign
  shutdown/warning noise.

Configure: `EXPECTED_PUBLIC`, `CRON_LOGS`. Uses `ss`, `pm2`, and `tail` via
`subprocess` — all standard on a typical Linux + PM2 host.

## Usage

```bash
python3 link_lint.py            # human-readable summary
python3 mcp_drift.py --json     # machine-readable
python3 infra_check.py --json
```

Each script is standalone, stdlib-only, and exits 0; read the printed report
(or the JSON) for findings.

## How the weekly librarian uses them

Before the LLM audit pass, the librarian runs all three with `--json` and feeds
the parsed results into its prompt as ground truth:

```bash
for c in link_lint mcp_drift infra_check; do
  python3 "librarian/checks/$c.py" --json
done
```

Deterministic findings (counts, lists, drift booleans) come from these scripts;
the LLM then triages, prioritizes, and proposes fixes — without having to
re-derive facts it can't compute reliably. Because the scripts are read-only,
they are safe to run on every pass.
