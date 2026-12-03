"""Filesystem tools. Delete routes through trash for safety."""

from pathlib import Path

from config import FILES_DIR, MAX_FILE_READ
from tools.trash import move_to_trash


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def fs_read(path: str) -> dict:
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"file not found: {p}"}
    if p.is_dir():
        return {"ok": False, "error": f"is a directory: {p}"}
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "error": f"read failed: {e}"}

    truncated = len(text) > MAX_FILE_READ
    return {
        "ok": True,
        "path": str(p),
        "size": len(text),
        "truncated": truncated,
        "content": text[:MAX_FILE_READ],
    }


def fs_write(path: str, content: str) -> dict:
    p = _resolve(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": f"write failed: {e}"}
    return {"ok": True, "path": str(p), "bytes": len(content.encode())}


def fs_list(path: str = ".") -> dict:
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    if not p.is_dir():
        return {"ok": False, "error": f"not a directory: {p}"}
    entries = []
    for child in sorted(p.iterdir()):
        try:
            stat = child.stat()
            entries.append({
                "name": child.name,
                "type": "dir" if child.is_dir() else "file",
                "size": stat.st_size if child.is_file() else None,
            })
        except Exception:
            continue
    return {"ok": True, "path": str(p), "count": len(entries), "entries": entries}


def fs_move(src: str, dst: str) -> dict:
    s, d = _resolve(src), _resolve(dst)
    if not s.exists():
        return {"ok": False, "error": f"source not found: {s}"}
    try:
        d.parent.mkdir(parents=True, exist_ok=True)
        s.rename(d)
    except Exception as e:
        return {"ok": False, "error": f"move failed: {e}"}
    return {"ok": True, "src": str(s), "dst": str(d)}


def fs_delete(path: str) -> dict:
    """Move a file/dir to trash (recoverable). Empty dirs deleted directly."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    if p.is_dir() and any(p.iterdir()):
        return {"ok": False, "error": "directory not empty; refusing"}

    try:
        res = move_to_trash(p)
    except Exception as e:
        return {"ok": False, "error": f"trash failed: {type(e).__name__}: {e}"}

    if not res.get("ok"):
        return res

    return {
        "ok": True,
        "deleted": str(p),
        "trash_id": res.get("trash_id"),
        "hint": "Recoverable from trash for a few days.",
    }


TOOLS = {
    "fs_read": {
        "fn": fs_read,
        "schema": {
            "name": "fs_read",
            "description": "Read a text file and return its contents. Relative paths resolve to ~/.myai/files/.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    "fs_write": {
        "fn": fs_write,
        "schema": {
            "name": "fs_write",
            "description": "Write text content to a file, creating parent directories. Overwrites if exists.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    "fs_list": {
        "fn": fs_list,
        "schema": {
            "name": "fs_list",
            "description": "List files and directories at a path. Defaults to ~/.myai/files/.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": [],
            },
        },
    },
    "fs_move": {
        "fn": fs_move,
        "schema": {
            "name": "fs_move",
            "description": "Move or rename a file or directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "src": {"type": "string"},
                    "dst": {"type": "string"},
                },
                "required": ["src", "dst"],
            },
        },
    },
    "fs_delete": {
        "fn": fs_delete,
        "schema": {
            "name": "fs_delete",
            "description": (
                "Delete a file or EMPTY directory. Moves to trash (recoverable). "
                "Use only when the user explicitly asks to delete."
            ),
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
}