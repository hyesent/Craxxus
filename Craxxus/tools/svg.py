"""SVG tools: create from JSON spec, render to PNG, preview in browser."""

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from config import FILES_DIR


SVG_DIR = FILES_DIR / "svg"
SVG_DIR.mkdir(parents=True, exist_ok=True)

SVG_NS = "http://www.w3.org/2000/svg"

# SVG element name → list of allowed attribute names (in our spec)
ALLOWED = {
    "rect":     ["x", "y", "width", "height", "rx", "ry",
                 "fill", "stroke", "stroke_width", "opacity"],
    "circle":   ["cx", "cy", "r", "fill", "stroke", "stroke_width", "opacity"],
    "ellipse":  ["cx", "cy", "rx", "ry", "fill", "stroke", "stroke_width", "opacity"],
    "line":     ["x1", "y1", "x2", "y2", "stroke", "stroke_width", "opacity"],
    "polyline": ["points", "fill", "stroke", "stroke_width", "opacity"],
    "polygon":  ["points", "fill", "stroke", "stroke_width", "opacity"],
    "path":     ["d", "fill", "stroke", "stroke_width", "opacity"],
    "text":     ["x", "y", "text", "font_size", "font_family",
                 "fill", "text_anchor", "font_weight", "opacity"],
    "group":    ["transform", "opacity", "elements"],
}


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


# ----------------------------------------------------------------- builder

def _attr_name(key: str) -> str:
    """snake_case → kebab-case for SVG attribute names."""
    return key.replace("_", "-")


def _build_element(el: dict) -> ET.Element:
    if not isinstance(el, dict):
        raise ValueError(f"element must be a dict, got {type(el).__name__}")
    kind = el.get("type")
    if kind not in ALLOWED:
        raise ValueError(f"unknown element type: {kind!r}. "
                         f"Allowed: {sorted(ALLOWED.keys())}")

    node = ET.Element(kind)

    # handle group children specially
    if kind == "group":
        for child in el.get("elements", []) or []:
            node.append(_build_element(child))

    # copy allowed attributes
    for key in ALLOWED[kind]:
        if key not in el:
            continue
        if key == "elements":
            continue
        val = el[key]
        if val is None:
            continue
        # text content is handled separately
        if kind == "text" and key == "text":
            node.text = str(val)
            continue
        node.set(_attr_name(key), str(val))

    if kind == "text" and "text" not in el:
        node.text = ""

    return node


def _spec_to_svg(spec: dict) -> str:
    if not isinstance(spec, dict):
        raise ValueError("spec must be a JSON object")

    width = int(spec.get("width", 400))
    height = int(spec.get("height", 400))
    background = spec.get("background")
    viewbox = spec.get("viewBox") or spec.get("viewbox") or f"0 0 {width} {height}"

    root = ET.Element("svg", {
        "xmlns": SVG_NS,
        "width": str(width),
        "height": str(height),
        "viewBox": str(viewbox),
    })

    if background:
        bg = ET.SubElement(root, "rect", {
            "x": "0", "y": "0",
            "width": str(width), "height": str(height),
            "fill": str(background),
        })

    elements = spec.get("elements") or []
    if not isinstance(elements, list):
        raise ValueError("'elements' must be a list")

    for el in elements:
        root.append(_build_element(el))

    # pretty-print
    try:
        ET.indent(root, space="  ")
    except AttributeError:
        pass

    return ET.tostring(root, encoding="unicode")


# ----------------------------------------------------------------- tools

