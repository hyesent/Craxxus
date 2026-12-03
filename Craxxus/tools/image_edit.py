"""Image editing — crop, resize, rotate, add text. Uses Pillow."""

import time
from pathlib import Path

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _out_path(orig: Path, suffix: str) -> Path:
    out_dir = FILES_DIR / "images"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / f"{orig.stem}_{int(time.time())}{suffix}"


def image_resize(path: str, width: int = 0, height: int = 0,
                 out: str = "") -> dict:
    """Resize image keeping aspect ratio if only one dimension given."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        img = Image.open(p)
        w, h = img.size
        if width and height:
            new_size = (width, height)
        elif width:
            new_size = (width, int(h * width / w))
        elif height:
            new_size = (int(w * height / h), height)
        else:
            return {"ok": False, "error": "width or height required"}
        img = img.resize(new_size, Image.LANCZOS)
        dst = _resolve(out) if out else _out_path(p, p.suffix or ".png")
        img.save(dst)
        return {"ok": True, "path": str(dst),
                "old_size": (w, h), "new_size": new_size}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def image_crop(path: str, x: int, y: int, width: int, height: int,
               out: str = "") -> dict:
    """Crop image to a rectangle."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        img = Image.open(p)
        cropped = img.crop((x, y, x + width, y + height))
        dst = _resolve(out) if out else _out_path(p, p.suffix or ".png")
        cropped.save(dst)
        return {"ok": True, "path": str(dst), "size": cropped.size}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def image_rotate(path: str, degrees: int, out: str = "") -> dict:
    """Rotate image clockwise by the requested number of degrees."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        img = Image.open(p)
        rotated = img.rotate(-degrees, expand=True)
        dst = _resolve(out) if out else _out_path(p, p.suffix or ".png")
        rotated.save(dst)
        return {"ok": True, "path": str(dst), "size": rotated.size}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def image_add_text(path: str, text: str, x: int = 10, y: int = 10,
                   size: int = 32, color: str = "#ffffff", out: str = "") -> dict:
    """Draw text on an image."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}

    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        img = Image.open(p).convert("RGBA")
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("arial.ttf", size)
        except Exception:
            font = ImageFont.load_default()
        draw.text((x, y), text, fill=color, font=font)
        dst = _resolve(out) if out else _out_path(p, ".png")
        img.convert("RGB").save(dst)
        return {"ok": True, "path": str(dst)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "image_resize": {
        "fn": image_resize,
        "schema": {
            "name": "image_resize",
            "description": "Resize an image. If only one dimension is given, aspect ratio is preserved.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                    "out": {"type": "string", "description": "Optional output path."},
                },
                "required": ["path"],
            },
        },
    },
    "image_crop": {
        "fn": image_crop,
        "schema": {
            "name": "image_crop",
            "description": "Crop an image to a rectangle (x, y, width, height).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                    "width": {"type": "integer"},
                    "height": {"type": "integer"},
                    "out": {"type": "string"},
                },
                "required": ["path", "x", "y", "width", "height"],
            },
        },
    },
    "image_rotate": {
        "fn": image_rotate,
        "schema": {
            "name": "image_rotate",
            "description": "Rotate an image by degrees (clockwise).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "degrees": {"type": "integer"},
                    "out": {"type": "string"},
                },
                "required": ["path", "degrees"],
            },
        },
    },
    "image_add_text": {
        "fn": image_add_text,
        "schema": {
            "name": "image_add_text",
            "description": "Draw text on an image at (x, y).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "text": {"type": "string"},
                    "x": {"type": "integer", "description": "Default 10."},
                    "y": {"type": "integer", "description": "Default 10."},
                    "size": {"type": "integer", "description": "Font size, default 32."},
                    "color": {"type": "string", "description": "Hex color, default #ffffff."},
                    "out": {"type": "string"},
                },
                "required": ["path", "text"],
            },
        },
    },
}