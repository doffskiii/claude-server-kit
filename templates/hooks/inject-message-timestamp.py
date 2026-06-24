#!/usr/bin/env python3
"""UserPromptSubmit hook: give the agent a sense of time.

Injects an invisible <message-meta> block into each user prompt with: current time,
session-start, elapsed, episode count, and a classification of the gap since the last
message. Without this an LLM is blind to wall-clock time and can't tell a 5-minute
continuation from an 8-hour return.

Session state lives in /tmp/claude-sessions/<sid>.json and survives context compaction.
Never blocks: exit 0 even on errors.

Config:
  CLAUDE_TZ — IANA timezone, e.g. "Europe/Moscow" or "America/New_York".
              If unset, the system local timezone is used.
"""
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

TZ = os.environ.get("CLAUDE_TZ", "").strip()  # empty = system local time
STATE_DIR = Path("/tmp/claude-sessions")
LOG_FILE = Path(os.environ.get("CLAUDE_LOG_DIR", "/tmp")) / "claude-timestamp-hook.log"
EPISODE_GAP_SEC = 45 * 60  # 45 min between messages = a new work episode

# Gap thresholds (seconds)
GAP_LIGHT = 30 * 60            # 30m - 1h: silent
GAP_LIGHT_RESUME = 60 * 60     # 1h - 2h: light vault mtime check
GAP_SIGNIFICANT = 2 * 3600     # 2h - 12h: check calendar/vault
GAP_COLD = 12 * 3600           # 12h+: cold-resume full check


def log(msg):
    try:
        with LOG_FILE.open("a") as f:
            f.write(f"{datetime.now().isoformat()} {msg}\n")
    except Exception:
        pass


def fmt_dur(s: int) -> str:
    if s < 60:
        return f"{s}s"
    h, m = divmod(s, 3600)
    m //= 60
    return f"{h}h{m}m" if h > 0 else f"{m}m"


def main():
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return
        payload = json.loads(raw)
    except Exception as e:
        log(f"parse_error: {e}")
        return

    sid = payload.get("session_id")
    if not sid:
        log("no session_id")
        return

    if TZ:
        os.environ["TZ"] = TZ
        try:
            time.tzset()
        except Exception:
            pass

    now_epoch = int(time.time())
    now_dt = datetime.now().astimezone()        # tz-aware in the active local/CLAUDE_TZ zone
    now_human = now_dt.strftime("%Y-%m-%d %H:%M (%a) %Z").rstrip()
    today_date = now_dt.strftime("%Y-%m-%d")

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file = STATE_DIR / f"{sid}.json"

    if state_file.exists():
        try:
            state = json.loads(state_file.read_text())
        except Exception:
            state = None
    else:
        state = None

    if state is None:
        state = {
            "session_id": sid,
            "start_epoch": now_epoch,
            "last_epoch": now_epoch,
            "episodes": [{"start_epoch": now_epoch, "end_epoch": now_epoch}],
        }
        gap_sec = 0
    else:
        gap_sec = now_epoch - state.get("last_epoch", now_epoch)
        episodes = state.get("episodes") or [{"start_epoch": now_epoch, "end_epoch": now_epoch}]
        if gap_sec > EPISODE_GAP_SEC:
            episodes[-1]["end_epoch"] = state.get("last_epoch", now_epoch)
            episodes.append({"start_epoch": now_epoch, "end_epoch": now_epoch})
        else:
            episodes[-1]["end_epoch"] = now_epoch
        state["episodes"] = episodes
        state["last_epoch"] = now_epoch

    try:
        state_file.write_text(json.dumps(state))
    except Exception as e:
        log(f"persist_error: {e}")

    start_epoch = state["start_epoch"]
    elapsed = fmt_dur(now_epoch - start_epoch)
    start_hm = datetime.fromtimestamp(start_epoch).strftime("%H:%M")
    work_sec = max(0, sum(max(0, ep["end_epoch"] - ep["start_epoch"]) for ep in state["episodes"]))
    ep_total = len(state["episodes"])
    work_fmt = fmt_dur(work_sec)

    # Gap classification
    gap_info = ""
    if gap_sec > GAP_LIGHT:
        gap_human = fmt_dur(gap_sec)
        prev_last_epoch = now_epoch - gap_sec
        last_date = datetime.fromtimestamp(prev_last_epoch).strftime("%Y-%m-%d")
        cross_day = last_date != today_date

        if gap_sec > GAP_COLD or cross_day:
            tag = "cold-resume: re-check calendar/vault"
            if cross_day:
                tag += " (cross-day)"
        elif gap_sec > GAP_SIGNIFICANT:
            tag = "significant-resume: check calendar/vault"
        elif gap_sec > GAP_LIGHT_RESUME:
            tag = "light-resume: vault mtime if relevant"
        else:
            tag = ""  # 30-60m, silent

        gap_info = f" | gap: {gap_human} ({tag})" if tag else f" | gap: {gap_human}"

    ep_info = f" | episodes: {ep_total} (work: {work_fmt})" if ep_total > 1 else ""

    meta = (
        f"<message-meta>now: {now_human} | "
        f"session-start: {start_hm} | elapsed: {elapsed}{ep_info}{gap_info}</message-meta>"
    )
    print(meta)
    log(f"emit sid={sid[:8]} gap={gap_sec}s ep={ep_total}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        log(f"unhandled: {e}")
    sys.exit(0)
