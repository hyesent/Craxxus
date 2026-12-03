"""Read/write SQLite databases. Read-only by default."""

import sqlite3
from pathlib import Path

from config import FILES_DIR


MAX_ROWS = 200
MAX_CELL = 500


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def sqlite_query(path: str, query: str, params: list | None = None) -> dict:
    """Run a SELECT query and return rows. Read-only."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    q = query.strip().lower()
    if not q.startswith(("select", "pragma", "explain")):
        return {"ok": False, "error": "only SELECT/PRAGMA/EXPLAIN queries allowed"}

    try:
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        cur = conn.execute(query, params or [])
        rows = cur.fetchmany(MAX_ROWS + 1)
        truncated = len(rows) > MAX_ROWS
        rows = rows[:MAX_ROWS]
        cols = [d[0] for d in cur.description] if cur.description else []
        data = []
        for r in rows:
            row = {}
            for k in r.keys():
                v = r[k]
                if isinstance(v, (bytes, bytearray)):
                    v = f"<{len(v)} bytes>"
                elif isinstance(v, str) and len(v) > MAX_CELL:
                    v = v[:MAX_CELL] + "…"
                row[k] = v
            data.append(row)
        conn.close()
        return {
            "ok": True,
            "columns": cols,
            "count": len(data),
            "truncated": truncated,
            "rows": data,
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def sqlite_tables(path: str) -> dict:
    """List tables in a SQLite database."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        cur = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = [r[0] for r in cur.fetchall()]
        conn.close()
        return {"ok": True, "tables": tables, "count": len(tables)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "sqlite_query": {
        "fn": sqlite_query,
        "schema": {
            "name": "sqlite_query",
            "description": (
                "Run a read-only SELECT/PRAGMA query against a SQLite database. "
                "Returns columns and rows. Use sqlite_tables first to see what's in it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "query": {"type": "string", "description": "SELECT statement."},
                    "params": {"type": "array", "description": "Optional bind params."},
                },
                "required": ["path", "query"],
            },
        },
    },
    "sqlite_tables": {
        "fn": sqlite_tables,
        "schema": {
            "name": "sqlite_tables",
            "description": "List tables in a SQLite database.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
}