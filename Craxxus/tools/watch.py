"""Watch folders for changes."""

import json
import time
import uuid
from pathlib import Path

from config import WATCHES_FILE, FILES_DIR


def _load() -> list:
    if not WATCHES_FILE.exists():
        return []
    try:
        data = json.loads(WATCHES_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(items: list) -> None:
    WATCHES_FILE.write_text(
        json.dumps(items, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def watch_add(path: str, action: str, pattern: str = "*") -> dict:
    """Watch a folder. `action` is a prompt to run when a matching file appears."""
    if not action or not action.strip():
        return {"ok": False, "error": "action required"}

    p = _resolve(path)
    if not p.exists() or not p.is_dir():
        return {"ok": False, "error": f"not a directory: {p}"}

    known = set()
    for f in p.rglob(pattern):
        if f.is_file():
            known.add(str(f))

    try:
        from memory import current_chat_id
        chat_id = current_chat_id()
    except Exception:
        chat_id = ""

    item = {
        "id": uuid.uuid4().hex[:10],
        "path": str(p),
        "pattern": pattern,
        "action": action.strip(),
        "chat_id": chat_id,
        "known": list(known),
        "created_at": time.time(),
        "last_check": time.time(),
        "status": "active",
    }
    items = _load()
    items.append(item)
    _save(items)

    return {"ok": True, "id": item["id"], "watching": str(p), "pattern": pattern}


def watch_list() -> dict:
    items = [i for i in _load() if i.get("status") == "active"]
    return {"ok": True, "count": len(items),
            "watches": [{k: v for k, v in i.items() if k != "known"} for i in items]}


def watch_remove(watch_id: str) -> dict:
    items = _load()
    for i in items:
        if i.get("id") == watch_id:
            i["status"] = "removed"
            _save(items)
            return {"ok": True, "removed": watch_id}
    return {"ok": False, "error": "not found"}


def check_watches() -> list:
    """Return new files detected. Called periodically by ui_server."""
    items = _load()
    fired = []
    changed = False

    for item in items:
        if item.get("status") != "active":
            continue
        p = Path(item["path"])
        if not p.exists():
            continue
        known = set(item.get("known", []))
        try:
            current = {str(f) for f in p.rglob(item.get("pattern", "*")) if f.is_file()}
        except Exception:
            continue
        new = current - known
        if new:
            fired.append({
                "watch_id": item["id"],
                "action": item["action"],
                "files": sorted(new),
                "chat_id": item.get("chat_id", ""),
            })
            item["known"] = list(current)
            item["last_check"] = time.time()
            changed = True

    if changed:
        _save(items)
    return fired


TOOLS = {
    "watch_add": {
        "fn": watch_add,
        "schema": {
            "name": "watch_add",
            "description": (
                "Watch a folder for new files matching a pattern. When one appears, "
                "the `action` is sent back to Craxxus as a prompt. "
                "Use for 'when a new PDF lands in Downloads, summarize it'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "action": {"type": "string", "description": "What to do when a file arrives."},
                    "pattern": {"type": "string", "description": "Glob, e.g. '*.pdf'. Default '*'."},
                },
                "required": ["path", "action"],
            },
        },
    },
    "watch_list": {
        "fn": watch_list,
        "schema": {
            "name": "watch_list",
            "description": "List active folder watches.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "watch_remove": {
        "fn": watch_remove,
        "schema": {
            "name": "watch_remove",
            "description": "Remove a folder watch.",
            "parameters": {
                "type": "object",
                "properties": {"watch_id": {"type": "string"}},
                "required": ["watch_id"],
            },
        },
    },
}