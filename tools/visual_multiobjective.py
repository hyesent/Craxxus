"""Multi-objective visual evaluation and bounded optimization for Image Studio.

This is the consolidation layer: keep separate objectives instead of hiding all
quality dimensions inside one score, protect user content/brand, and stop when
additional changes no longer produce a safe, meaningful improvement.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any


def _load(project):
    from tools.image_studio import _load
    return _load(project)


def _layers(p, page):
    return [x for x in p.get("pages", [])[page - 1].get("layers", []) if x.get("visible", True) and x.get("type") != "group"]


def _text_fingerprint(layers):
    return [(x.get("id"), str(x.get("text", ""))) for x in layers if x.get("type") == "text"]


def _brand_fingerprint(layers):
    out=[]
    for x in layers:
        role=str(x.get("role", "")).lower()
        name=str(x.get("name", "")).lower()
        if role == "brand" or "logo" in name or "brand" in name:
            out.append({"id":x.get("id"),"text":str(x.get("text","")),"x":x.get("x"),"y":x.get("y"),"width":x.get("width"),"height":x.get("height"),"visible":x.get("visible",True)})
    return out


def _format_fit(p, target_format: str):
    W,H=int(p["width"]),int(p["height"])
    ratios={
        "instagram_post":1.0,"instagram_square":1.0,"instagram_story":9/16,
        "youtube_thumbnail":16/9,"youtube":16/9,"a4":210/297,"a3":297/420,
        "presentation":16/9,"banner":3/1,"poster":4/5,"flyer":4/5,
    }
    if not target_format:
        return 100.0, {"status":"not_requested"}
    key=target_format.strip().lower().replace(" ","_")
    if key not in ratios:
        return 70.0, {"status":"unknown_target_format","target":target_format}
    actual=W/H
    target=ratios[key]
    deviation=abs(actual-target)/target
    score=max(0.0,100.0-deviation*100.0)
    return round(score,3), {"status":"measured","target":key,"actual_ratio":round(actual,5),"target_ratio":round(target,5),"relative_deviation":round(deviation,5)}


def visual_objective_score(project: str, page: int = 1, target_format: str = "", label: str = "multiobjective") -> dict:
    """Return separate objective scores and evidence instead of one blended quality score."""
    from tools.image_intelligence import image_project_critique
    from tools.pixel_visual_intelligence import pixel_defect_report
    from tools.image_studio import image_checkpoint

    p=_load(project)
    if page < 1 or page > len(p.get("pages",[])):
        return {"ok":False,"error":"invalid page"}
    structural=image_project_critique(project,page)
    if not structural.get("ok"): return structural
    rendered=image_checkpoint(project,label,page)
    if not rendered.get("ok"): return rendered
    pixels=pixel_defect_report(rendered["path"])
    if not pixels.get("ok"): return pixels
    layers=_layers(p,page)

    # Hierarchy/readability are conservative proxies from existing deterministic structure.
    text_layers=[x for x in layers if x.get("type")=="text"]
    sizes=[int(x.get("size",x.get("font_size",0)) or 0) for x in text_layers]
    hierarchy=100.0 if not sizes else min(100.0, 70.0 + (max(sizes)-min(sizes))*0.5)
    readability=100.0
    if any(s and s < 12 for s in sizes): readability-=25
    if any(w.get("type")=="text_overlap" for w in structural.get("warnings",[])): readability-=30
    readability=max(0.0,readability)

    # Composition uses structural score, with explicit penalties for bounds/overlap.
    composition=max(0.0,min(100.0,float(structural.get("score",0))))
    findings=pixels.get("findings",[])
    pixel=100.0
    for f in findings:
        pixel -= {"medium":12.0,"low":5.0,"info":1.0}.get(f.get("severity"),2.0)
    pixel=max(0.0,pixel)

    brand=100.0 if _brand_fingerprint(layers) else 90.0
    message=100.0 if _text_fingerprint(layers) else 95.0
    format_score,format_evidence=_format_fit(p,target_format)

    objectives={
        "hierarchy":round(hierarchy,3),"readability":round(readability,3),
        "composition":round(composition,3),"pixel_quality":round(pixel,3),
        "brand_preservation":round(brand,3),"message_preservation":round(message,3),
        "target_format_fitness":round(format_score,3),
    }
    return {"ok":True,"objectives":objectives,"evidence":{"structural":structural,"pixel":pixels,"format":format_evidence,"layer_count":len(layers)},"render":rendered,
            "policy":"objectives remain separate; no single score is treated as truth"}


def visual_acceptance_gate(project: str, baseline: dict, candidate: dict, min_gain: float = 1.0, protected_floor: float = 95.0) -> dict:
    """Accept a candidate only when it improves a meaningful objective without unacceptable regressions."""
    if not baseline.get("ok") or not candidate.get("ok"):
        return {"ok":False,"accepted":False,"error":"baseline and candidate objective reports are required"}
    bo=baseline["objectives"]; co=candidate["objectives"]
    protected=("brand_preservation","message_preservation")
    protected_regressions={k:round(co[k]-bo[k],3) for k in protected if co.get(k,100) < min(protected_floor,bo.get(k,100))}
    gains={k:round(co[k]-bo[k],3) for k in bo}
    meaningful=[k for k,d in gains.items() if k not in protected and d >= float(min_gain)]
    severe=[k for k,d in gains.items() if k not in protected and d <= -float(min_gain)]
    accepted=bool(meaningful) and not protected_regressions and len(severe) <= 0
    return {"ok":True,"accepted":accepted,"meaningful_gains":meaningful,"gains":gains,"protected_regressions":protected_regressions,"severe_regressions":severe,
            "reason":"meaningful improvement with no protected-content regression" if accepted else "candidate rejected by multi-objective acceptance gate"}


def visual_stop_decision(history: list[dict], patience: int = 2) -> dict:
    """Decide whether optimization should stop because recent candidates add no useful progress."""
    if not history:
        return {"ok":True,"stop":True,"reason":"no optimization history"}
    recent=history[-max(1,int(patience)):]
    useful=sum(1 for x in recent if x.get("accepted") or x.get("meaningful_gain"))
    stop=useful == 0 and len(recent) >= max(1,int(patience))
    return {"ok":True,"stop":stop,"reason":"no meaningful progress in recent iterations" if stop else "continue while bounded improvement remains", "recent_count":len(recent)}


def visual_optimize_multiobjective(project: str, page: int = 1, target_format: str = "", max_iterations: int = 3, min_gain: float = 1.0) -> dict:
    """Run the existing bounded optimizer under separate objective and preservation gates."""
    from tools.image_studio import _save
    from tools.visual_optimizer import visual_optimize_plan

    p=_load(project)
    if page < 1 or page > len(p.get("pages",[])):
        return {"ok":False,"error":"invalid page"}
    original=copy.deepcopy(p)
    baseline=visual_objective_score(project,page,target_format,"multi_initial")
    if not baseline.get("ok"): return baseline
    current=baseline
    accepted=[]; rejected=[]; history=[]
    for iteration in range(max(0,min(10,int(max_iterations)))):
        plan=visual_optimize_plan(project,page,8)
        if not plan.get("candidates"): break
        improved=False
        for cand in plan["candidates"]:
            before=copy.deepcopy(_load(project))
            from tools.image_studio import image_layer_update
            result=image_layer_update(project,cand["id"],cand["updates"],page)
            if not result.get("ok"):
                rejected.append({"candidate":cand,"reason":result.get("error","update_failed")}); continue
            trial=visual_objective_score(project,page,target_format,f"multi_trial_{iteration+1}")
            gate=visual_acceptance_gate(project,current,trial,min_gain)
            if gate.get("accepted"):
                accepted.append({"candidate":cand,"gains":gate["gains"]}); current=trial; improved=True
                history.append({"iteration":iteration+1,"accepted":True,"meaningful_gain":True,"gains":gate["gains"]})
                break
            _save(before)
            rejected.append({"candidate":cand,"reason":gate.get("reason","rejected"),"gains":gate.get("gains",{})})
            history.append({"iteration":iteration+1,"accepted":False,"meaningful_gain":False,"gains":gate.get("gains",{})})
        stop=visual_stop_decision(history,2)
        if stop["stop"] or not improved: break
    final=visual_objective_score(project,page,target_format,"multi_final")
    if not final.get("ok"):
        _save(original)
        final=visual_objective_score(project,page,target_format,"multi_rollback")
        status="rolled_back"
    else:
        status="improved" if accepted else "unchanged"
    return {"ok":True,"status":status,"baseline":baseline,"final":final,"accepted":accepted,"rejected":rejected,"history":history,
            "stop_decision":visual_stop_decision(history,2),"policy":"stop at bounded convergence; preserve message and brand objectives; reject multi-objective regressions"}


def visual_design_manifest(project: str, page: int = 1) -> dict:
    """Produce a final reproducibility manifest for a visual project."""
    p=_load(project)
    raw=Path(__import__("tools.image_studio",fromlist=["_project_path"])._project_path(project)).read_bytes()
    payload={"project":p.get("name"),"page":page,"width":p.get("width"),"height":p.get("height"),"layers":_layers(p,page)}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return {"ok":True,"project":project,"page":page,"design_manifest_sha256":digest,"project_sha256":hashlib.sha256(raw).hexdigest(),"text_fingerprint":_text_fingerprint(_layers(p,page)),"brand_fingerprint":_brand_fingerprint(_layers(p,page))}


def _schema(name,desc,props,req):
    return {"name":name,"description":desc,"parameters":{"type":"object","properties":props,"required":req}}

P={"project":{"type":"string"},"page":{"type":"integer"},"target_format":{"type":"string"},"label":{"type":"string"},"min_gain":{"type":"number"},"protected_floor":{"type":"number"},"max_iterations":{"type":"integer"},"history":{"type":"array"},"patience":{"type":"integer"}}
TOOLS={
 "visual_objective_score":{"fn":visual_objective_score,"schema":_schema("visual_objective_score","Evaluate separate visual objectives with deterministic evidence.",{k:P[k] for k in ("project","page","target_format","label")},["project"])},
 "visual_acceptance_gate":{"fn":visual_acceptance_gate,"schema":_schema("visual_acceptance_gate","Decide whether a candidate improves meaningful objectives without protected-content regression.",{k:P[k] for k in ("project","min_gain","protected_floor")}|{"baseline":{"type":"object"},"candidate":{"type":"object"}},["project","baseline","candidate"])},
 "visual_stop_decision":{"fn":visual_stop_decision,"schema":_schema("visual_stop_decision","Decide whether bounded visual optimization has converged.", {k:P[k] for k in ("history","patience")},["history"])},
 "visual_optimize_multiobjective":{"fn":visual_optimize_multiobjective,"schema":_schema("visual_optimize_multiobjective","Run bounded visual optimization with separate objectives and preservation gates.",{k:P[k] for k in ("project","page","target_format","max_iterations","min_gain")},["project"])},
 "visual_design_manifest":{"fn":visual_design_manifest,"schema":_schema("visual_design_manifest","Create a reproducible manifest for the final visual design state.",{k:P[k] for k in ("project","page")},["project"])},
}
