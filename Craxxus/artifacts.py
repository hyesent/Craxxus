"""
Artifact tracking.

An artifact is a file Craxxus generated (not uploaded, not crawled, not
cached). Tracked in ~/.myai/artifacts.json as {path: {...}}.

Kept small by capping to the most recent N (default 500).
"""

import json
import os
import sys
import time
from pathlib import Path

from config import FILES_DIR, ROOT


ARTIFACTS_FILE = ROOT / "artifacts.json"
MAX_ARTIFACTS = 500

# patterns that mark a tool result as producing an artifact
ARTIFACT_TOOLS = {
    "svg_create", "svg_render",
    "python_run",
    "zip_create", "tar_create",
    "screenshot",
    "pdf_extract", "docx_extract", "xlsx_extract", "csv_summary",
}

# keys in tool results that carry an output path
PATH_KEYS = ("path", "png", "svg", "out", "dst", "save_to",
             "extracted_to", "run_dir", "file")


# ============================================================
# normalize (Windows case-insensitive)
# ============================================================

def _norm(p: str) -> str:
    s = str(p).replace("\\", "/")
    if sys.platform.startswith("win"):
        return s.lower()
    return s


# ============================================================
# storage
# ============================================================

def _load() -> dict:
    if not ARTIFACTS_FILE.exists():
        return {}
    try:
        return json.loads(ARTIFACTS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(data: dict) -> None:
    # cap to N most recent
    items = sorted(data.items(), key=lambda kv: kv[1].get("created_at", 0),
                   reverse=True)[:MAX_ARTIFACTS]
    out = dict(items)
    try:
        ARTIFACTS_FILE.write_text(
            json.dumps(out, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


# ============================================================
# register
# ============================================================

def _is_inside_files(path: Path) -> bool:
    try:
        path.resolve().relative_to(FILES_DIR.resolve())
        return True
    except ValueError:
        return False


def _classify(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".svg":
        return "svg"
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"):
        return "image"
    if ext in (".py", ".js", ".ts", ".html", ".css", ".json", ".md"):
        return "code"
    if ext == ".pdf":
        return "pdf"
    if ext in (".zip", ".tar", ".gz", ".tgz"):
        return "archive"
    if ext in (".xlsx", ".xls", ".csv"):
        return "sheet"
    if ext == ".txt":
        return "text"
    return "other"


def register(tool_name: str, tool_result: dict, run_id: str | None = None) -> dict:
    """Given a tool's result, tag any output file as an artifact."""
    if not isinstance(tool_result, dict) or not tool_result.get("ok"):
        return {"ok": False, "tagged": 0}

    data = _load()
    tagged = 0

    for key in PATH_KEYS:
        val = tool_result.get(key)
        if not val or not isinstance(val, str):
            continue
        p = Path(val)
        if not p.exists() or not p.is_file():
            continue
        if not _is_inside_files(p):
            continue

        norm = _norm(str(p))
        if norm in data:
            # already tagged
            continue

        try:
            stat = p.stat()
        except Exception:
            continue

        data[norm] = {
            "path": str(p),
            "name": p.name,
            "type": _classify(p),
            "size": stat.st_size,
            "created_at": time.time(),
            "source_tool": tool_name,
            "run_id": run_id,
        }
        tagged += 1

    # also scan lists (some tools return files_created: [...])
    for key in ("files_created", "files"):
        arr = tool_result.get(key)
        if isinstance(arr, list):
            for item in arr:
                if isinstance(item, dict):
                    p_str = item.get("path")
                elif isinstance(item, str):
                    p_str = item
                else:
                    continue
                if not p_str:
                    continue
                p = Path(p_str)
                if not p.exists() or not p.is_file() or not _is_inside_files(p):
                    continue
                norm = _norm(str(p))
                if norm in data:
                    continue
                try:
                    stat = p.stat()
                except Exception:
                    continue
                data[norm] = {
                    "path": str(p),
                    "name": p.name,
                    "type": _classify(p),
                    "size": stat.st_size,
                    "created_at": time.time(),
                    "source_tool": tool_name,
                    "run_id": run_id,
                }
                tagged += 1

    if tagged:
        _save(data)

    return {"ok": True, "tagged": tagged}


# ============================================================
# read
# ============================================================

def list_all(limit: int = 200) -> list[dict]:
    data = _load()
    items = sorted(data.values(), key=lambda x: x.get("created_at", 0), reverse=True)
    return items[:limit]


def get(path: str) -> dict:
    data = _load()
    return data.get(_norm(path), {})


def delete(path: str) -> dict:
    data = _load()
    key = _norm(path)
    if key not in data:
        return {"ok": False, "error": "not tracked"}
    del data[key]
    _save(data)
    return {"ok": True}


def stats() -> dict:
    data = _load()
    by_type: dict[str, int] = {}
    total_size = 0
    for a in data.values():
        t = a.get("type", "other")
        by_type[t] = by_type.get(t, 0) + 1
        total_size += a.get("size", 0)
    return {
        "count": len(data),
        "total_bytes": total_size,
        "by_type": by_type,
    }