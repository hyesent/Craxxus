"""Compare two text files, show unified diff."""

import difflib
from pathlib import Path

from config import FILES_DIR


MAX_DIFF_LINES = 500


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def diff(a: str, b: str, context: int = 3) -> dict:
    """Unified diff between two files."""
    pa, pb = _resolve(a), _resolve(b)
    if not pa.exists():
        return {"ok": False, "error": f"not found: {pa}"}
    if not pb.exists():
        return {"ok": False, "error": f"not found: {pb}"}

    try:
        ta = pa.read_text(encoding="utf-8", errors="replace").splitlines()
        tb = pb.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception as e:
        return {"ok": False, "error": f"read failed: {type(e).__name__}: {e}"}

    diff_lines = list(difflib.unified_diff(
        ta, tb,
        fromfile=str(pa),
        tofile=str(pb),
        lineterm="",
        n=context,
    ))

    truncated = len(diff_lines) > MAX_DIFF_LINES
    body = "\n".join(diff_lines[:MAX_DIFF_LINES])

    return {
        "ok": True,
        "identical": len(diff_lines) == 0,
        "added": sum(1 for l in diff_lines if l.startswith("+") and not l.startswith("+++")),
        "removed": sum(1 for l in diff_lines if l.startswith("-") and not l.startswith("---")),
        "truncated": truncated,
        "diff": body,
    }


TOOLS = {
    "diff": {
        "fn": diff,
        "schema": {
            "name": "diff",
            "description": (
                "Show the unified diff between two text files. "
                "Use when the user asks to compare files or see what changed."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "string", "description": "First file path."},
                    "b": {"type": "string", "description": "Second file path."},
                    "context": {"type": "integer", "description": "Context lines, default 3."},
                },
                "required": ["a", "b"],
            },
        },
    },
}