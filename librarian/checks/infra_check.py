#!/usr/bin/env python3
"""Infra check for librarian — ports, cron freshness, PM2 error logs.

READ-ONLY. Three sub-checks:
  1. PORTS: listeners on 0.0.0.0 / [::] that aren't in the expected public set → flag
     (best practice: only SSH is public; everything else bound to localhost or a tailnet)
  2. CRON: key cron jobs must have a fresh log entry within their expected window
  3. PM2 ERRORS: tail each service's error log for recent tracebacks

Usage: python3 infra_check.py [--json]

CUSTOMIZE: set EXPECTED_PUBLIC and CRON_LOGS below to match your server.
"""
import json
import os
import re
import subprocess
import sys
import time

# CUSTOMIZE: expected PUBLIC listeners (0.0.0.0 / [::] / *). Everything else
# listening publicly is reported as drift. Default = SSH only; add your
# intended public ports (e.g. "80", "443") here.
EXPECTED_PUBLIC = {"22"}

# CUSTOMIZE: cron log → max age in hours before "stale" (job didn't run as scheduled).
# These are GENERIC examples using this kit's own scripts under $HOME — edit to
# match the cron jobs you actually run.
CRON_LOGS = {
    os.path.expanduser("~/scripts/backup.log"): 26,          # CUSTOMIZE: daily backup ~04:00
    os.path.expanduser("~/scripts/calendar-sync.log"): 2,    # CUSTOMIZE: hourly calendar sync
    os.path.expanduser("~/brain/logs/build-index.log"): 26,  # CUSTOMIZE: daily index rebuild
}


def check_ports():
    out = subprocess.run(["ss", "-tlnH"], capture_output=True, text=True).stdout
    public = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        local = parts[3]
        # match 0.0.0.0:PORT or [::]:PORT or *:PORT
        m = re.search(r"(?:0\.0\.0\.0|\[::\]|\*):(\d+)$", local)
        if m and m.group(1) not in EXPECTED_PUBLIC:
            public.append(m.group(1))
    return sorted(set(public))


def check_cron():
    now = time.time()
    stale = []
    for path, max_h in CRON_LOGS.items():
        if not os.path.exists(path):
            stale.append(f"{os.path.basename(path)} (no file)")
            continue
        age_h = (now - os.path.getmtime(path)) / 3600
        if age_h > max_h:
            stale.append(f"{os.path.basename(path)} ({age_h:.1f}h > {max_h}h)")
    return stale


def check_pm2_errors():
    try:
        data = json.loads(subprocess.run(["pm2", "jlist"], capture_output=True, text=True).stdout)
    except Exception:
        return ["pm2 jlist unavailable"]
    issues = []
    for p in data:
        env = p.get("pm2_env", {})
        name = p.get("name", "?")
        if env.get("status") != "online" and env.get("status") != "stopped":
            issues.append(f"{name}: status={env.get('status')}")
        errlog = env.get("pm_err_log_path", "")
        if errlog and os.path.exists(errlog) and os.path.getsize(errlog) > 0:
            # only flag if modified in last 24h (recent error)
            if (time.time() - os.path.getmtime(errlog)) < 86400:
                tail = subprocess.run(["tail", "-n", "30", errlog], capture_output=True, text=True).stdout
                # A real problem = an exception TYPE at column 0 (end of a traceback) or a CRITICAL log line,
                # excluding benign shutdown/library noise. The "Traceback (most recent call last):" header
                # and indented frames are NOT flagged on their own — only the terminal exception line.
                benign = re.compile(r"^(KeyboardInterrupt|SystemExit)\b|CancelledError\b|Warning\b")
                real = re.compile(r"^([A-Za-z_][\w.]*(Error|Exception|Interrupt)|CRITICAL)\b")
                lines = [ln for ln in tail.splitlines()
                         if real.search(ln.strip()) and not benign.search(ln.strip())]
                if lines:
                    issues.append(f"{name}: recent errors in error log ({lines[-1].strip()[:60]})")
    return issues


def main():
    as_json = "--json" in sys.argv
    result = {
        "unexpected_public_ports": check_ports(),
        "stale_crons": check_cron(),
        "pm2_issues": check_pm2_errors(),
    }
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        pp = result["unexpected_public_ports"]
        print("Public ports beyond expected:", ", ".join(pp) if pp else "none ✓")
        print("Stale crons:", "; ".join(result["stale_crons"]) if result["stale_crons"] else "none ✓")
        print("PM2 issues:", "; ".join(result["pm2_issues"]) if result["pm2_issues"] else "none ✓")


if __name__ == "__main__":
    main()
