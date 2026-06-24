#!/usr/bin/env python3
"""MCP permissions drift check for librarian.

READ-ONLY: compares MCP servers declared in .mcp.json against the
mcp__<name>__* wildcards in the settings.json allowlist. Flags:
  - servers present in .mcp.json but missing from the allowlist (→ manual prompts)
  - mcp__<name>__* wildcards pointing at servers that no longer exist (→ phantom)

Built-in/integration servers are allowed to exist in the allowlist without a
.mcp.json entry — they are not flagged as phantom.

Usage: python3 mcp_drift.py [--json]

CUSTOMIZE: set MCP_JSON / SETTINGS paths and ALLOWED_WITHOUT_SERVER below.
"""
import json
import os
import re
import sys

# CUSTOMIZE: paths to your MCP config and Claude settings.
MCP_JSON = os.path.expanduser("~/.mcp.json")
SETTINGS = os.path.expanduser("~/.claude/settings.json")
# CUSTOMIZE: allowlist entries that legitimately have no .mcp.json server
# (built-in plugins / hosted integrations). Add yours here so they aren't
# reported as phantom. context7 is a built-in plugin example.
ALLOWED_WITHOUT_SERVER = {"context7"}


def main():
    as_json = "--json" in sys.argv
    servers = set(json.load(open(MCP_JSON)).get("mcpServers", {}).keys())
    settings = json.load(open(SETTINGS))
    allow = settings.get("permissions", {}).get("allow", [])
    allowed = set()
    for entry in allow:
        m = re.match(r"mcp__([A-Za-z0-9_-]+)__\*", entry)
        if m:
            allowed.add(m.group(1))

    missing = sorted(servers - allowed)  # in .mcp.json, not allowlisted
    phantom = sorted(allowed - servers - ALLOWED_WITHOUT_SERVER)  # allowlisted, no server

    result = {
        "mcp_servers": sorted(servers),
        "missing_from_allowlist": missing,
        "phantom_in_allowlist": phantom,
        "drift": bool(missing or phantom),
    }
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        if not result["drift"]:
            print(f"MCP allowlist OK ({len(servers)} servers, all allowlisted, no phantoms).")
        else:
            if missing:
                print("WARNING: servers in .mcp.json NOT in allowlist (manual prompts):", ", ".join(missing))
            if phantom:
                print("WARNING: phantoms in allowlist (server no longer exists):", ", ".join(phantom))


if __name__ == "__main__":
    main()
