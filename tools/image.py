"""Image tools: metadata inspection + screen capture."""

import time
from pathlib import Path

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def image_info(path: str) -> dict:
    """Return dimensions, format, mode, EXIF summary for an image."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow not installed: pip install pillow"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        with Image.open(p) as img:
            info = {
                "path": str(p),
                "format": img.format,
                "mode": img.mode,
                "width": img.width,
                "height": img.height,
                "size_bytes": p.stat().st_size,
            }
            exif = getattr(img, "_getexif", lambda: None)()
            if exif:
                from PIL.ExifTags import TAGS
                exif_summary = {}
                for tag_id, val in list(exif.items())[:20]:
                    name = TAGS.get(tag_id, str(tag_id))
                    try:
                        exif_summary[name] = str(val)[:120]
                    except Exception:
                        pass
                info["exif"] = exif_summary
        return {"ok": True, **info}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def screenshot(save_as: str = "") -> dict:
    """Capture the current screen and save it as PNG."""
    try:
        from PIL import ImageGrab
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}

    shots_dir = FILES_DIR / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    if save_as:
        if not save_as.lower().endswith(".png"):
            save_as += ".png"
        out = shots_dir / Path(save_as).name
    else:
        out = shots_dir / f"screen_{int(time.time())}.png"

    try:
        img = ImageGrab.grab()
        img.save(out, "PNG")
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {"ok": True, "path": str(out),
            "width": img.width, "height": img.height,
            "size_bytes": out.stat().st_size}


TOOLS = {
    "image_info": {
        "fn": image_info,
        "schema": {
            "name": "image_info",
            "description": (
                "Get metadata about an image: dimensions, format, mode, EXIF. "
                "Use when the user asks about an image file's properties."
            ),
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    "screenshot": {
        "fn": screenshot,
        "schema": {
            "name": "screenshot",
            "description": (
                "Take a screenshot of the user's current screen and save it as PNG. "
                "Use when the user asks you to capture, grab, or screenshot the screen. "
                "After taking it, you can OCR it with ocr_image if they want the text."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "save_as": {"type": "string", "description": "Optional filename. Defaults to timestamped."},
                },
                "required": [],
            },
        },
    },
}