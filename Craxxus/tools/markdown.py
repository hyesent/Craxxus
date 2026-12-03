"""Render markdown to HTML."""

from pathlib import Path

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def markdown_to_html(path: str, out: str = "") -> dict:
    """Convert a markdown file to HTML."""
    try:
        import markdown as md
    except ImportError:
        return {"ok": False, "error": "markdown not installed: pip install markdown"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    try:
        html_body = md.markdown(text, extensions=["tables", "fenced_code", "toc"])
    except Exception as e:
        return {"ok": False, "error": f"render failed: {type(e).__name__}: {e}"}

    full_html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{p.stem}</title>
<style>body{{max-width:800px;margin:40px auto;font-family:system-ui,sans-serif;line-height:1.6;padding:0 20px;}}pre{{background:#f4f4f4;padding:12px;border-radius:6px;overflow-x:auto;}}code{{background:#f4f4f4;padding:2px 6px;border-radius:4px;}}table{{border-collapse:collapse;}}td,th{{border:1px solid #ccc;padding:6px 10px;}}</style>
</head><body>
{html_body}
</body></html>"""

    if out:
        out_path = _resolve(out)
    else:
        out_path = p.with_suffix(".html")

    try:
        out_path.write_text(full_html, encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": f"write failed: {e}"}

    return {"ok": True, "path": str(out_path), "size": out_path.stat().st_size}


TOOLS = {
    "markdown_to_html": {
        "fn": markdown_to_html,
        "schema": {
            "name": "markdown_to_html",
            "description": (
                "Convert a markdown file to a styled HTML file. "
                "Supports tables, fenced code blocks, and TOC."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Markdown file."},
                    "out": {"type": "string", "description": "Optional output HTML path."},
                },
                "required": ["path"],
            },
        },
    },
}