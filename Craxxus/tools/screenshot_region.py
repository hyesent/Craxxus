"""Screenshot a rectangle of the screen."""

import time
from pathlib import Path

from config import FILES_DIR


def screenshot_region(x: int, y: int, width: int, height: int,
                      name: str = "") -> dict:
    """Capture a rectangular region of the screen."""
    try:
        from PIL import ImageGrab
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}

    out_dir = FILES_DIR / "screenshots"
    out_dir.mkdir(parents=True, exist_ok=True)

    fname = name or f"region_{int(time.time())}.png"
    if not fname.endswith(".png"):
        fname += ".png"
    out = out_dir / fname

    try:
        img = ImageGrab.grab(bbox=(x, y, x + width, y + height))
        img.save(out, "PNG")
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {"ok": True, "path": str(out), "size": img.size}


TOOLS = {
    "screenshot_region": {
        "fn": screenshot_region,
        "schema": {
            "name": "screenshot_region",
            "description": "Capture a rectangle of the screen (x, y, width, height).",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                    "name": {"type": "string"},
                },
                "required": ["x", "y", "width", "height"],
            },
        },
    },
}