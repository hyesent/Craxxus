"""Query nested JSON with simple jq-like path syntax."""

import json
from pathlib import Path

from config import FILES_DIR


MAX_OUTPUT = 6000


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _walk(obj, path: str):
    """Very simple path walker: 'a.b.c', 'a.0.b', 'a[*].b'."""
    parts = path.strip(".").split(".") if path.strip(".") else []
    cur = obj
    for part in parts:
        if not part:
            continue
        if part == "[*]" or part.endswith("[*]"):
            key = part[:-3] if part != "[*]" else ""
            if key:
                cur = cur.get(key) if isinstance(cur, dict) else None
            if not isinstance(cur, list):
                return None
            return cur
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(cur, dict):
            if part not in cur:
                return None
            cur = cur[part]
        else:
            return None
    return cur


def json_query(path: str, query: str = "") -> dict:
    """Load a JSON file and optionally extract a path."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": f"parse failed: {type(e).__name__}: {e}"}

    if not query:
        result = data
    else:
        result = _walk(data, query)

    try:
        text = json.dumps(result, indent=2, ensure_ascii=False, default=str)
    except Exception:
        text = str(result)

    truncated = len(text) > MAX_OUTPUT
    return {
        "ok": True,
        "path": str(p),
        "query": query or "(root)",
        "truncated": truncated,
        "result": text[:MAX_OUTPUT],
    }


TOOLS = {
    "json_query": {
        "fn": json_query,
        "schema": {
            "name": "json_query",
            "description": (
                "Load a JSON file and optionally extract a nested path. "
                "Path syntax: 'a.b.c', 'a.0.b' for array index, 'items[*]' for array. "
                "Example: json_query('config.json', 'database.host'). "
                "Leave query empty to get the whole document."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to JSON file."},
                    "query": {"type": "string", "description": "Dot-path. Optional."},
                },
                "required": ["path"],
            },
        },
    },
}