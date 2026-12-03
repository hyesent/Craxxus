"""Higher-level image workspace tools built on Pillow.

These tools deliberately complement (not replace) the existing image_* tools.
They provide deterministic composition, layers, validation, comparison and
format conversion so the agent can plan image work one operation at a time.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    return p if p.is_absolute() else FILES_DIR / p


def _output(name: str, ext: str = ".png") -> Path:
    d = FILES_DIR / "images"
    d.mkdir(parents=True, exist_ok=True)
    safe = Path(name or f"composition_{int(time.time())}").name
    if not Path(safe).suffix:
        safe += ext
    return d / safe


def _color(value: Any, fallback=(0, 0, 0, 0)):
    if value is None:
        return fallback
    if isinstance(value, (list, tuple)):
        vals = list(value) + [255]
        return tuple(max(0, min(255, int(x))) for x in vals[:4])
    return str(value)


def image_canvas(width: int, height: int, background: str = "#00000000",
                 out: str = "") -> dict:
    """Create a blank RGBA image canvas with a solid background."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}
    if width <= 0 or height <= 0 or width > 12000 or height > 12000:
        return {"ok": False, "error": "width/height must be between 1 and 12000"}
    try:
        img = Image.new("RGBA", (width, height), _color(background))
        dst = _resolve(out) if out else _output(f"canvas_{int(time.time())}.png")
        dst.parent.mkdir(parents=True, exist_ok=True)
        img.save(dst, "PNG")
        return {"ok": True, "path": str(dst), "width": width, "height": height}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def image_compose(canvas_width: int, canvas_height: int,
                  layers: list[dict], background: str = "#00000000",
                  out: str = "", jpeg_quality: int = 92) -> dict:
    """Compose images and drawing layers in order.

    Layer types: image, rectangle, ellipse, line, polygon, text.
    Image layers support path, x/y, width/height, opacity and crop='fit|fill'.
    """
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}
    if canvas_width <= 0 or canvas_height <= 0 or canvas_width > 12000 or canvas_height > 12000:
        return {"ok": False, "error": "invalid canvas dimensions"}
    if not isinstance(layers, list) or len(layers) > 300:
        return {"ok": False, "error": "layers must be a list with at most 300 items"}
    try:
        base = Image.new("RGBA", (canvas_width, canvas_height), _color(background))
        warnings = []
        for i, layer in enumerate(layers):
            if not isinstance(layer, dict):
                warnings.append(f"layer {i}: ignored non-object")
                continue
            typ = str(layer.get("type", "")).lower()
            overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            if typ == "image":
                src = _resolve(str(layer.get("path", "")))
                if not src.exists():
                    return {"ok": False, "error": f"layer {i}: image not found: {src}"}
                with Image.open(src) as im:
                    im = im.convert("RGBA")
                    x, y = int(layer.get("x", 0)), int(layer.get("y", 0))
                    w = int(layer.get("width", im.width))
                    h = int(layer.get("height", im.height))
                    if w <= 0 or h <= 0:
                        return {"ok": False, "error": f"layer {i}: invalid image size"}
                    crop = str(layer.get("crop", "fit")).lower()
                    if crop == "fill":
                        im = ImageOps.fit(im, (w, h), method=Image.Resampling.LANCZOS)
                    else:
                        im.thumbnail((w, h), Image.Resampling.LANCZOS)
                    opacity = max(0, min(100, int(layer.get("opacity", 100))))
                    if opacity < 100:
                        alpha = im.getchannel("A").point(lambda a: a * opacity // 100)
                        im.putalpha(alpha)
                    overlay.alpha_composite(im, (x, y))
            elif typ == "rectangle":
                x, y = int(layer.get("x", 0)), int(layer.get("y", 0))
                w, h = int(layer.get("width", 0)), int(layer.get("height", 0))
                draw.rounded_rectangle((x, y, x+w, y+h), radius=max(0, int(layer.get("radius", 0))),
                                       fill=_color(layer.get("fill"), (0,0,0,0)),
                                       outline=_color(layer.get("outline")) if layer.get("outline") else None,
                                       width=max(1, int(layer.get("outline_width", 1))))
            elif typ == "ellipse":
                x, y = int(layer.get("x", 0)), int(layer.get("y", 0))
                w, h = int(layer.get("width", 0)), int(layer.get("height", 0))
                draw.ellipse((x, y, x+w, y+h), fill=_color(layer.get("fill"), (0,0,0,0)),
                             outline=_color(layer.get("outline")) if layer.get("outline") else None,
                             width=max(1, int(layer.get("outline_width", 1))))
            elif typ == "line":
                pts = layer.get("points") or []
                draw.line([(int(p[0]), int(p[1])) for p in pts], fill=_color(layer.get("fill"), "white"),
                          width=max(1, int(layer.get("width", 2))))
            elif typ == "polygon":
                pts = layer.get("points") or []
                draw.polygon([(int(p[0]), int(p[1])) for p in pts], fill=_color(layer.get("fill"), "white"))
            elif typ == "text":
                text = str(layer.get("text", ""))
                font_size = max(1, min(1000, int(layer.get("size", 32))))
                font_path = layer.get("font")
                try:
                    font = ImageFont.truetype(str(font_path), font_size) if font_path else ImageFont.truetype("arial.ttf", font_size)
                except Exception:
                    font = ImageFont.load_default()
                draw.text((int(layer.get("x", 0)), int(layer.get("y", 0))), text,
                          font=font, fill=_color(layer.get("fill"), "white"),
                          anchor=layer.get("anchor"))
            else:
                warnings.append(f"layer {i}: unsupported type '{typ}'")
                continue
            base = Image.alpha_composite(base, overlay)
        dst = _resolve(out) if out else _output(f"composition_{int(time.time())}.png")
        dst.parent.mkdir(parents=True, exist_ok=True)
        base.save(dst, "PNG")
        return {"ok": True, "path": str(dst), "width": canvas_width, "height": canvas_height,
                "layers": len(layers), "warnings": warnings}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def image_convert(path: str, format: str, out: str = "", quality: int = 92) -> dict:
    """Convert an image to PNG, JPEG, WEBP, or TIFF."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    fmt = str(format).upper().replace("JPG", "JPEG")
    allowed = {"PNG", "JPEG", "WEBP", "TIFF"}
    if fmt not in allowed:
        return {"ok": False, "error": f"unsupported format: {format}; use PNG/JPEG/WEBP/TIFF"}
    try:
        with Image.open(p) as img:
            if fmt == "JPEG" and img.mode in ("RGBA", "LA", "P"):
                bg = Image.new("RGB", img.size, "white")
                if "A" in img.getbands():
                    bg.paste(img.convert("RGBA"), mask=img.convert("RGBA").getchannel("A"))
                else:
                    bg.paste(img.convert("RGB"))
                img = bg
            elif fmt != "JPEG":
                img = img.copy()
            dst = _resolve(out) if out else _output(f"{p.stem}_{fmt.lower()}", "." + fmt.lower())
            dst.parent.mkdir(parents=True, exist_ok=True)
            kwargs = {"quality": max(1, min(100, int(quality)))} if fmt in ("JPEG", "WEBP") else {}
            img.save(dst, fmt, **kwargs)
        return {"ok": True, "path": str(dst), "format": fmt, "size_bytes": dst.stat().st_size}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def image_validate(path: str, min_width: int = 1, min_height: int = 1) -> dict:
    """Validate that an image opens, has usable dimensions, and is not corrupt."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        with Image.open(p) as img:
            img.verify()
        with Image.open(p) as img:
            w, h = img.size
            if w < min_width or h < min_height:
                return {"ok": False, "error": f"image is smaller than required: {w}x{h}", "width": w, "height": h}
            return {"ok": True, "path": str(p), "width": w, "height": h, "format": img.format,
                    "mode": img.mode, "size_bytes": p.stat().st_size}
    except Exception as e:
        return {"ok": False, "error": f"invalid/corrupt image: {type(e).__name__}: {e}"}


def image_compare(path_a: str, path_b: str, out: str = "") -> dict:
    """Compare two images and optionally write an absolute pixel difference image."""
    try:
        from PIL import Image, ImageChops, ImageStat
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}
    a, b = _resolve(path_a), _resolve(path_b)
    if not a.exists() or not b.exists():
        return {"ok": False, "error": "one or both images not found"}
    try:
        with Image.open(a) as ia, Image.open(b) as ib:
            ia, ib = ia.convert("RGBA"), ib.convert("RGBA")
            same_size = ia.size == ib.size
            if not same_size:
                ib = ib.resize(ia.size, Image.Resampling.LANCZOS)
            diff = ImageChops.difference(ia, ib)
            stat = ImageStat.Stat(diff)
            mean = sum(stat.mean) / len(stat.mean)
            bbox = diff.getbbox()
            result = {"ok": True, "same_size": same_size, "size_a": ia.size, "size_b": Image.open(b).size,
                      "mean_absolute_difference": round(mean, 4), "identical": bbox is None}
            if out:
                dst = _resolve(out)
                dst.parent.mkdir(parents=True, exist_ok=True)
                diff.save(dst, "PNG")
                result["diff_path"] = str(dst)
            return result
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def image_compose_from_json(canvas_width: int, canvas_height: int, layers_json: str,
                            background: str = "#00000000", out: str = "") -> dict:
    """JSON-friendly wrapper for image_compose, useful for model-generated layer specs."""
    try:
        layers = json.loads(layers_json)
    except Exception as e:
        return {"ok": False, "error": f"invalid layers JSON: {e}"}
    return image_compose(canvas_width, canvas_height, layers, background, out)


