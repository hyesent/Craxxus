"""Structured image-studio workspace: projects, layers, layout, typography, effects and export."""
from __future__ import annotations
import json, time, copy, math
from pathlib import Path
from typing import Any
from config import FILES_DIR

ROOT = FILES_DIR / "image_projects"
ROOT.mkdir(parents=True, exist_ok=True)

def _safe_name(s: str) -> str:
    return Path(str(s or "project")).name.replace(" ", "_")

def _project_path(project: str) -> Path:
    return ROOT / f"{_safe_name(project)}.json"

def _save(p: dict) -> dict:
    path = _project_path(p["name"])
    path.write_text(json.dumps(p, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"ok": True, "project": p["name"], "path": str(path), "updated_at": p["updated_at"]}

def _load(project: str) -> dict:
    path = _project_path(project)
    if not path.exists(): raise FileNotFoundError(f"project not found: {project}")
    return json.loads(path.read_text(encoding="utf-8"))

def _now(): return time.time()

def _layer_id(layers): return f"layer_{max([int(str(x.get('id','layer_0')).split('_')[-1]) for x in layers if str(x.get('id','')).split('_')[-1].isdigit()] + [0]) + 1}"

def image_project_create(name: str, width: int, height: int, background: str = "#00000000", pages: int = 1) -> dict:
    """Create a persistent multi-page image project."""
    if width < 1 or height < 1 or width > 12000 or height > 12000: return {"ok":False,"error":"invalid dimensions"}
    if pages < 1 or pages > 100: return {"ok":False,"error":"pages must be 1..100"}
    p={"version":1,"name":_safe_name(name),"width":int(width),"height":int(height),"background":background,"created_at":_now(),"updated_at":_now(),"pages":[{"id":f"page_{i+1}","name":f"Page {i+1}","layers":[]} for i in range(pages)]}
    if _project_path(p["name"]).exists(): return {"ok":False,"error":"project already exists"}
    return _save(p)

def image_project_open(name: str) -> dict:
    """Open a project and return its structured document."""
    try: return {"ok":True,"project_data":_load(name)}
    except Exception as e: return {"ok":False,"error":str(e)}

def image_project_list() -> dict:
    """List saved image projects."""
    items=[]
    for p in sorted(ROOT.glob("*.json")):
        try:
            d=json.loads(p.read_text(encoding="utf-8")); items.append({"name":d.get("name",p.stem),"width":d.get("width"),"height":d.get("height"),"pages":len(d.get("pages",[])),"updated_at":d.get("updated_at")})
        except Exception: continue
    return {"ok":True,"projects":items,"count":len(items)}

def image_layer_add(project: str, layer_type: str, props: dict | None = None, page: int = 1) -> dict:
    """Add a named layer to a project page."""
    try: p=_load(project)
    except Exception as e: return {"ok":False,"error":str(e)}
    if page < 1 or page > len(p["pages"]): return {"ok":False,"error":"invalid page"}
    props=copy.deepcopy(props or {}); lid=_layer_id(p["pages"][page-1]["layers"])
    layer={"id":lid,"type":str(layer_type),"name":props.pop("name",lid),"visible":bool(props.pop("visible",True)),"locked":bool(props.pop("locked",False)),"opacity":max(0,min(100,int(props.pop("opacity",100)))),**props}
    p["pages"][page-1]["layers"].append(layer); p["updated_at"]=_now(); r=_save(p); r["layer"]=layer; return r

def image_layer_update(project: str, layer_id: str, updates: dict, page: int = 1) -> dict:
    """Update properties of an existing layer, respecting its lock state."""
    try: p=_load(project); layer=next(x for x in p["pages"][page-1]["layers"] if x["id"]==layer_id)
    except Exception as e: return {"ok":False,"error":str(e)}
    if layer.get("locked") and any(k not in ("locked","visible") for k in updates): return {"ok":False,"error":"layer is locked"}
    layer.update(copy.deepcopy(updates)); p["updated_at"]=_now(); r=_save(p); r["layer"]=layer; return r

def image_layer_delete(project: str, layer_id: str, page: int = 1) -> dict:
    """Delete a layer unless it is locked."""
    try: p=_load(project); layers=p["pages"][page-1]["layers"]; idx=next(i for i,x in enumerate(layers) if x["id"]==layer_id)
    except Exception as e: return {"ok":False,"error":str(e)}
    if layers[idx].get("locked"): return {"ok":False,"error":"layer is locked"}
    removed=layers.pop(idx); p["updated_at"]=_now(); r=_save(p); r["removed"]=removed; return r

def image_layer_reorder(project: str, layer_id: str, to_index: int, page: int = 1) -> dict:
    """Move a layer to a new z-order index."""
    try: p=_load(project); layers=p["pages"][page-1]["layers"]; idx=next(i for i,x in enumerate(layers) if x["id"]==layer_id)
    except Exception as e: return {"ok":False,"error":str(e)}
    item=layers.pop(idx); to_index=max(0,min(len(layers),int(to_index))); layers.insert(to_index,item); p["updated_at"]=_now(); return _save(p)

def image_layer_duplicate(project: str, layer_id: str, page: int = 1) -> dict:
    """Duplicate a layer and place it directly above the original."""
    try: p=_load(project); layers=p["pages"][page-1]["layers"]; idx=next(i for i,x in enumerate(layers) if x["id"]==layer_id)
    except Exception as e: return {"ok":False,"error":str(e)}
    dup=copy.deepcopy(layers[idx]); dup["id"]=_layer_id(layers); dup["name"]=f"{dup.get('name',dup['id'])} Copy"; layers.insert(idx+1,dup); p["updated_at"]=_now(); r=_save(p); r["layer"]=dup; return r

def image_layer_group(project: str, layer_ids: list[str], name: str = "Group", page: int = 1) -> dict:
    """Group layers into a non-rendering organizational layer."""
    try: p=_load(project); layers=p["pages"][page-1]["layers"]
    except Exception as e: return {"ok":False,"error":str(e)}
    chosen=[x for x in layers if x["id"] in set(layer_ids)]
    if not chosen: return {"ok":False,"error":"no matching layers"}
    gid=_layer_id(layers); group={"id":gid,"type":"group","name":name,"children":[x["id"] for x in chosen],"visible":True,"locked":False,"opacity":100}
    layers.append(group); p["updated_at"]=_now(); r=_save(p); r["group"]=group; return r

def image_layout_arrange(project: str, layer_ids: list[str], mode: str, page: int = 1, gap: int = 0) -> dict:
    """Arrange layers by align/distribute modes: left, center, right, top, middle, bottom, horizontal, vertical."""
    try: p=_load(project); layers=p["pages"][page-1]["layers"]; selected=[x for x in layers if x["id"] in set(layer_ids) and not x.get("locked")]
    except Exception as e: return {"ok":False,"error":str(e)}
    if not selected: return {"ok":False,"error":"no unlocked layers selected"}
    mode=mode.lower(); W,H=p["width"],p["height"]
    boxes=[]
    for l in selected:
        w=int(l.get("width",l.get("w",0))); h=int(l.get("height",l.get("h",0))); boxes.append((l,int(l.get("x",0)),int(l.get("y",0)),w,h))
    if mode=="left":
        x=min(b[1] for b in boxes); [l.update(x=x) for l,_,_,_,_ in boxes]
    elif mode=="right":
        r=max(b[1]+b[3] for b in boxes); [l.update(x=r-b[3]) for l,_,_,_,b in boxes]
    elif mode in ("center","middle"): 
        axis="x" if mode=="center" else "y"; target=(W if axis=="x" else H)/2
        for l,x,y,w,h in boxes: l["x" if axis=="x" else "y"]=round(target-(w if axis=="x" else h)/2)
    elif mode=="top":
        y=min(b[2] for b in boxes); [l.update(y=y) for l,_,_,_,_ in boxes]
    elif mode=="bottom":
        btm=max(b[2]+b[4] for b in boxes); [l.update(y=btm-b[4]) for l,_,_,_,b in boxes]
    elif mode in ("horizontal","vertical"):
        axis=0 if mode=="horizontal" else 1; ordered=sorted(boxes,key=lambda b:b[1+axis]); total=sum(b[3+axis] for b in ordered)+gap*max(0,len(ordered)-1); start=(W if axis==0 else H-total)/2
        cur=start
        for l,x,y,w,h in ordered: l["x" if axis==0 else "y"]=round(cur); cur += (w if axis==0 else h)+gap
    else: return {"ok":False,"error":"unsupported mode"}
    p["updated_at"]=_now(); return _save(p)

def image_text_style(project: str, layer_id: str, font: str = "", size: int = 48, weight: str = "normal", align: str = "left", line_spacing: float = 1.0, letter_spacing: float = 0.0, wrap_width: int = 0, page: int = 1) -> dict:
    """Apply typography settings to a text layer."""
    return image_layer_update(project,layer_id,{"font":font,"size":max(1,int(size)),"weight":weight,"align":align,"line_spacing":float(line_spacing),"letter_spacing":float(letter_spacing),"wrap_width":max(0,int(wrap_width))},page)

def image_effect_apply(project: str, layer_id: str, effect: str, settings: dict | None = None, page: int = 1) -> dict:
    """Attach a renderable effect definition to a layer: shadow, blur, glow, gradient, border or rounded corners."""
    settings=copy.deepcopy(settings or {}); allowed={"shadow","blur","glow","gradient","border","rounded_corners","opacity","blend_mode"}
    if effect not in allowed: return {"ok":False,"error":f"unsupported effect; use {sorted(allowed)}"}
    try: p=_load(project); layer=next(x for x in p["pages"][page-1]["layers"] if x["id"]==layer_id)
    except Exception as e: return {"ok":False,"error":str(e)}
    effects=layer.setdefault("effects",[]); effects.append({"type":effect,"settings":settings}); p["updated_at"]=_now(); return _save(p)

def image_template_create(project: str, template: str, title: str = "", subtitle: str = "", page: int = 1) -> dict:
    """Populate a page with deterministic starter layouts for poster, flyer, social_post, thumbnail, certificate or invitation."""
    templates={"poster":(1080,1350),"flyer":(1080,1350),"social_post":(1080,1080),"thumbnail":(1280,720),"certificate":(1600,1200),"invitation":(1080,1350),"wallpaper":(1920,1080)}
    if template not in templates: return {"ok":False,"error":f"unsupported template; use {sorted(templates)}"}
    try: p=_load(project)
    except Exception as e: return {"ok":False,"error":str(e)}
    page_obj=p["pages"][page-1]; page_obj["layers"]=[]; W,H=p["width"],p["height"]; tw,th=templates[template]; sx,sy=W/tw,H/th
    title=title or template.replace("_"," ").title(); subtitle=subtitle or ""
    page_obj["layers"]=[{"id":"layer_1","type":"rectangle","name":"Background","x":0,"y":0,"width":W,"height":H,"fill":"#111827","visible":True,"locked":False,"opacity":100},{"id":"layer_2","type":"text","name":"Title","text":title,"x":round(W*.08),"y":round(H*.32),"width":round(W*.84),"size":round(84*min(sx,sy)),"fill":"#FFFFFF","align":"center","visible":True,"locked":False,"opacity":100}]
    if subtitle: page_obj["layers"].append({"id":"layer_3","type":"text","name":"Subtitle","text":subtitle,"x":round(W*.1),"y":round(H*.46),"width":round(W*.8),"size":round(34*min(sx,sy)),"fill":"#D1D5DB","align":"center","visible":True,"locked":False,"opacity":100})
    p["template"]=template; p["updated_at"]=_now(); return _save(p)

def image_checkpoint(project: str, label: str = "checkpoint", page: int = 1) -> dict:
    """Render a lightweight project checkpoint PNG for visual inspection."""
    try: p=_load(project); from PIL import Image,ImageDraw,ImageFont
    except Exception as e: return {"ok":False,"error":str(e)}
    img=Image.new("RGBA",(p["width"],p["height"]),p.get("background","#00000000")); draw=ImageDraw.Draw(img)
    for l in p["pages"][page-1]["layers"]:
        if not l.get("visible",True) or l.get("type")=="group": continue
        try:
            x,y=int(l.get("x",0)),int(l.get("y",0)); w,h=int(l.get("width",0)),int(l.get("height",0)); typ=l.get("type")
            if typ in ("rectangle","shape"): draw.rounded_rectangle((x,y,x+w,y+h),radius=int(l.get("radius",0)),fill=l.get("fill","#222222"))
            elif typ=="text": draw.text((x,y),str(l.get("text","")),fill=l.get("fill","#ffffff"))
        except Exception: pass
    out=FILES_DIR/"images"/f"{_safe_name(project)}_{_safe_name(label)}_{int(_now())}.png"; out.parent.mkdir(parents=True,exist_ok=True); img.thumbnail((1600,1600)); img.save(out,"PNG")
    return {"ok":True,"path":str(out),"project":project,"page":page,"label":label,"width":img.width,"height":img.height}

def image_export_project(project: str, page: int = 1, format: str = "PNG", out: str = "") -> dict:
    """Render a project page and export it as PNG, JPEG or WEBP."""
    try: p=_load(project); from PIL import Image,ImageDraw,ImageFont
    except Exception as e: return {"ok":False,"error":str(e)}
    fmt=str(format).upper().replace("JPG","JPEG");
    if fmt not in {"PNG","JPEG","WEBP"}: return {"ok":False,"error":"format must be PNG, JPEG or WEBP"}
    img=Image.new("RGBA",(p["width"],p["height"]),p.get("background","#00000000")); draw=ImageDraw.Draw(img)
    for l in p["pages"][page-1]["layers"]:
        if not l.get("visible",True) or l.get("type")=="group": continue
        typ=l.get("type"); x,y=int(l.get("x",0)),int(l.get("y",0)); w,h=int(l.get("width",0)),int(l.get("height",0))
        try:
            if typ in ("rectangle","shape"): draw.rounded_rectangle((x,y,x+w,y+h),radius=int(l.get("radius",0)),fill=l.get("fill","#222"))
            elif typ=="ellipse": draw.ellipse((x,y,x+w,y+h),fill=l.get("fill","#222"))
            elif typ=="line": draw.line(l.get("points",[]),fill=l.get("fill","#fff"),width=max(1,int(l.get("line_width",2))))
            elif typ=="polygon": draw.polygon(l.get("points",[]),fill=l.get("fill","#fff"))
            elif typ=="text":
                font=None
                try:
                    if l.get("font"): font=ImageFont.truetype(l["font"],max(1,int(l.get("size",48))))
                except Exception: pass
                draw.text((x,y),str(l.get("text","")),font=font,fill=l.get("fill","#fff"),anchor=l.get("anchor"))
            elif typ=="image" and l.get("path"):
                with Image.open(Path(l["path"])) as src: src=src.convert("RGBA"); src.thumbnail((w or src.width,h or src.height)); img.alpha_composite(src,(x,y))
        except Exception: continue
    if fmt=="JPEG":
        bg=Image.new("RGB",img.size,"white"); bg.paste(img,mask=img.getchannel("A")); img=bg
    dst=Path(out).expanduser() if out else FILES_DIR/"images"/f"{_safe_name(project)}_page{page}.{fmt.lower()}"; dst=dst if dst.is_absolute() else FILES_DIR/dst; dst.parent.mkdir(parents=True,exist_ok=True); img.save(dst,fmt)
    return {"ok":True,"path":str(dst),"format":fmt,"width":img.width,"height":img.height,"size_bytes":dst.stat().st_size}

def _schema(name, desc, props, req): return {"name":name,"description":desc,"parameters":{"type":"object","properties":props,"required":req}}

P={"project":{"type":"string"},"name":{"type":"string"},"width":{"type":"integer"},"height":{"type":"integer"},"background":{"type":"string"},"pages":{"type":"integer"},"page":{"type":"integer"},"layer_id":{"type":"string"},"layer_type":{"type":"string"},"props":{"type":"object"},"updates":{"type":"object"},"to_index":{"type":"integer"},"layer_ids":{"type":"array"},"mode":{"type":"string"},"gap":{"type":"integer"},"font":{"type":"string"},"size":{"type":"integer"},"weight":{"type":"string"},"align":{"type":"string"},"line_spacing":{"type":"number"},"letter_spacing":{"type":"number"},"wrap_width":{"type":"integer"},"effect":{"type":"string"},"settings":{"type":"object"},"template":{"type":"string"},"title":{"type":"string"},"name":{"type":"string"},"subtitle":{"type":"string"},"label":{"type":"string"},"format":{"type":"string"},"out":{"type":"string"}}
TOOLS={
"image_project_create":{"fn":image_project_create,"schema":_schema("image_project_create","Create a persistent multi-page image project.", {k:P[k] for k in ("name","width","height","background","pages")},["name","width","height"])},
"image_project_open":{"fn":image_project_open,"schema":_schema("image_project_open","Open a saved image project.",{"name":P["name"]},["name"])},
"image_project_list":{"fn":image_project_list,"schema":_schema("image_project_list","List image projects.",{},[])},
"image_layer_add":{"fn":image_layer_add,"schema":_schema("image_layer_add","Add a layer to an image project.",{k:P[k] for k in ("project","layer_type","props","page")},["project","layer_type"])},
"image_layer_update":{"fn":image_layer_update,"schema":_schema("image_layer_update","Update a layer.",{k:P[k] for k in ("project","layer_id","updates","page")},["project","layer_id","updates"])},
"image_layer_delete":{"fn":image_layer_delete,"schema":_schema("image_layer_delete","Delete a layer.",{k:P[k] for k in ("project","layer_id","page")},["project","layer_id"])},
"image_layer_reorder":{"fn":image_layer_reorder,"schema":_schema("image_layer_reorder","Reorder a layer.",{k:P[k] for k in ("project","layer_id","to_index","page")},["project","layer_id","to_index"])},
"image_layer_duplicate":{"fn":image_layer_duplicate,"schema":_schema("image_layer_duplicate","Duplicate a layer.",{k:P[k] for k in ("project","layer_id","page")},["project","layer_id"])},
"image_layer_group":{"fn":image_layer_group,"schema":_schema("image_layer_group","Group layers.",{k:P[k] for k in ("project","layer_ids","name","page")},["project","layer_ids"])},
"image_layout_arrange":{"fn":image_layout_arrange,"schema":_schema("image_layout_arrange","Align or distribute layers.",{k:P[k] for k in ("project","layer_ids","mode","page","gap")},["project","layer_ids","mode"])},
"image_text_style":{"fn":image_text_style,"schema":_schema("image_text_style","Apply typography settings.",{k:P[k] for k in ("project","layer_id","font","size","weight","align","line_spacing","letter_spacing","wrap_width","page")},["project","layer_id"])},
"image_effect_apply":{"fn":image_effect_apply,"schema":_schema("image_effect_apply","Apply a visual effect definition.",{k:P[k] for k in ("project","layer_id","effect","settings","page")},["project","layer_id","effect"])},
"image_template_create":{"fn":image_template_create,"schema":_schema("image_template_create","Populate a page with a starter design template.",{k:P[k] for k in ("project","template","title","subtitle","page")},["project","template"])},
"image_checkpoint":{"fn":image_checkpoint,"schema":_schema("image_checkpoint","Render a visual checkpoint for inspection.",{k:P[k] for k in ("project","label","page")},["project"])},
"image_export_project":{"fn":image_export_project,"schema":_schema("image_export_project","Render and export an image project page.",{k:P[k] for k in ("project","page","format","out")},["project"])},
}
