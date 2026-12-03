"""Document extraction tools: pdf, docx, xlsx, csv."""

import csv
from pathlib import Path

from config import FILES_DIR


MAX_CHARS = 8000


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _truncate(text: str) -> tuple[str, bool]:
    if len(text) <= MAX_CHARS:
        return text, False
    return text[:MAX_CHARS], True


# ----------------------------------------------------------------- pdf

def pdf_extract(path: str, max_pages: int = 50) -> dict:
    """Extract text from a PDF."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return {"ok": False, "error": "pypdf not installed: pip install pypdf"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        reader = PdfReader(str(p))
        total = len(reader.pages)
        pages_to_read = min(total, max(1, int(max_pages)))
        chunks = []
        for i in range(pages_to_read):
            try:
                chunks.append(reader.pages[i].extract_text() or "")
            except Exception:
                chunks.append("")
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    text = "\n\n".join(chunks).strip()
    text, truncated = _truncate(text)

    return {
        "ok": True,
        "path": str(p),
        "pages_total": total,
        "pages_read": pages_to_read,
        "truncated": truncated,
        "content": text,
    }


# ----------------------------------------------------------------- docx

def docx_extract(path: str) -> dict:
    """Extract text from a .docx file."""
    try:
        import docx  # python-docx
    except ImportError:
        return {"ok": False, "error": "python-docx not installed: pip install python-docx"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        d = docx.Document(str(p))
        paras = [para.text for para in d.paragraphs if para.text.strip()]
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    text = "\n\n".join(paras)
    text, truncated = _truncate(text)

    return {
        "ok": True,
        "path": str(p),
        "paragraphs": len(paras),
        "truncated": truncated,
        "content": text,
    }


# ----------------------------------------------------------------- xlsx

def xlsx_extract(path: str, sheet: str = "", max_rows: int = 200) -> dict:
    """Extract data from an Excel file. If sheet empty, uses first sheet."""
    try:
        import openpyxl
    except ImportError:
        return {"ok": False, "error": "openpyxl not installed: pip install openpyxl"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        wb = openpyxl.load_workbook(str(p), data_only=True, read_only=True)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    sheet_names = wb.sheetnames
    if sheet:
        if sheet not in sheet_names:
            return {"ok": False, "error": f"sheet {sheet!r} not found. Available: {sheet_names}"}
        target = sheet
    else:
        target = sheet_names[0]

    ws = wb[target]
    rows = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i >= max_rows:
            break
        rows.append(list(row))

    wb.close()

    return {
        "ok": True,
        "path": str(p),
        "sheets": sheet_names,
        "sheet_used": target,
        "rows_read": len(rows),
        "truncated": len(rows) == max_rows,
        "rows": rows,
    }


# ----------------------------------------------------------------- csv

def csv_summary(path: str, max_rows: int = 200) -> dict:
    """Summarize a CSV: headers, row count, sample rows, per-column type guess."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.reader(f)
            all_rows = list(reader)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    if not all_rows:
        return {"ok": True, "path": str(p), "rows": 0, "headers": [], "sample": []}

    headers = all_rows[0]
    body = all_rows[1:]
    sample = body[:max_rows]

    # crude type guess per column
    types = []
    for i in range(len(headers)):
        col_values = [r[i] for r in body if i < len(r) and r[i] != ""]
        if not col_values:
            types.append("empty")
            continue
        def is_int(v):
            try: int(v); return True
            except ValueError: return False
        def is_float(v):
            try: float(v); return True
            except ValueError: return False
        if all(is_int(v) for v in col_values):
            types.append("int")
        elif all(is_float(v) for v in col_values):
            types.append("float")
        else:
            types.append("text")

    return {
        "ok": True,
        "path": str(p),
        "rows": len(body),
        "columns": len(headers),
        "headers": headers,
        "column_types": types,
        "sample": sample,
        "truncated": len(body) > max_rows,
    }


# ----------------------------------------------------------------- schemas

TOOLS = {
    "pdf_extract": {
        "fn": pdf_extract,
        "schema": {
            "name": "pdf_extract",
            "description": "Extract readable text from a PDF file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_pages": {"type": "integer", "description": "Default 50."},
                },
                "required": ["path"],
            },
        },
    },
    "docx_extract": {
        "fn": docx_extract,
        "schema": {
            "name": "docx_extract",
            "description": "Extract text from a .docx (Word) file.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    "xlsx_extract": {
        "fn": xlsx_extract,
        "schema": {
            "name": "xlsx_extract",
            "description": "Extract rows from an Excel .xlsx file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "sheet": {"type": "string", "description": "Sheet name. Default: first sheet."},
                    "max_rows": {"type": "integer", "description": "Default 200."},
                },
                "required": ["path"],
            },
        },
    },
    "csv_summary": {
        "fn": csv_summary,
        "schema": {
            "name": "csv_summary",
            "description": "Summarize a CSV: headers, row count, column types, sample rows.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "max_rows": {"type": "integer", "description": "Sample rows to return. Default 200."},
                },
                "required": ["path"],
            },
        },
    },
}