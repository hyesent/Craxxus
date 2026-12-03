"""Read a crawler output dir and build a small digest for the model."""

import json
from pathlib import Path


MAX_PREVIEW_PER_PAGE = 400


def summarize(out_dir: Path) -> list[dict]:
    """Walk the crawler output dir and return per-page summaries."""
    pages_dir = out_dir / "pages"
    if not pages_dir.exists():
        return []

    out: list[dict] = []
    for meta_path in sorted(pages_dir.rglob("*.json")):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue

        txt_path = meta_path.with_suffix(".txt")
        preview = ""
        if txt_path.exists():
            try:
                preview = txt_path.read_text(encoding="utf-8")[:MAX_PREVIEW_PER_PAGE]
            except Exception:
                preview = ""

        out.append({
            "url": meta.get("url", ""),
            "title": meta.get("title", ""),
            "text_path": str(txt_path) if txt_path.exists() else "",
            "preview": preview,
        })

    return out