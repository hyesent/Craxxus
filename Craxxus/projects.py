"""
Projects: named groupings of chats and files.

Data model:
  ~/.myai/projects.json = {
    "<project_id>": {
      "id": str,
      "name": str,
      "description": str,
      "chat_ids": [str],       # chats assigned to this project
      "file_paths": [str],     # files (paths under ~/.myai/files/)
      "created_at": float,
      "updated_at": float,
    },
    ...
  }

Many-to-many: a chat or file can be in N projects.
Deleting a project never deletes chats or files — only the assignment.
"""

import json
import time
import uuid
from pathlib import Path

from config import ROOT


PROJECTS_FILE = ROOT / "projects.json"


# ============================================================
# storage
# ============================================================

def _load() -> dict:
    if not PROJECTS_FILE.exists():
        return {}
    try:
        data = json.loads(PROJECTS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data: dict) -> None:
    try:
        PROJECTS_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


def _new_id() -> str:
    return "prj_" + uuid.uuid4().hex[:10]


# ============================================================
# crud
# ============================================================

def create(name: str, description: str = "") -> dict:
    if not name or not str(name).strip():
        return {"ok": False, "error": "name required"}
    data = _load()
    pid = _new_id()
    now = time.time()
    data[pid] = {
        "id": pid,
        "name": str(name).strip()[:80],
        "description": str(description or "").strip()[:400],
        "chat_ids": [],
        "file_paths": [],
        "created_at": now,
        "updated_at": now,
    }
    _save(data)
    return {"ok": True, "project": data[pid]}


def list_all() -> list[dict]:
    data = _load()
    items = list(data.values())
    items.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
    return items


def get(pid: str) -> dict:
    return _load().get(pid) or {}


def update(pid: str, name: str | None = None,
           description: str | None = None) -> dict:
    data = _load()
    p = data.get(pid)
    if not p:
        return {"ok": False, "error": "not found"}
    if name is not None:
        p["name"] = str(name).strip()[:80]
    if description is not None:
        p["description"] = str(description).strip()[:400]
    p["updated_at"] = time.time()
    _save(data)
    return {"ok": True, "project": p}


def delete(pid: str) -> dict:
    data = _load()
    if pid not in data:
        return {"ok": False, "error": "not found"}
    del data[pid]
    _save(data)
    return {"ok": True}


# ============================================================
# membership
# ============================================================

def add_chat(pid: str, chat_id: str) -> dict:
    data = _load()
    p = data.get(pid)
    if not p:
        return {"ok": False, "error": "project not found"}
    if chat_id not in p["chat_ids"]:
        p["chat_ids"].append(chat_id)
        p["updated_at"] = time.time()
        _save(data)
    return {"ok": True}


def remove_chat(pid: str, chat_id: str) -> dict:
    data = _load()
    p = data.get(pid)
    if not p:
        return {"ok": False, "error": "project not found"}
    if chat_id in p["chat_ids"]:
        p["chat_ids"].remove(chat_id)
        p["updated_at"] = time.time()
        _save(data)
    return {"ok": True}


def add_file(pid: str, file_path: str) -> dict:
    data = _load()
    p = data.get(pid)
    if not p:
        return {"ok": False, "error": "project not found"}
    file_path = str(file_path)
    if file_path not in p["file_paths"]:
        p["file_paths"].append(file_path)
        p["updated_at"] = time.time()
        _save(data)
    return {"ok": True}


def remove_file(pid: str, file_path: str) -> dict:
    data = _load()
    p = data.get(pid)
    if not p:
        return {"ok": False, "error": "project not found"}
    if file_path in p["file_paths"]:
        p["file_paths"].remove(file_path)
        p["updated_at"] = time.time()
        _save(data)
    return {"ok": True}


# ============================================================
# reverse lookups
# ============================================================

def projects_for_chat(chat_id: str) -> list[dict]:
    return [p for p in _load().values() if chat_id in p.get("chat_ids", [])]


def projects_for_file(file_path: str) -> list[dict]:
    fp = str(file_path)
    return [p for p in _load().values() if fp in p.get("file_paths", [])]