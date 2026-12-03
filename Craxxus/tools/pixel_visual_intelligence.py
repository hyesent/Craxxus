"""Pixel-level deterministic inspection for Image Studio.

This module treats rendered pixels as evidence. It does not infer semantic objects
from pixels; semantic claims remain the responsibility of the grounded/vision layers.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Any


def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def _luma(r, g, b):
    return 0.2126*r + 0.7152*g + 0.0722*b


def _sample_pixels(im, max_side=512):
    if max(im.size) > max_side:
        scale=max_side/max(im.size)
        im=im.resize((max(1,round(im.width*scale)),max(1,round(im.height*scale))))
    return im


def pixel_inspect(path: str, sample_side: int = 512) -> dict:
    """Inspect actual rendered pixels for measurable visual signals."""
    try:
        from PIL import Image, ImageStat, ImageFilter
    except ImportError:
        return {"ok":False,"error":"Pillow not installed"}
    p=Path(path).expanduser()
    if not p.exists(): return {"ok":False,"error":f"not found: {p}"}
    try:
        with Image.open(p) as src:
            im=src.convert("RGBA")
            original_size=im.size
            im=_sample_pixels(im,sample_side)
            w,h=im.size
            pix=list(im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata())
            n=len(pix)
            lum=[_luma(r,g,b) for r,g,b,a in pix]
            alpha=[a/255 for r,g,b,a in pix]
            mean=sum(lum)/n
            variance=sum((x-mean)**2 for x in lum)/n
            contrast=math.sqrt(variance)
            transparent=sum(1 for a in alpha if a < .02)/n
            opaque=sum(1 for a in alpha if a > .98)/n
            clipped_dark=sum(1 for x in lum if x <= 2)/n
            clipped_light=sum(1 for x in lum if x >= 253)/n

            # Adjacent-pixel gradient density: a lightweight edge/detail proxy.
            horiz=[]; vert=[]
            for y in range(h):
                row=y*w
                for x in range(w-1): horiz.append(abs(lum[row+x]-lum[row+x+1]))
            for y in range(h-1):
                row=y*w; nxt=(y+1)*w
                for x in range(w): vert.append(abs(lum[row+x]-lum[nxt+x]))
            grad=(sum(horiz)+sum(vert))/max(1,len(horiz)+len(vert))
            edge_density=sum(1 for x in horiz+vert if x >= 24)/max(1,len(horiz)+len(vert))

            # Entropy of quantized luminance: complexity signal, not semantic content.
            bins=[0]*16
            for x in lum: bins[min(15,int(x/256*16))]+=1
            entropy=0.0
            for c in bins:
                if c:
                    q=c/n; entropy-=q*math.log2(q)

            # Border occupancy: useful for detecting accidental blank/cropped borders.
            band=max(1,int(min(w,h)*.03))
            border=[]; inner=[]
            for y in range(h):
                for x in range(w):
                    v=lum[y*w+x]
                    if x<band or x>=w-band or y<band or y>=h-band: border.append(v)
                    elif band<=x<w-band and band<=y<h-band: inner.append(v)
            border_mean=sum(border)/max(1,len(border)); inner_mean=sum(inner)/max(1,len(inner))
            border_delta=abs(border_mean-inner_mean)

            # Blur proxy: compare image with a tiny Gaussian blur. High residual means
            # more high-frequency detail; unusually low residual can indicate softness.
            gray=im.convert("L")
            blur=gray.filter(ImageFilter.GaussianBlur(radius=1.2))
            g=list(gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.getdata()); b=list(blur.get_flattened_data() if hasattr(blur, "get_flattened_data") else blur.getdata())
            hf=sum(abs(x-y) for x,y in zip(g,b))/max(1,len(g))

            return {"ok":True,"path":str(p),"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),
                    "size":{"width":original_size[0],"height":original_size[1]},
                    "sample":{"width":w,"height":h},
                    "pixels":{"count":n,"mean_luminance":round(mean,3),"contrast_std":round(contrast,3),
                              "gradient_mean":round(grad,3),"edge_density":round(edge_density,5),
                              "entropy":round(entropy,4),"high_frequency_detail":round(hf,3)},
                    "alpha":{"transparent_share":round(transparent,5),"opaque_share":round(opaque,5)},
                    "clipping":{"near_black_share":round(clipped_dark,5),"near_white_share":round(clipped_light,5)},
                    "border":{"band_share":round(band/min(w,h),4),"border_mean":round(border_mean,3),
                               "inner_mean":round(inner_mean,3),"mean_delta":round(border_delta,3)}}
    except Exception as e:
        return {"ok":False,"error":f"{type(e).__name__}: {e}"}


def pixel_defect_report(path: str, sample_side: int = 512) -> dict:
    """Turn measurable pixel signals into conservative, explicitly-labelled findings."""
    r=pixel_inspect(path,sample_side)
    if not r.get("ok"): return r
    p=r["pixels"]; a=r["alpha"]; c=r["clipping"]; b=r["border"]
    findings=[]
    if c["near_white_share"] > .22: findings.append({"severity":"medium","type":"highlight_clipping","evidence":c["near_white_share"],"action":"inspect bright regions for lost detail"})
    if c["near_black_share"] > .22: findings.append({"severity":"medium","type":"shadow_clipping","evidence":c["near_black_share"],"action":"inspect dark regions for lost detail"})
    if p["contrast_std"] < 12: findings.append({"severity":"medium","type":"low_global_contrast","evidence":p["contrast_std"],"action":"inspect hierarchy and foreground/background separation"})
    if p["edge_density"] < .004 and p["entropy"] < 2.0: findings.append({"severity":"low","type":"low_visual_complexity","evidence":{"edge_density":p["edge_density"],"entropy":p["entropy"]},"action":"inspect whether the composition is unintentionally empty"})
    if p["high_frequency_detail"] < 1.1: findings.append({"severity":"low","type":"low_detail_or_softness","evidence":p["high_frequency_detail"],"action":"inspect rendered sharpness at native size"})
    if b["mean_delta"] > 55 and (b["border_mean"] < 12 or b["border_mean"] > 243): findings.append({"severity":"low","type":"strong_border_transition","evidence":b["mean_delta"],"action":"inspect for accidental crop or hard border"})
    if a["transparent_share"] > .35: findings.append({"severity":"info","type":"large_transparent_area","evidence":a["transparent_share"],"action":"confirm transparency is intentional"})
    return {"ok":True,"path":str(path),"findings":findings,"finding_count":len(findings),
            "evidence_scope":"pixel measurements only; findings do not identify semantic objects or intent"}


def pixel_compare(before: str, after: str, sample_side: int = 512) -> dict:
    """Compare two rendered artifacts using deterministic pixel deltas."""
    try:
        from PIL import Image
    except ImportError:
        return {"ok":False,"error":"Pillow not installed"}
    a,b=Path(before).expanduser(),Path(after).expanduser()
    if not a.exists() or not b.exists(): return {"ok":False,"error":"both images must exist"}
    try:
        with Image.open(a) as ia, Image.open(b) as ib:
            if ia.size != ib.size: return {"ok":False,"error":"image dimensions differ","before_size":ia.size,"after_size":ib.size}
            ia=_sample_pixels(ia.convert("RGB"),sample_side); ib=_sample_pixels(ib.convert("RGB"),sample_side)
            pa=list(ia.get_flattened_data() if hasattr(ia, "get_flattened_data") else ia.getdata()); pb=list(ib.get_flattened_data() if hasattr(ib, "get_flattened_data") else ib.getdata()); n=len(pa)
            deltas=[sum(abs(x-y) for x,y in zip(xp,yp))/3 for xp,yp in zip(pa,pb)]
            changed=sum(1 for d in deltas if d>=3)/n
            strong=sum(1 for d in deltas if d>=24)/n
            mae=sum(deltas)/n
            return {"ok":True,"same_size":True,"mean_absolute_pixel_delta":round(mae,4),"changed_share":round(changed,5),"strong_change_share":round(strong,5),"before_sha256":hashlib.sha256(a.read_bytes()).hexdigest(),"after_sha256":hashlib.sha256(b.read_bytes()).hexdigest()}
    except Exception as e: return {"ok":False,"error":f"{type(e).__name__}: {e}"}


def render_pixel_qa(project: str, page: int = 1, label: str = "pixel_qa") -> dict:
    """Render a project checkpoint, then inspect the actual pixels."""
    try:
        from tools.image_studio import image_checkpoint
    except Exception as e: return {"ok":False,"error":str(e)}
    rendered=image_checkpoint(project,label,page)
    if not rendered.get("ok"): return rendered
    report=pixel_defect_report(rendered["path"])
    return {"ok":bool(report.get("ok")),"render":rendered,"pixel_report":report,
            "next_step":"treat findings as measurable signals; confirm semantic/design meaning with project/vision QA before changing content"}


def _schema(name, desc, props, req):
    return {"name":name,"description":desc,"parameters":{"type":"object","properties":props,"required":req}}

TOOLS={
    "pixel_inspect":{"fn":pixel_inspect,"schema":_schema("pixel_inspect","Inspect actual rendered pixels for measurable contrast, clipping, detail, transparency, entropy and edge signals.",{"path":{"type":"string"},"sample_side":{"type":"integer"}},["path"])},
    "pixel_defect_report":{"fn":pixel_defect_report,"schema":_schema("pixel_defect_report","Report conservative pixel-level defects from measurable image evidence.",{"path":{"type":"string"},"sample_side":{"type":"integer"}},["path"])},
    "pixel_compare":{"fn":pixel_compare,"schema":_schema("pixel_compare","Compare two rendered images using deterministic pixel deltas.",{"before":{"type":"string"},"after":{"type":"string"},"sample_side":{"type":"integer"}},["before","after"])},
    "render_pixel_qa":{"fn":render_pixel_qa,"schema":_schema("render_pixel_qa","Render an Image Studio project checkpoint and inspect its actual pixels.",{"project":{"type":"string"},"page":{"type":"integer"},"label":{"type":"string"}},["project"]),},
}
