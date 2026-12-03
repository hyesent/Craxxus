"""Create PDFs from text or markdown."""

import time
from pathlib import Path

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _out(name: str) -> Path:
    out_dir = FILES_DIR / "pdfs"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not name.endswith(".pdf"):
        name += ".pdf"
    return out_dir / name


def pdf_from_text(text: str, name: str = "") -> dict:
    """Create a simple PDF from plain text."""
    try:
        from reportlab.lib.pagesizes import LETTER
        from reportlab.pdfgen import canvas
    except ImportError:
        return {"ok": False, "error": "reportlab not installed: pip install reportlab"}

    if not text:
        return {"ok": False, "error": "text required"}

    out_name = name or f"text_{int(time.time())}"
    out = _out(out_name)

    try:
        c = canvas.Canvas(str(out), pagesize=LETTER)
        width, height = LETTER
        x, y = 50, height - 50
        line_height = 14
        for line in text.splitlines():
            if y < 60:
                c.showPage()
                y = height - 50
            c.drawString(x, y, line[:120])
            y -= line_height
        c.save()
        return {"ok": True, "path": str(out), "size": out.stat().st_size}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def pdf_from_markdown(path: str, out_name: str = "") -> dict:
    """Create a PDF from a markdown file (text-only, strips markdown)."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    # strip markdown
    import re
    text = re.sub(r"^#+\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"\*(.+?)\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    text = re.sub(r"```.*?```", "[code]", text, flags=re.DOTALL)
    text = re.sub(r"\[(.+?)\]\(.+?\)", r"\1", text)

    return pdf_from_text(text, out_name or p.stem)


TOOLS = {
    "pdf_from_text": {
        "fn": pdf_from_text,
        "schema": {
            "name": "pdf_from_text",
            "description": "Create a PDF from plain text. Simple layout, one line per row.",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "name": {"type": "string", "description": "Optional filename (no extension)."},
                },
                "required": ["text"],
            },
        },
    },
    "pdf_from_markdown": {
        "fn": pdf_from_markdown,
        "schema": {
            "name": "pdf_from_markdown",
            "description": "Create a PDF from a markdown file. Strips markdown formatting.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "out_name": {"type": "string"},
                },
                "required": ["path"],
            },
        },
    },
}