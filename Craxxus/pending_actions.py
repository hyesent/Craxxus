"""Small persistent store for actions waiting on explicit user confirmation."""
from __future__ import annotations
import json, re, time, uuid
from pathlib import Path
from config import ROOT

PENDING_DIR = ROOT / "pending_actions"
PENDING_DIR.mkdir(parents=True, exist_ok=True)


def _safe(value: str) -> str:
    value = str(value or "")
    return value if re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", value) else "unknown"


def put(chat_id: str, tool: str, args: dict, reason: str, risk: str) -> dict:
    action = {
        "id": uuid.uuid4().hex,
        "chat_id": str(chat_id), "tool": str(tool), "args": args or {},
        "reason": str(reason)[:500], "risk": str(risk), "created_at": time.time(),
    }
    path = PENDING_DIR / f"{_safe(chat_id)}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(action, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return action


def get(chat_id: str) -> dict | None:
    path = PENDING_DIR / f"{_safe(chat_id)}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def clear(chat_id: str) -> None:
    try:
        (PENDING_DIR / f"{_safe(chat_id)}.json").unlink(missing_ok=True)
    except Exception:
        pass


def is_confirmation(text: str) -> bool:
    return str(text or "").strip().lower() in {
        "yes", "y", "confirm", "confirmed", "approve", "approved", "do it", "go ahead", "proceed", "retry"
    }
