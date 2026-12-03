"""Find files by name and search file contents (find + grep)."""

import fnmatch
import re
from pathlib import Path

from config import FILES_DIR


MAX_RESULTS = 200
MAX_FILE_BYTES = 2 * 1024 * 1024   # skip files > 2 MB for content search


def _resolve(path: str | None) -> Path:
    if not path:
        return FILES_DIR
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def find(pattern: str, path: str = "", max_results: int = 100) -> dict:
    """Find files matching a glob pattern under a directory."""
    if not pattern:
        return {"ok": False, "error": "pattern required"}

    try:
        max_results = max(1, min(int(max_results), MAX_RESULTS))
    except (TypeError, ValueError):
        max_results = 100

    root = _resolve(path)
    if not root.exists():
        return {"ok": False, "error": f"not found: {root}"}

    matches = []
    try:
        for p in root.rglob("*"):
            if len(matches) >= max_results:
                break
            if not p.is_file():
                continue
            if fnmatch.fnmatch(p.name, pattern) or fnmatch.fnmatch(str(p), pattern):
                try:
                    st = p.stat()
                    matches.append({
                        "path": str(p),
                        "name": p.name,
                        "size": st.st_size,
                    })
                except Exception:
                    continue
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {
        "ok": True,
        "root": str(root),
        "pattern": pattern,
        "count": len(matches),
        "truncated": len(matches) >= max_results,
        "matches": matches,
    }


def grep(pattern: str, path: str = "", max_results: int = 50,
         case_sensitive: bool = False) -> dict:
    """Search file contents for a regex pattern."""
    if not pattern:
        return {"ok": False, "error": "pattern required"}

    try:
        max_results = max(1, min(int(max_results), MAX_RESULTS))
    except (TypeError, ValueError):
        max_results = 50

    try:
        flags = 0 if case_sensitive else re.IGNORECASE
        rx = re.compile(pattern, flags)
    except re.error as e:
        return {"ok": False, "error": f"bad regex: {e}"}

    root = _resolve(path)
    if not root.exists():
        return {"ok": False, "error": f"not found: {root}"}

    hits = []
    files_scanned = 0

    try:
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if len(hits) >= max_results:
                break
            try:
                if p.stat().st_size > MAX_FILE_BYTES:
                    continue
            except Exception:
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            files_scanned += 1
            for i, line in enumerate(text.splitlines(), 1):
                if rx.search(line):
                    hits.append({
                        "path": str(p),
                        "line": i,
                        "text": line[:300],
                    })
                    if len(hits) >= max_results:
                        break
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {
        "ok": True,
        "root": str(root),
        "pattern": pattern,
        "count": len(hits),
        "files_scanned": files_scanned,
        "truncated": len(hits) >= max_results,
        "hits": hits,
    }


TOOLS = {
    "find": {
        "fn": find,
        "schema": {
            "name": "find",
            "description": (
                "Find files by name pattern (glob, e.g. '*.pdf') under a directory. "
                "Use when the user asks 'find all X files' or 'list every *.py in folder Y'. "
                "For searching file CONTENTS, use grep."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Glob pattern, e.g. '*.pdf' or 'report*'."},
                    "path": {"type": "string", "description": "Directory. Defaults to ~/.myai/files/."},
                    "max_results": {"type": "integer", "description": "Default 100."},
                },
                "required": ["pattern"],
            },
        },
    },
    "grep": {
        "fn": grep,
        "schema": {
            "name": "grep",
            "description": (
                "Search file CONTENTS for a regex pattern under a directory. "
                "Use when the user asks 'which files mention X' or 'find the function named Y'. "
                "For finding files BY NAME, use find."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regex pattern."},
                    "path": {"type": "string", "description": "Directory. Defaults to ~/.myai/files/."},
                    "max_results": {"type": "integer", "description": "Default 50."},
                    "case_sensitive": {"type": "boolean", "description": "Default false."},
                },
                "required": ["pattern"],
            },
        },
    },
}