"""
Activity feed — chronological view across all runs.

Thin wrapper over activity.jsonl (written by runstore). Provides
filtering by date, keyword, chat, status.
"""

import json
import time
from pathlib import Path

from config import ROOT


ACTIVITY_FILE = ROOT / "activity.jsonl"


def load(limit: int = 200,
         since: float | None = None,
         until: float | None = None,
         q: str | None = None,
         status: str | None = None,
         chat_id: str | None = None) -> list[dict]:
    if not ACTIVITY_FILE.exists():
        return []

    results: list[dict] = []
    low_q = (q or "").lower().strip()
    lines = ACTIVITY_FILE.read_text(encoding="utf-8").splitlines()

    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue

        ts = e.get("ts", 0)
        if since is not None and ts < since:
            continue
        if until is not None and ts > until:
            continue
        if status and e.get("status") != status:
            continue
        if chat_id and e.get("chat_id") != chat_id:
            continue
        if low_q and low_q not in (e.get("label", "").lower()):
            continue

        results.append(e)
        if len(results) >= limit:
            break

    return results


def summary(days: int = 1) -> dict:
    """Aggregate stats over the last N days."""
    since = time.time() - days * 86400
    rows = load(limit=10_000, since=since)

    tool_total = sum(r.get("tool_count", 0) for r in rows)
    errors = sum(1 for r in rows if r.get("status") == "failed")
    duration = sum(r.get("duration", 0) or 0 for r in rows)
    chats = {r.get("chat_id") for r in rows if r.get("chat_id")}

    return {
        "runs": len(rows),
        "tool_calls": tool_total,
        "errors": errors,
        "total_seconds": round(duration, 1),
        "chats": len(chats),
        "since": since,
        "days": days,
    }


def clear(older_than_days: int = 0) -> dict:
    """Wipe activity older than N days (0 = all). Delegates to runstore."""
    from runstore import clear_runs
    return clear_runs(older_than_days=older_than_days)