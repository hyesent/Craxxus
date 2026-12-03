"""
Run recorder.

One file per turn at ~/.myai/runs/<run_id>.jsonl. Every event written
in order, buffered in memory, flushed once on finish() — never on every
event (that would tank the loop with I/O).

Also writes a single line to ~/.myai/activity.jsonl (denormalized feed)
so the Activity page can render without opening every run file.
"""

import json
import time
import uuid
from pathlib import Path

from config import ROOT, RUNS_DIR


ACTIVITY_FILE = ROOT / "activity.jsonl"


# ============================================================
# run id
# ============================================================

def _new_run_id() -> str:
    return time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]


def _short_label(text: str, limit: int = 60) -> str:
    text = (text or "").strip().replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[:limit - 1] + "…"


# ============================================================
# recorder
# ============================================================

class RunRecorder:
    def __init__(self, chat_id: str, user_input: str):
        self.run_id = _new_run_id()
        self.chat_id = chat_id
        self.user_input = user_input
        self.label = _short_label(user_input) or "(empty)"
        self.path = RUNS_DIR / f"{self.run_id}.jsonl"
        self.started_at = time.time()
        self.finished_at: float | None = None
        self.status = "running"
        self.tool_count = 0
        self.error_count = 0
        self.events: list[dict] = []

        self.event("start", {
            "chat_id": chat_id,
            "user_input": user_input,
            "label": self.label,
        })

    # ---------- write ----------

    def event(self, kind: str, data: dict | None = None) -> None:
        entry = {
            "ts": time.time(),
            "kind": kind,
        }
        if data:
            entry["data"] = data
        self.events.append(entry)

        if kind == "tool_call":
            self.tool_count += 1
        elif kind == "error":
            self.error_count += 1

    def finish(self, status: str = "completed") -> None:
        if self.finished_at is not None:
            return
        self.status = status
        self.finished_at = time.time()
        self.event("finish", {"status": status})

        try:
            with self.path.open("w", encoding="utf-8") as f:
                for e in self.events:
                    f.write(json.dumps(e, ensure_ascii=False) + "\n")
        except Exception:
            pass

        self._append_activity()

    # ---------- activity feed ----------

    def _append_activity(self) -> None:
        try:
            entry = {
                "ts": self.finished_at or time.time(),
                "run_id": self.run_id,
                "chat_id": self.chat_id,
                "label": self.label,
                "status": self.status,
                "tool_count": self.tool_count,
                "error_count": self.error_count,
                "duration": round((self.finished_at or time.time()) - self.started_at, 2),
            }
            with ACTIVITY_FILE.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass


# ============================================================
# read API (used by ui_server and dashboard)
# ============================================================

def list_runs(limit: int = 100, chat_id: str | None = None) -> list[dict]:
    """Read activity.jsonl (denormalized) — fast, no per-run file opens."""
    if not ACTIVITY_FILE.exists():
        return []
    out: list[dict] = []
    for line in reversed(ACTIVITY_FILE.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if chat_id and entry.get("chat_id") != chat_id:
            continue
        out.append(entry)
        if len(out) >= limit:
            break
    return out


def load_run(run_id: str) -> dict:
    """Read the full event log for one run."""
    path = RUNS_DIR / f"{run_id}.jsonl"
    if not path.exists():
        return {"ok": False, "error": f"run not found: {run_id}"}

    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    # derive summary
    started = events[0]["ts"] if events else None
    finished = events[-1]["ts"] if events else None
    status = "completed"
    label = ""
    tool_calls = []
    errors = []
    files = []
    tokens = []

    for e in events:
        k = e.get("kind")
        d = e.get("data") or {}
        if k == "start":
            label = d.get("label", "")
        elif k == "finish":
            status = d.get("status", "completed")
        elif k == "tool_call":
            tool_calls.append({"ts": e["ts"], **d})
        elif k == "tool_result":
            if not d.get("ok"):
                errors.append({"ts": e["ts"], "name": d.get("name"),
                               "summary": d.get("summary", "")})
            # find file paths in result
            raw = d.get("summary", "")
            if isinstance(raw, str):
                for tok in raw.split():
                    if ("\\" in tok or "/" in tok) and "." in tok:
                        files.append(tok.strip('"').rstrip(","))
        elif k == "error":
            errors.append({"ts": e["ts"], "summary": d.get("error", "")})
        elif k == "token":
            tokens.append(d.get("text", ""))

    return {
        "ok": True,
        "id": run_id,
        "label": label,
        "status": status,
        "started_at": started,
        "finished_at": finished,
        "duration": round((finished - started), 2) if (started and finished) else None,
        "events": events,
        "tool_calls": tool_calls,
        "errors": errors,
        "files": list(dict.fromkeys(files))[:50],
        "output_text": "".join(tokens)[:4000],
    }


def delete_run(run_id: str) -> dict:
    path = RUNS_DIR / f"{run_id}.jsonl"
    if not path.exists():
        return {"ok": False, "error": "not found"}
    try:
        path.unlink()
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True}


def clear_runs(older_than_days: int = 0, rebuild_activity: bool = True) -> dict:
    """Delete runs older than N days (0 = all)."""
    cutoff = time.time() - older_than_days * 86400 if older_than_days > 0 else None
    removed = 0
    for p in RUNS_DIR.glob("*.jsonl"):
        try:
            if cutoff is None or p.stat().st_mtime < cutoff:
                p.unlink()
                removed += 1
        except Exception:
            continue

    # Rebuild activity.jsonl from remaining runs when requested.
    if not rebuild_activity:
        return {"ok": True, "removed": removed, "remaining": len(list(RUNS_DIR.glob("*.jsonl")))}

    if ACTIVITY_FILE.exists():
        try:
            ACTIVITY_FILE.unlink()
        except Exception:
            pass

    kept: list[dict] = []
    for p in RUNS_DIR.glob("*.jsonl"):
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
            if not lines:
                continue
            first = json.loads(lines[0])
            last = json.loads(lines[-1])
            d = first.get("data") or {}
            status = (last.get("data") or {}).get("status", "completed")
            tool_count = sum(1 for line in lines if (json.loads(line).get("kind") == "tool_call"))
            error_count = sum(1 for line in lines if (json.loads(line).get("kind") == "error"))
            started = first.get("ts", time.time())
            finished = last.get("ts", started)
            kept.append({
                "ts": finished,
                "run_id": p.stem,
                "chat_id": d.get("chat_id", ""),
                "label": d.get("label", ""),
                "status": status,
                "tool_count": tool_count,
                "error_count": error_count,
                "duration": round(max(0, finished - started), 2),
            })
        except Exception:
            continue

    with ACTIVITY_FILE.open("w", encoding="utf-8") as f:
        for k in sorted(kept, key=lambda x: x["ts"]):
            f.write(json.dumps(k, ensure_ascii=False) + "\n")

    return {"ok": True, "removed": removed, "remaining": len(kept)}