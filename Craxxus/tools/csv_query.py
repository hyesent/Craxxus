"""Query CSV files without pandas — filter, project, sort, aggregate."""

import csv
import re
from pathlib import Path

from config import FILES_DIR


MAX_ROWS = 500


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def csv_query(path: str, where: str = "", select: str = "",
              order_by: str = "", limit: int = 100) -> dict:
    """Filter and project rows from a CSV. `where` is a simple expression."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.DictReader(f)
            headers = reader.fieldnames or []
            rows = list(reader)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    # filter
    if where:
        try:
            pred = _compile_where(where)
        except Exception as e:
            return {"ok": False, "error": f"bad where clause: {e}"}
        rows = [r for r in rows if pred(r)]

    # order
    if order_by:
        desc = order_by.startswith("-")
        key = order_by.lstrip("-")
        if key not in headers:
            return {"ok": False, "error": f"unknown column: {key}"}
        try:
            rows.sort(key=lambda r: _sort_key(r.get(key, "")), reverse=desc)
        except Exception:
            pass

    # project
    if select:
        cols = [c.strip() for c in select.split(",") if c.strip()]
        missing = [c for c in cols if c not in headers]
        if missing:
            return {"ok": False, "error": f"unknown columns: {missing}"}
        rows = [{c: r.get(c, "") for c in cols} for r in rows]
    else:
        cols = headers

    try:
        limit = max(1, min(int(limit), MAX_ROWS))
    except (TypeError, ValueError):
        limit = 100

    return {
        "ok": True,
        "path": str(p),
        "columns": cols,
        "count": min(len(rows), limit),
        "total_after_filter": len(rows),
        "truncated": len(rows) > limit,
        "rows": rows[:limit],
    }


def _sort_key(v):
    try:
        return (0, float(v))
    except (ValueError, TypeError):
        return (1, str(v))


def _compile_where(expr: str):
    """Very small expression: col == 'value', col > 5, col contains 'x'."""
    expr = expr.strip()

    # contains
    m = re.match(r"(\w+)\s+contains\s+['\"]([^'\"]*)['\"]", expr, re.IGNORECASE)
    if m:
        col, sub = m.groups()
        return lambda r: sub.lower() in (r.get(col, "") or "").lower()

    # ==, !=, <, >, <=, >=
    m = re.match(r"(\w+)\s*(==|!=|<=|>=|<|>)\s*(.+)", expr)
    if not m:
        raise ValueError(f"unsupported expression: {expr}")
    col, op, rhs = m.groups()
    rhs = rhs.strip().strip("'\"")

    def cmp(r):
        v = r.get(col, "")
        try:
            a = float(v)
            b = float(rhs)
        except (ValueError, TypeError):
            a = str(v)
            b = rhs
        if op == "==": return a == b
        if op == "!=": return a != b
        try:
            if op == "<":  return a < b
            if op == ">":  return a > b
            if op == "<=": return a <= b
            if op == ">=": return a >= b
        except TypeError:
            return False
        return False

    return cmp


TOOLS = {
    "csv_query": {
        "fn": csv_query,
        "schema": {
            "name": "csv_query",
            "description": (
                "Filter, project, and sort rows from a CSV file. "
                "`where` supports: col == 'value', col > 5, col contains 'text'. "
                "`select` is comma-separated column names. "
                "`order_by` is a column name; prefix with '-' for descending. "
                "Use csv_summary first to see headers."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "where": {"type": "string", "description": "Filter expression. Optional."},
                    "select": {"type": "string", "description": "Columns to return. Optional."},
                    "order_by": {"type": "string", "description": "Sort column. Optional."},
                    "limit": {"type": "integer", "description": "Default 100, max 500."},
                },
                "required": ["path"],
            },
        },
    },
}