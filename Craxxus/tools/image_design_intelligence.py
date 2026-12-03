"""Deterministic visual/design intelligence for Image Studio.

This layer gives the small agent structured design facts instead of asking it to
infer everything from a flat image. It intentionally uses lightweight local
analysis (Pillow + project JSON) and keeps the LLM as director.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path
from typing import Any


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(int(_clamp(x, 0, 255)) for x in rgb)


def image_visual_analyze(path: str, sample: int = 48) -> dict:
    """Analyze a raster image for dimensions, palette, contrast, brightness and visual balance."""
    try:
        from PIL import Image, ImageStat
    except ImportError:
        return {"ok": False, "error": "Pillow not installed"}
    p = Path(path).expanduser()
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        with Image.open(p) as im:
            im = im.convert("RGB")
            w, h = im.size
            small = im.resize((max(8, min(sample, w)), max(8, min(sample, h))))
            colors = small.getcolors(maxcolors=small.width * small.height) or []
            colors.sort(reverse=True)
            top = []
            for count, rgb in colors[:8]:
                top.append({"color": _hex(rgb), "share": round(count / (small.width * small.height), 4)})
            stat = ImageStat.Stat(im)
            mean = sum(stat.mean) / 3
            lum = (0.2126 * stat.mean[0] + 0.7152 * stat.mean[1] + 0.0722 * stat.mean[2])
            # Contrast proxy from luminance spread.
            px = list(small.get_flattened_data() if hasattr(small, "get_flattened_data") else small.getdata())
            ls = [0.2126*r + 0.7152*g + 0.0722*b for r,g,b in px]
            lmean = sum(ls) / len(ls)
            variance = sum((x-lmean)**2 for x in ls) / len(ls)
            spread = math.sqrt(variance)
            left = ImageStat.Stat(small.crop((0,0,max(1,small.width//2),small.height))).mean
            right = ImageStat.Stat(small.crop((small.width//2,0,small.width,small.height))).mean
            topm = ImageStat.Stat(small.crop((0,0,small.width,max(1,small.height//2)))).mean
            bot = ImageStat.Stat(small.crop((0,small.height//2,small.width,small.height))).mean
            horizontal_bias = round(sum(abs(left[i]-right[i]) for i in range(3))/3, 2)
            vertical_bias = round(sum(abs(topm[i]-bot[i]) for i in range(3))/3, 2)
            return {"ok": True, "path": str(p), "width": w, "height": h,
                    "aspect_ratio": round(w/h,4), "orientation": "portrait" if h>w else "landscape" if w>h else "square",
                    "brightness": round(lum,2), "contrast_proxy": round(spread,2),
                    "palette": top, "visual_balance": {"horizontal_bias":horizontal_bias,"vertical_bias":vertical_bias,
                    "dominant_side": "left" if horizontal_bias > 12 and sum(left) > sum(right) else "right" if horizontal_bias > 12 else "balanced",
                    "dominant_half": "top" if vertical_bias > 12 and sum(topm) > sum(bot) else "bottom" if vertical_bias > 12 else "balanced"}}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def design_grammar(artifact: str, purpose: str = "", audience: str = "", style: str = "", content_priority: list[str] | None = None) -> dict:
    """Translate a visual request into explicit design grammar for the agent."""
    a = (artifact or "poster").lower().replace(" ", "_")
    defaults = {
        "poster": ["headline","primary_visual","supporting_content","brand","cta"],
        "flyer": ["headline","offer_or_event","details","cta","brand"],
        "thumbnail": ["subject","headline","contrast","brand"],
        "social_post": ["hook","primary_visual","supporting_content","brand"],
        "story": ["hook","subject","cta","brand"],
        "banner": ["headline","visual","cta","brand"],
        "logo": ["symbol_or_wordmark","legibility","distinctiveness"],
        "brand_board": ["logo","palette","typography","imagery","rules"],
        "invitation": ["occasion","date_or_details","visual_mood","host_or_brand"],
    }
    priority = content_priority or defaults.get(a, ["headline","visual","supporting_content","brand","cta"])
    styles = {
        "minimal": {"density":"low","contrast":"controlled","whitespace":"high","ornament":"restrained"},
        "luxury": {"density":"low","contrast":"refined","whitespace":"high","ornament":"selective"},
        "editorial": {"density":"medium","contrast":"hierarchical","whitespace":"intentional","ornament":"typographic"},
        "bold": {"density":"medium-high","contrast":"high","whitespace":"strategic","ornament":"graphic"},
        "cinematic": {"density":"medium","contrast":"dramatic","whitespace":"atmospheric","ornament":"depth"},
        "cyberpunk": {"density":"high","contrast":"very-high","whitespace":"fragmented","ornament":"technical"},
    }
    key = next((k for k in styles if k in (style or "").lower()), "editorial")
    return {"ok":True,"grammar":{"artifact":a,"purpose":purpose,"audience":audience,"style":style or "editorial",
            "style_rules":styles[key],"content_priority":priority,
            "rules":["establish one dominant focal point","maintain readable hierarchy","keep required content inside safe areas",
                     "use repetition deliberately","preserve contrast between foreground and background","avoid decorative elements competing with the primary message"]}}


def typography_analyze(text: str, role: str = "headline", width: int = 1080, height: int = 1350, size: int = 84,
                       weight: str = "bold", align: str = "left", letter_spacing: float = 0, line_spacing: float = 1.1) -> dict:
    """Evaluate typography settings with lightweight layout heuristics."""
    text = str(text or "")
    words = len(text.split())
    chars = len(text)
    size = max(1, int(size))
    estimated_chars_per_line = max(1, int(width / max(size * 0.52, 1)))
    lines = max(1, math.ceil(chars / estimated_chars_per_line)) if text else 0
    issues=[]; recommendations=[]
    if role in {"headline","title","hook"} and size < max(24, int(min(width,height)*0.045)):
        issues.append("headline_size_may_be_too_small")
        recommendations.append("increase display size or reduce text length")
    if lines > 3 and role in {"headline","title","hook"}:
        issues.append("headline_wrap_excessive")
        recommendations.append("shorten headline, widen text box, or reduce tracking")
    if abs(letter_spacing) > size * 0.2:
        issues.append("tracking_extreme")
    if line_spacing < 0.85 or line_spacing > 1.8:
        issues.append("line_spacing_extreme")
    if words > 18 and role in {"headline","title","hook"}:
        issues.append("headline_too_long")
        recommendations.append("move supporting information into a secondary text layer")
    return {"ok":True,"typography":{"role":role,"chars":chars,"words":words,"estimated_lines":lines,
            "estimated_chars_per_line":estimated_chars_per_line,"size":size,"weight":weight,"align":align,
            "letter_spacing":letter_spacing,"line_spacing":line_spacing,"issues":issues,"recommendations":recommendations}}


def image_project_design_map(project: str, page: int = 1) -> dict:
    """Convert a persistent Image Studio page into a compact design map for the agent."""
    try:
        from tools.image_studio import _load
        p = _load(project)
    except Exception as e:
        return {"ok":False,"error":str(e)}
    pages=p.get("pages",[])
    if page < 1 or page > len(pages): return {"ok":False,"error":"invalid page"}
    W,H=p["width"],p["height"]
    layers=[]
    for l in pages[page-1].get("layers",[]):
        if l.get("type")=="group": continue
        x,y=int(l.get("x",0)),int(l.get("y",0)); w,h=int(l.get("width",0)),int(l.get("height",0))
        layers.append({"id":l.get("id"),"name":l.get("name"),"type":l.get("type"),"role":l.get("role"),
                       "bbox":[x,y,w,h],"normalized_bbox":[round(x/W,4),round(y/H,4),round(w/W,4),round(h/H,4)],
                       "visible":l.get("visible",True),"locked":l.get("locked",False),
                       "text":str(l.get("text",""))[:120] if l.get("type")=="text" else None})
    return {"ok":True,"design_map":{"canvas":{"width":W,"height":H},"background":p.get("background"),"template":p.get("template"),"layer_count":len(layers),"layers":layers}}


def image_project_qa(project: str, page: int = 1) -> dict:
    """Produce a richer structural QA report and a bounded list of suggested fixes."""
    from tools.image_intelligence import image_project_critique
    base=image_project_critique(project,page)
    if not base.get("ok"): return base
    dm=image_project_design_map(project,page)
    layers=(dm.get("design_map") or {}).get("layers",[])
    suggestions=[]
    roles={str(x.get("role") or "").lower() for x in layers}
    names=" ".join(str(x.get("name") or "").lower() for x in layers)
    if "headline" not in roles and "headline" not in names and "title" not in names:
        suggestions.append({"priority":"medium","action":"establish a clear primary headline layer"})
    if len(layers)>14:
        suggestions.append({"priority":"low","action":"consider grouping decorative layers to reduce visual complexity"})
    text_layers=[x for x in layers if x.get("type")=="text"]
    if len(text_layers)>6:
        suggestions.append({"priority":"medium","action":"consolidate text hierarchy into primary, secondary and utility levels"})
    score=base.get("score",0)-min(20,len(suggestions)*4)
    return {"ok":True,"score":max(0,score),"structural":base,"design_map":dm.get("design_map"),"suggested_fixes":suggestions,
            "next_step":"apply only high-confidence fixes, then checkpoint and inspect the rendered artifact"}


def parse_design_revision(request: str) -> dict:
    """Extract likely targeted design edits from natural language without invoking an LLM."""
    s=(request or "").strip().lower()
    target=None
    for candidate in ("headline","title","logo","background","subtitle","cta","button","subject","texture","accent"):
        if candidate in s: target=candidate; break
    updates={}
    if any(x in s for x in ("bigger","larger","increase size","make it larger")): updates["_intent"]="increase_size"
    elif any(x in s for x in ("smaller","reduce size","make it smaller")): updates["_intent"]="decrease_size"
    if "left" in s: updates["align_hint"]="left"
    elif "right" in s: updates["align_hint"]="right"
    elif "center" in s: updates["align_hint"]="center"
    if "up" in s or "higher" in s: updates["move_y"]="up"
    elif "down" in s or "lower" in s: updates["move_y"]="down"
    if "move" in s or "shift" in s: updates["_intent_position"]="move"
    return {"ok":True,"target":target,"updates":updates,"confidence":0.85 if target and updates else 0.25,
            "needs_agent_resolution": not bool(target and updates)}


def _schema(name, desc, props, req):
    return {"name":name,"description":desc,"parameters":{"type":"object","properties":props,"required":req}}

TOOLS={
    "image_visual_analyze":{"fn":image_visual_analyze,"schema":_schema("image_visual_analyze","Analyze a raster image for dimensions, palette, brightness, contrast and visual balance without a large model.",{"path":{"type":"string"},"sample":{"type":"integer"}},["path"])},
    "design_grammar":{"fn":design_grammar,"schema":_schema("design_grammar","Turn an artifact, purpose, audience and style into explicit design rules and content hierarchy.",{"artifact":{"type":"string"},"purpose":{"type":"string"},"audience":{"type":"string"},"style":{"type":"string"},"content_priority":{"type":"array"}},["artifact"])},
    "typography_analyze":{"fn":typography_analyze,"schema":_schema("typography_analyze","Evaluate typography hierarchy, wrapping, tracking and line spacing with lightweight deterministic heuristics.",{"text":{"type":"string"},"role":{"type":"string"},"width":{"type":"integer"},"height":{"type":"integer"},"size":{"type":"integer"},"weight":{"type":"string"},"align":{"type":"string"},"letter_spacing":{"type":"number"},"line_spacing":{"type":"number"}},["text"])},
    "image_project_design_map":{"fn":image_project_design_map,"schema":_schema("image_project_design_map","Create a compact structured map of an Image Studio project's layers and composition.",{"project":{"type":"string"},"page":{"type":"integer"}},["project"])},
    "image_project_qa":{"fn":image_project_qa,"schema":_schema("image_project_qa","Run richer deterministic design QA and return bounded high-confidence improvement suggestions.",{"project":{"type":"string"},"page":{"type":"integer"}},["project"])},
    "parse_design_revision":{"fn":parse_design_revision,"schema":_schema("parse_design_revision","Parse a natural-language tweak request into a likely target and structured revision intent.",{"request":{"type":"string"}},["request"])},
}
