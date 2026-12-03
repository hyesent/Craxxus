"""Soft-delete: move files to a trash bin instead of permanent removal."""

import json
import shutil
import time
import uuid
from pathlib import Path

from config import TRASH_DIR, TRASH_RETENTION_DAYS


META_FILE = TRASH_DIR / "meta.json"


def _load_meta() -> dict:
    if not META_FILE.exists():
        return {}
    try:
        return json.loads(META_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_meta(data: dict) -> None:
    try:
        META_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                             encoding="utf-8")
    except Exception:
        pass


def move_to_trash(original_path: Path) -> dict:
    """Move a file to the trash bin, recording its original path."""
    if not original_path.exists():
        return {"ok": False, "error": f"not found: {original_path}"}

    TRASH_DIR.mkdir(parents=True, exist_ok=True)
    entry_id = uuid.uuid4().hex[:10]
    ext = original_path.suffix
    stored_name = f"{int(time.time())}_{entry_id}{ext}"
    stored_path = TRASH_DIR / stored_name

    try:
        if original_path.is_dir():
            shutil.move(str(original_path), str(stored_path))
        else:
            shutil.move(str(original_path), str(stored_path))
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    meta = _load_meta()
    meta[entry_id] = {
        "original_path": str(original_path),
        "stored_name": stored_name,
        "deleted_at": time.time(),
        "is_dir": original_path.is_dir(),
    }
    _save_meta(meta)

    return {"ok": True, "trash_id": entry_id, "stored": str(stored_path)}


def purge_old() -> dict:
    """Delete trash entries older than the retention window."""
    if TRASH_RETENTION_DAYS <= 0:
        return {"ok": True, "purged": 0}

    cutoff = time.time() - TRASH_RETENTION_DAYS * 86400
    meta = _load_meta()
    purged = 0

    for entry_id, info in list(meta.items()):
        if info.get("deleted_at", 0) > cutoff:
            continue
        stored = TRASH_DIR / info["stored_name"]
        try:
            if stored.exists():
                if stored.is_dir():
                    shutil.rmtree(stored)
                else:
                    stored.unlink()
            del meta[entry_id]
            purged += 1
        except Exception:
            continue

    if purged:
        _save_meta(meta)
    return {"ok": True, "purged": purged}


def list_trash() -> list[dict]:
    meta = _load_meta()
    items = []
    for eid, info in meta.items():
        items.append({"trash_id": eid, **info})
    items.sort(key=lambda x: x.get("deleted_at", 0), reverse=True)
    return items


def restore(trash_id: str) -> dict:
    meta = _load_meta()
    info = meta.get(trash_id)
    if not info:
        return {"ok": False, "error": "not found"}
    stored = TRASH_DIR / info["stored_name"]
    original = Path(info["original_path"])
    if not stored.exists():
        return {"ok": False, "error": "stored file missing"}
    try:
        original.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(stored), str(original))
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    del meta[trash_id]
    _save_meta(meta)
    return {"ok": True, "restored_to": str(original)}


def empty() -> dict:
    """Permanently delete everything in the trash."""
    meta = _load_meta()
    count = 0
    for info in meta.values():
        stored = TRASH_DIR / info["stored_name"]
        try:
            if stored.exists():
                if stored.is_dir():
                    shutil.rmtree(stored)
                else:
                    stored.unlink()
                count += 1
        except Exception:
            continue
    _save_meta({})
    return {"ok": True, "emptied": count}