def svg_create(spec: dict, name: str = "drawing") -> dict:
    """Create an SVG file from a JSON spec and return the generated SVG text."""
    if not isinstance(spec, dict):
        if isinstance(spec, str):
            try:
                spec = json.loads(spec)
            except json.JSONDecodeError as e:
                return {"ok": False, "error": f"spec is not valid JSON: {e}"}
        else:
            return {"ok": False, "error": f"spec must be a dict or JSON string, got {type(spec).__name__}"}

    try:
        svg_text = _spec_to_svg(spec)
    except ValueError as e:
        return {"ok": False, "error": f"invalid spec: {e}"}
    except Exception as e:
        return {"ok": False, "error": f"build failed: {type(e).__name__}: {e}"}

    safe = "".join(c for c in name if c.isalnum() or c in "-_") or "drawing"
    if not safe.endswith(".svg"):
        safe += ".svg"
    out_path = SVG_DIR / safe

    try:
        out_path.write_text(svg_text, encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": f"write failed: {e}"}

    return {
        "ok": True,
        "path": str(out_path),
        "bytes": len(svg_text.encode("utf-8")),
        "elements": len(spec.get("elements") or []),
        # Keep the generated source available to the agent/UI so an SVG
        # request can be shown as real SVG code instead of the internal JSON spec.
        "svg": svg_text,
    }


def svg_render(path: str, out_png: str | None = None) -> dict:
    """Render an SVG file to PNG. Tries cairosvg first, then svglib."""
    src = _resolve(path)
    if not src.exists():
        return {"ok": False, "error": f"file not found: {src}"}
    if src.suffix.lower() != ".svg":
        return {"ok": False, "error": f"not an SVG: {src}"}

    if out_png:
        dst = _resolve(out_png)
    else:
        dst = src.with_suffix(".png")

    # try cairosvg
    try:
        import cairosvg
        cairosvg.svg2png(url=str(src), write_to=str(dst))
        return {"ok": True, "png": str(dst), "renderer": "cairosvg"}
    except ImportError:
        pass
    except Exception as e:
        cairo_err = f"cairosvg: {type(e).__name__}: {e}"
    else:
        cairo_err = None

    # fallback: svglib + reportlab
    try:
        from svglib.svglib import svg2rlg
        from reportlab.graphics import renderPM
        drawing = svg2rlg(str(src))
        if drawing is None:
            return {"ok": False, "error": "svglib could not parse the SVG"}
        renderPM.drawToFile(drawing, str(dst), fmt="PNG")
        return {"ok": True, "png": str(dst), "renderer": "svglib"}
    except ImportError as e:
        return {
            "ok": False,
            "error": (
                "no SVG renderer available. Install one of:\n"
                "  pip install cairosvg\n"
                "  pip install svglib reportlab"
            ),
            "detail": cairo_err,
        }
    except Exception as e:
        return {"ok": False, "error": f"svglib render failed: {type(e).__name__}: {e}"}


def svg_preview(path: str) -> dict:
    """Open an SVG file in the default browser."""
    src = _resolve(path)
    if not src.exists():
        return {"ok": False, "error": f"file not found: {src}"}
    try:
        import webbrowser
        webbrowser.open(src.as_uri())
        return {"ok": True, "opened": str(src)}
    except Exception as e:
        return {"ok": False, "error": f"could not open browser: {e}"}


# ----------------------------------------------------------------- schemas

_SVG_DESCRIPTION = (
    "Create a SIMPLE SVG image using an internal JSON construction spec. Use this "
    "for logos, icons, badges, small diagrams, and straightforward static artwork. "
    "The JSON spec is an internal input format and should NOT be shown to the "
    "user as the SVG itself. After creation, return the generated SVG source "
    "inside a fenced ```svg``` code block when the user asks for the SVG/code, "
    "and use svg_render when a PNG/rendered image is requested. "
    "Do NOT use this for complex/programmatic SVGs, large infographics, dashboards, "
    "architecture diagrams, advanced gradients/filters/clipPaths, many nested groups, "
    "or requests that ask to generate the SVG as a file with Python; use python_run instead. "
    "Supported element types: rect, circle, ellipse, line, polyline, polygon, "
    "path, text, group."
)

_SPEC_SHAPE = (
    "JSON spec. Example: "
    '{"width":200,"height":200,"background":"#ffffff",'
    '"elements":[{"type":"circle","cx":100,"cy":100,"r":80,"fill":"#e63946"},'
    '{"type":"text","x":100,"y":110,"text":"R","font_size":64,'
    '"fill":"#ffffff","text_anchor":"middle"}]}'
)

TOOLS = {
    "svg_create": {
        "fn": svg_create,
        "schema": {
            "name": "svg_create",
            "description": _SVG_DESCRIPTION,
            "parameters": {
                "type": "object",
                "properties": {
                    "spec": {
                        "type": "object",
                        "description": _SPEC_SHAPE,
                    },
                    "name": {
                        "type": "string",
                        "description": "Filename without extension, e.g. 'logo'. Default 'drawing'.",
                    },
                },
                "required": ["spec"],
            },
        },
    },
    "svg_render": {
        "fn": svg_render,
        "schema": {
            "name": "svg_render",
            "description": (
                "Render an SVG file to a PNG image. "
                "Use after svg_create when the user wants to SEE the image, "
                "or when they ask you to 'show', 'display', or 'preview' an SVG. "
                "Returns the PNG path."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path to the .svg file (from svg_create).",
                    },
                    "out_png": {
                        "type": "string",
                        "description": "Optional output PNG path. Defaults to same name as SVG.",
                    },
                },
                "required": ["path"],
            },
        },
    },
    "svg_preview": {
        "fn": svg_preview,
        "schema": {
            "name": "svg_preview",
            "description": "Open an SVG file in the user's default browser.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to the .svg file."},
                },
                "required": ["path"],
            },
        },
    },
}