"""Image Studio intelligence: web image research, asset ingestion, design blueprints, pieces, critique, and targeted edits."""
from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

from config import CACHE_DIR, FILES_DIR

ROOT = FILES_DIR / "image_studio"
ASSETS = ROOT / "assets"
PIECES = ROOT / "pieces"
ROOT.mkdir(parents=True, exist_ok=True)
ASSETS.mkdir(parents=True, exist_ok=True)
PIECES.mkdir(parents=True, exist_ok=True)


def _safe(s: str, default: str = "asset") -> str:
    s = Path(str(s or default)).name
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._")
    return s or default


def _cache_path(key: str) -> Path:
    d = CACHE_DIR / "image_search"
    d.mkdir(parents=True, exist_ok=True)
    return d / (hashlib.sha256(key.encode()).hexdigest() + ".json")


def image_search(query: str, max_results: int = 8) -> dict:
    """Search the web for image references/assets using DuckDuckGo Images. Returns metadata only; fetch assets explicitly."""
    if not isinstance(query, str) or not query.strip():
        return {"ok": False, "error": "query must be non-empty"}
    max_results = max(1, min(int(max_results or 8), 15))
    key = f"{query.strip()}|{max_results}"
    cp = _cache_path(key)
    if cp.exists() and time.time() - cp.stat().st_mtime < 3600:
        try:
            out = json.loads(cp.read_text(encoding="utf-8")); out["cached"] = True; return out
        except Exception:
            pass
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            raw = list(ddgs.images(query, max_results=max_results))
    except ImportError:
        return {"ok": False, "error": "ddgs not installed: pip install ddgs"}
    except Exception as e:
        return {"ok": False, "error": f"image search failed: {type(e).__name__}: {e}"}
    results = []
    for item in raw:
        results.append({
            "title": item.get("title", ""),
            "image_url": item.get("image") or item.get("thumbnail") or item.get("url", ""),
            "source_url": item.get("url", "") or item.get("source", ""),
            "thumbnail_url": item.get("thumbnail", ""),
            "source": item.get("source", ""),
            "width": item.get("width"),
            "height": item.get("height"),
        })
    out = {"ok": True, "query": query.strip(), "count": len(results), "results": results,
           "note": "Search results are references. Fetch/import an asset only when it is needed."}
    try: cp.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    except Exception: pass
    return out