TOOLS = {}

def _schema(name, description, properties, required):
    return {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}

TOOLS.update({
    "image_canvas": {"fn": image_canvas, "schema": _schema("image_canvas", "Create a blank RGBA image canvas with a solid background.",
        {"width":{"type":"integer"},"height":{"type":"integer"},"background":{"type":"string"},"out":{"type":"string"}}, ["width","height"])},
    "image_compose": {"fn": image_compose, "schema": _schema("image_compose", "Compose multiple image and drawing layers on a canvas. Supports image, rectangle, ellipse, line, polygon, and text layers with precise coordinates.",
        {"canvas_width":{"type":"integer"},"canvas_height":{"type":"integer"},"layers":{"type":"array"},"background":{"type":"string"},"out":{"type":"string"},"jpeg_quality":{"type":"integer"}}, ["canvas_width","canvas_height","layers"])},
    "image_compose_from_json": {"fn": image_compose_from_json, "schema": _schema("image_compose_from_json", "Compose an image from a JSON layer specification.",
        {"canvas_width":{"type":"integer"},"canvas_height":{"type":"integer"},"layers_json":{"type":"string"},"background":{"type":"string"},"out":{"type":"string"}}, ["canvas_width","canvas_height","layers_json"])},
    "image_convert": {"fn": image_convert, "schema": _schema("image_convert", "Convert an image to PNG, JPEG, WEBP, or TIFF.",
        {"path":{"type":"string"},"format":{"type":"string"},"out":{"type":"string"},"quality":{"type":"integer"}}, ["path","format"])},
    "image_validate": {"fn": image_validate, "schema": _schema("image_validate", "Validate that an image is readable and meets minimum dimensions.",
        {"path":{"type":"string"},"min_width":{"type":"integer"},"min_height":{"type":"integer"}}, ["path"])},
    "image_compare": {"fn": image_compare, "schema": _schema("image_compare", "Compare two images and optionally create a pixel-difference image.",
        {"path_a":{"type":"string"},"path_b":{"type":"string"},"out":{"type":"string"}}, ["path_a","path_b"])},
})
