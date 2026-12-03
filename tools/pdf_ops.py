"""Merge, split, and extract pages from PDFs."""

import time
from pathlib import Path

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _out_dir() -> Path:
    d = FILES_DIR / "pdfs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pdf_merge(paths: list, out_name: str = "") -> dict:
    """Merge multiple PDFs into one."""
    try:
        from pypdf import PdfWriter
    except ImportError:
        return {"ok": False, "error": "pypdf not installed"}

    if not paths:
        return {"ok": False, "error": "paths required"}

    resolved = [_resolve(p) for p in paths]
    for p in resolved:
        if not p.exists():
            return {"ok": False, "error": f"not found: {p}"}

    name = out_name or f"merged_{int(time.time())}"
    if not name.endswith(".pdf"):
        name += ".pdf"
    out = _out_dir() / name

    try:
        writer = PdfWriter()
        for p in resolved:
            writer.append(str(p))
        with out.open("wb") as f:
            writer.write(f)
        return {"ok": True, "path": str(out), "size": out.stat().st_size,
                "merged": len(resolved)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def pdf_extract_pages(path: str, pages: str, out_name: str = "") -> dict:
    """Extract specific pages. `pages` is like '1-3,5' (1-indexed)."""
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        return {"ok": False, "error": "pypdf not installed"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        reader = PdfReader(str(p))
        total = len(reader.pages)

        wanted = set()
        for part in pages.split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-", 1)
                for i in range(int(a), int(b) + 1):
                    if 1 <= i <= total:
                        wanted.add(i - 1)
            else:
                i = int(part)
                if 1 <= i <= total:
                    wanted.add(i - 1)

        if not wanted:
            return {"ok": False, "error": f"no valid pages in range 1-{total}"}

        writer = PdfWriter()
        for i in sorted(wanted):
            writer.add_page(reader.pages[i])

        name = out_name or f"{p.stem}_pages_{int(time.time())}"
        if not name.endswith(".pdf"):
            name += ".pdf"
        out = _out_dir() / name
        with out.open("wb") as f:
            writer.write(f)

        return {"ok": True, "path": str(out), "pages_extracted": len(wanted),
                "total_pages": total}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "pdf_merge": {
        "fn": pdf_merge,
        "schema": {
            "name": "pdf_merge",
            "description": "Merge multiple PDF files into one.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paths": {"type": "array", "items": {"type": "string"},
                              "description": "List of PDF paths in order."},
                    "out_name": {"type": "string"},
                },
                "required": ["paths"],
            },
        },
    },
    "pdf_extract_pages": {
        "fn": pdf_extract_pages,
        "schema": {
            "name": "pdf_extract_pages",
            "description": (
                "Extract specific pages from a PDF into a new PDF. "
                "`pages` is 1-indexed, supports ranges and lists: '1-3,5,8-10'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "pages": {"type": "string"},
                    "out_name": {"type": "string"},
                },
                "required": ["path", "pages"],
            },
        },
    },
}