def image_asset_fetch(url: str, name: str = "", max_bytes: int = 12_000_000) -> dict:
    """Fetch a web image into Craxxus' local asset library with provenance metadata."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "url must start with http:// or https://"}
    max_bytes = max(1024, min(int(max_bytes or 12_000_000), 30_000_000))
    req = urllib.request.Request(url, headers={"User-Agent": "Craxxus/1.0 ImageStudio"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].lower()
            if ctype and not ctype.startswith("image/"):
                return {"ok": False, "error": f"URL is not an image: {ctype}"}
            data = r.read(max_bytes + 1)
            if len(data) > max_bytes:
                return {"ok": False, "error": f"image exceeds {max_bytes} byte limit"}
    except Exception as e:
        return {"ok": False, "error": f"asset fetch failed: {type(e).__name__}: {e}"}
    ext = {"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif","image/tiff":".tiff","image/svg+xml":".svg"}.get(ctype, Path(url.split("?",1)[0]).suffix.lower() or ".img")
    if ext not in {".jpg",".jpeg",".png",".webp",".gif",".tiff",".svg"}:
        return {"ok": False, "error": f"unsupported image type: {ctype or ext}"}
    filename = _safe(name or Path(url.split("?",1)[0]).stem or "asset")
    if not filename.lower().endswith(ext): filename += ext
    path = ASSETS / filename
    if path.exists(): path = ASSETS / f"{path.stem}_{int(time.time())}{path.suffix}"
    path.write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    meta = {"path": str(path), "source_url": url, "content_type": ctype, "size_bytes": len(data), "sha256": sha, "fetched_at": time.time()}
    path.with_suffix(path.suffix + ".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"ok": True, **meta}


def image_design_blueprint(artifact: str, style: str = "", purpose: str = "", width: int = 1080, height: int = 1350,
                           headline: str = "", content: str = "", brand: dict | None = None) -> dict:
    """Create a deterministic design blueprint the agent can use before composing a visual."""
    artifact = (artifact or "poster").lower().replace(" ", "_")
    families = {
        "poster":"promotional/event poster", "flyer":"promotional flyer", "social_post":"social graphic",
        "thumbnail":"video thumbnail", "story":"vertical social story", "banner":"web/banner graphic",
        "logo":"brand mark", "brand_board":"brand identity board", "invitation":"invitation", "certificate":"certificate",
    }
    family = families.get(artifact, artifact.replace("_", " "))
    style = style or "modern editorial"
    wide = width >= height * 1.25
    tall = height >= width * 1.25
    layout = "vertical editorial" if tall else "wide focal" if wide else "balanced modular"
    blueprint = {
        "version": 1, "artifact": artifact, "family": family, "purpose": purpose or family,
        "canvas": {"width": int(width), "height": int(height), "aspect_ratio": round(width / height, 4)},
        "style": style,
        "composition": {
            "layout": layout, "focal_point": "upper-middle" if tall else "center",
            "grid": "12-column", "safe_margin_percent": 6, "negative_space": "intentional",
            "hierarchy": ["headline", "primary_visual", "supporting_content", "brand", "cta"],
            "balance": "asymmetric with controlled visual weight",
        },
        "typography": {
            "headline": {"role":"display", "weight":"bold", "max_lines":2, "alignment":"left" if not artifact == "logo" else "center"},
            "body": {"role":"supporting", "readability_priority":True},
            "guidance":["strong size contrast", "controlled line length", "consistent tracking", "optical alignment"],
        },
        "color": {"strategy":"coherent palette derived from subject/style", "contrast":"high enough for primary text"},
        "layers": ["background", "primary_visual", "decorative_elements", "headline", "supporting_text", "brand", "cta"],
        "constraints": {"headline": headline, "content": content, "brand": brand or {}},
        "revision_model": "preserve layer identity and revise only requested targets",
    }
    return {"ok": True, "blueprint": blueprint}


def visual_piece_create(kind: str, name: str = "piece", width: int = 256, height: int = 256,
                        fill: str = "#ffffff", stroke: str = "#000000", stroke_width: int = 0,
                        label: str = "", transparent: bool = True) -> dict:
    """Create a small deterministic SVG visual component for composition."""
    kind = (kind or "circle").lower()
    width, height = max(8, min(int(width), 4096)), max(8, min(int(height), 4096))
    sw = max(0, int(stroke_width))
    bg = "" if transparent else f'<rect width="{width}" height="{height}" fill="{fill}"/>'
    elems = []
    if kind == "circle": elems = [f'<circle cx="{width/2:g}" cy="{height/2:g}" r="{min(width,height)*.38:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>']
    elif kind == "square": elems = [f'<rect x="{width*.12:g}" y="{height*.12:g}" width="{width*.76:g}" height="{height*.76:g}" rx="{min(width,height)*.08:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>']
    elif kind == "diamond": elems = [f'<polygon points="{width/2:g},0 {width:g},{height/2:g} {width/2:g},{height:g} 0,{height/2:g}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>']
    elif kind == "spark":
        pts=[]
        import math
        for i in range(16):
            a=math.pi*2*i/16-math.pi/2; r=min(width,height)*(.46 if i%2==0 else .16); pts.append(f"{width/2+r*math.cos(a):g},{height/2+r*math.sin(a):g}")
        elems=[f'<polygon points="{" ".join(pts)}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>']
    elif kind == "divider": elems=[f'<line x1="{width*.1:g}" y1="{height/2:g}" x2="{width*.9:g}" y2="{height/2:g}" stroke="{stroke or fill}" stroke-width="{max(1,sw or 2)}"/>']
    elif kind == "badge": elems=[f'<circle cx="{width/2:g}" cy="{height/2:g}" r="{min(width,height)*.43:g}" fill="{fill}" stroke="{stroke}" stroke-width="{max(1,sw)}"/>', f'<text x="{width/2:g}" y="{height/2+8:g}" text-anchor="middle" font-family="sans-serif" font-size="{max(12,int(min(width,height)*.13))}" fill="{stroke}">{_xml(label or "★")}</text>']
    elif kind == "dots":
        for y in range(4):
            for x in range(4): elems.append(f'<circle cx="{width*.25*x/3+width*.125:g}" cy="{height*.25*y/3+height*.125:g}" r="{min(width,height)*.035:g}" fill="{fill}"/>')
    else: return {"ok":False,"error":"unsupported piece kind; use circle, square, diamond, spark, divider, badge, or dots"}
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">{bg}{"".join(elems)}</svg>'
    path=PIECES / (_safe(name,"piece") + ".svg")
    if path.exists(): path=PIECES / f"{path.stem}_{int(time.time())}.svg"
    path.write_text(svg, encoding="utf-8")
    result={"ok":True,"path":str(path),"kind":kind,"width":width,"height":height,"svg":svg}
    try:
        import cairosvg
        png=path.with_suffix(".png")
        cairosvg.svg2png(bytestring=svg.encode("utf-8"), write_to=str(png), output_width=width, output_height=height)
        result["png_path"]=str(png)
    except Exception:
        result["png_path"]=None
    return result


def image_project_critique(project: str, page: int = 1) -> dict:
    """Critique structured composition deterministically: bounds, hierarchy, overlap, readability signals, and missing design roles."""
    from tools.image_studio import _load
    try: p=_load(project)
    except Exception as e: return {"ok":False,"error":str(e)}
    if page < 1 or page > len(p.get("pages",[])): return {"ok":False,"error":"invalid page"}
    layers=[x for x in p["pages"][page-1].get("layers",[]) if x.get("visible",True) and x.get("type")!="group"]
    W,H=p["width"],p["height"]
    issues=[]; warnings=[]; roles={str(x.get("role","")).lower() for x in layers}
    for l in layers:
        x,y,w,h=[int(l.get(k,l.get(k[0],0))) for k in ("x","y","width","height")]
        if x < 0 or y < 0 or x+w > W or y+h > H: issues.append({"type":"out_of_bounds","layer":l["id"],"name":l.get("name")})
        if l.get("type")=="text":
            txt=str(l.get("text","")).strip()
            if not txt: warnings.append({"type":"empty_text","layer":l["id"]})
            if int(l.get("size",l.get("font_size",0)) or 0) < 12: warnings.append({"type":"small_text","layer":l["id"]})
    for i,a in enumerate(layers):
        ax,ay,aw,ah=[int(a.get(k,a.get(k[0],0))) for k in ("x","y","width","height")]
        for b in layers[i+1:]:
            bx,by,bw,bh=[int(b.get(k,b.get(k[0],0))) for k in ("x","y","width","height")]
            if ax < bx+bw and ax+aw > bx and ay < by+bh and ay+ah > by:
                if a.get("type")=="text" or b.get("type")=="text":
                    warnings.append({"type":"text_overlap","layers":[a["id"],b["id"]]})
    for required in ("headline", "brand"):
        if required not in roles and not any(required in str(x.get("name","")).lower() for x in layers):
            warnings.append({"type":"missing_role","role":required})
    score=max(0,100-len(issues)*18-len(warnings)*7)
    return {"ok":True,"score":score,"issues":issues,"warnings":warnings,"layer_count":len(layers),"recommendation":"fix critical bounds/overlap issues before export" if issues else "composition passes deterministic structural checks; inspect final render visually"}


def image_project_revision(project: str, target: str, updates: dict, page: int = 1) -> dict:
    """Apply a targeted revision by layer id or exact layer name; preserves all unrelated layers."""
    from tools.image_studio import _load, image_layer_update
    try: p=_load(project)
    except Exception as e: return {"ok":False,"error":str(e)}
    if page < 1 or page > len(p.get("pages",[])): return {"ok":False,"error":"invalid page"}
    layers=p["pages"][page-1].get("layers",[])
    t=str(target).strip().lower()
    matches=[x for x in layers if str(x.get("id","")).lower()==t or str(x.get("name","")).strip().lower()==t]
    if not matches:
        matches=[x for x in layers if t and t in str(x.get("name","")).lower()]
    if len(matches)!=1: return {"ok":False,"error":"target must resolve to exactly one layer","matches":[{"id":x.get("id"),"name":x.get("name")} for x in matches]}
    return image_layer_update(project,matches[0]["id"],updates,page)


def _xml(s: str) -> str:
    return str(s).replace("&","&amp;").replace("<","&lt;").replace(">","&gt;").replace('"','&quot;')


def _schema(name, desc, props, req):
    return {"name":name,"description":desc,"parameters":{"type":"object","properties":props,"required":req}}

TOOLS={
    "image_search":{"fn":image_search,"schema":_schema("image_search","Search the web for image references/assets. Returns image URLs and source metadata; does not download them.",{"query":{"type":"string"},"max_results":{"type":"integer"}},["query"])},
    "image_asset_fetch":{"fn":image_asset_fetch,"schema":_schema("image_asset_fetch","Download a web image into the local Image Studio asset library and record provenance/hash metadata.",{"url":{"type":"string"},"name":{"type":"string"},"max_bytes":{"type":"integer"}},["url"])},
    "image_design_blueprint":{"fn":image_design_blueprint,"schema":_schema("image_design_blueprint","Build a structured visual design blueprint before composition.",{"artifact":{"type":"string"},"style":{"type":"string"},"purpose":{"type":"string"},"width":{"type":"integer"},"height":{"type":"integer"},"headline":{"type":"string"},"content":{"type":"string"},"brand":{"type":"object"}},["artifact"])},
    "visual_piece_create":{"fn":visual_piece_create,"schema":_schema("visual_piece_create","Create a small deterministic SVG design component such as a badge, spark, shape, divider, or dot pattern.",{"kind":{"type":"string"},"name":{"type":"string"},"width":{"type":"integer"},"height":{"type":"integer"},"fill":{"type":"string"},"stroke":{"type":"string"},"stroke_width":{"type":"integer"},"label":{"type":"string"},"transparent":{"type":"boolean"}},["kind"])},
    "image_project_critique":{"fn":image_project_critique,"schema":_schema("image_project_critique","Run deterministic structural design QA on an Image Studio project page.",{"project":{"type":"string"},"page":{"type":"integer"}},["project"])},
    "image_project_revision":{"fn":image_project_revision,"schema":_schema("image_project_revision","Apply a targeted change to exactly one existing layer by id or name without regenerating unrelated layers.",{"project":{"type":"string"},"target":{"type":"string"},"updates":{"type":"object"},"page":{"type":"integer"}},["project","target","updates"])} ,
}
