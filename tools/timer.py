"""Schedule a follow-up prompt for later."""

import json
import time
import uuid
from pathlib import Path

from config import SCHEDULES_FILE, ROOT


def _load() -> list:
    if not SCHEDULES_FILE.exists():
        return []
    try:
        data = json.loads(SCHEDULES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(items: list) -> None:
    SCHEDULES_FILE.write_text(
        json.dumps(items, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def timer_add(message: str, delay_minutes: int = 0,
              delay_seconds: int = 0, chat_id: str = "") -> dict:
    """Schedule a message to run later."""
    if not message or not message.strip():
        return {"ok": False, "error": "message required"}

    seconds = int(delay_minutes or 0) * 60 + int(delay_seconds or 0)
    if seconds <= 0:
        return {"ok": False, "error": "delay_minutes or delay_seconds required"}

    if not chat_id:
        try:
            from memory import current_chat_id
            chat_id = current_chat_id()
        except Exception:
            chat_id = ""

    fire_at = time.time() + seconds
    item = {
        "id": uuid.uuid4().hex[:10],
        "message": message.strip(),
        "fire_at": fire_at,
        "chat_id": chat_id,
        "created_at": time.time(),
        "status": "pending",
    }
    items = _load()
    items.append(item)
    _save(items)

    return {
        "ok": True,
        "id": item["id"],
        "fire_at": fire_at,
        "minutes": round(seconds / 60, 2),
    }


def timer_list() -> dict:
    """List pending timers."""
    items = [i for i in _load() if i.get("status") == "pending"]
    items.sort(key=lambda x: x.get("fire_at", 0))
    return {"ok": True, "count": len(items), "timers": items}


def timer_cancel(timer_id: str) -> dict:
    """Cancel a pending timer."""
    items = _load()
    for i in items:
        if i.get("id") == timer_id:
            i["status"] = "cancelled"
            _save(items)
            return {"ok": True, "cancelled": timer_id}
    return {"ok": False, "error": "not found"}


def due_timers() -> list:
    """Return timers ready to fire (used by ui_server background loop)."""
    now = time.time()
    items = _load()
    due = []
    changed = False
    for i in items:
        if i.get("status") == "pending" and i.get("fire_at", 0) <= now:
            i["status"] = "fired"
            i["fired_at"] = now
            due.append(i)
            changed = True
    if changed:
        _save(items)
    return due


TOOLS = {
    "timer_add": {
        "fn": timer_add,
        "schema": {
            "name": "timer_add",
            "description": (
                "Schedule a follow-up message to run later. "
                "Use when the user says 'remind me in 10 minutes to X'. "
                "The message is sent back to Craxxus as a new prompt when it fires."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "message": {"type": "string", "description": "What to run/remind."},
                    "delay_minutes": {"type": "integer"},
                    "delay_seconds": {"type": "integer"},
                },
                "required": ["message"],
            },
        },
    },
    "timer_list": {
        "fn": timer_list,
        "schema": {
            "name": "timer_list",
            "description": "List pending timers.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "timer_cancel": {
        "fn": timer_cancel,
        "schema": {
            "name": "timer_cancel",
            "description": "Cancel a pending timer.",
            "parameters": {
                "type": "object",
                "properties": {"timer_id": {"type": "string"}},
                "required": ["timer_id"],
            },
        },
    },
}