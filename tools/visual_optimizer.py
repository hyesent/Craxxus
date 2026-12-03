"""Closed-loop visual optimization for Image Studio.

The optimizer is deliberately conservative: it only mutates existing unlocked
layers with deterministic, bounded geometry/typography fixes. Every candidate is
rendered and re-measured. Regressions are rolled back automatically.
"""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path
from typing import Any


def _load(project):
    from tools.image_studio import _load as load
    return load(project)


def _save(project_data):
    from tools.image_studio import _save as save
    return save(project_data)


def _snapshot(p):
    return copy.deepcopy(p)


def _restore(snapshot):
    return _save(copy.deepcopy(snapshot))


def _bounds_score(p):
    W, H = int(p["width"]), int(p["height"])
    layers = [x for x in p["pages"][0].get("layers", []) if x.get("visible", True) and x.get("type") != "group"]
    penalty = 0
    for l in layers:
        x, y = int(l.get("x", 0)), int(l.get("y", 0))
        w, h = int(l.get("width", 0)), int(l.get("height", 0))
        if x < 0 or y < 0 or x + w > W or y + h > H:
            penalty += 18
    return penalty


def visual_quality_score(project: str, page: int = 1, label: str = "optimizer_score") -> dict:
    """Render and calculate a conservative combined structural/pixel quality score."""
    from tools.image_intelligence import image_project_critique
    from tools.pixel_visual_intelligence import pixel_defect_report
    from tools.image_studio import image_checkpoint

    structural = image_project_critique(project, page)
    if not structural.get("ok"):
        return structural
    rendered = image_checkpoint(project, label, page)
    if not rendered.get("ok"):
        return rendered
    pixels = pixel_defect_report(rendered["path"])
    if not pixels.get("ok"):
        return pixels

    score = float(structural.get("score", 0))
    penalties = {"medium": 8.0, "low": 3.0, "info": 0.0}
    pixel_penalty = sum(penalties.get(x.get("severity"), 2.0) for x in pixels.get("findings", []))
    score = max(0.0, min(100.0, score - pixel_penalty))
    return {
        "ok": True,
        "score": round(score, 3),
        "structural_score": structural.get("score", 0),
        "pixel_penalty": round(pixel_penalty, 3),
        "structural": structural,
        "pixel_report": pixels,
        "render": rendered,
    }


def visual_optimize_plan(project: str, page: int = 1, max_candidates: int = 6) -> dict:
    """Generate safe candidate mutations without changing the project."""
    p = _load(project)
    if page < 1 or page > len(p.get("pages", [])):
        return {"ok": False, "error": "invalid page"}
    W, H = int(p["width"]), int(p["height"])
    layers = p["pages"][page - 1].get("layers", [])
    candidates = []
    for l in layers:
        if l.get("locked") or not l.get("visible", True) or l.get("type") == "group":
            continue
        lid = l.get("id")
        x, y = int(l.get("x", 0)), int(l.get("y", 0))
        w, h = int(l.get("width", 0)), int(l.get("height", 0))
        if x < 0 or x + w > W:
            nx = max(0, min(x, max(0, W - w)))
            candidates.append({"id": lid, "name": l.get("name"), "reason": "bring layer inside horizontal canvas bounds", "updates": {"x": nx}, "risk": "low"})
        if y < 0 or y + h > H:
            ny = max(0, min(y, max(0, H - h)))
            candidates.append({"id": lid, "name": l.get("name"), "reason": "bring layer inside vertical canvas bounds", "updates": {"y": ny}, "risk": "low"})
        if l.get("type") == "text":
            size = int(l.get("size", l.get("font_size", 0)) or 0)
            if 0 < size < 12:
                candidates.append({"id": lid, "name": l.get("name"), "reason": "raise unreadably small text to minimum size", "updates": {"size": 12}, "risk": "low"})
    # Do not invent missing content, change colors, or move semantic elements based only on pixels.
    return {"ok": True, "project": project, "page": page, "candidate_count": min(len(candidates), max(0, int(max_candidates))),
            "candidates": candidates[:max(0, int(max_candidates))],
            "policy": "only bounded geometry/typography fixes are auto-candidate; semantic content and color meaning require agent/vision review"}


def visual_optimize(project: str, page: int = 1, max_iterations: int = 2, min_improvement: float = 0.5,
                    label: str = "closed_loop") -> dict:
    """Run render→measure→candidate→render→compare, accepting only improvements."""
    p = _load(project)
    if page < 1 or page > len(p.get("pages", [])):
        return {"ok": False, "error": "invalid page"}
    original = _snapshot(p)
    initial = visual_quality_score(project, page, f"{label}_initial")
    if not initial.get("ok"):
        return initial
    current_score = float(initial["score"])
    history = [{"stage": "initial", "score": current_score, "render": initial.get("render", {}).get("path")}]
    accepted = []
    rejected = []
    iterations = max(0, min(10, int(max_iterations)))

    for i in range(iterations):
        plan = visual_optimize_plan(project, page, max_candidates=8)
        if not plan.get("candidates"):
            break
        improved = False
        for candidate in plan["candidates"]:
            before = _snapshot(_load(project))
            from tools.image_studio import image_layer_update
            result = image_layer_update(project, candidate["id"], candidate["updates"], page)
            if not result.get("ok"):
                rejected.append({"candidate": candidate, "reason": result.get("error", "update_failed")})
                continue
            trial = visual_quality_score(project, page, f"{label}_trial_{i+1}")
            if not trial.get("ok"):
                _restore(before)
                rejected.append({"candidate": candidate, "reason": "trial_qa_failed"})
                continue
            delta = float(trial["score"]) - current_score
            if delta >= float(min_improvement):
                accepted.append({"candidate": candidate, "delta": round(delta, 3), "score": trial["score"]})
                current_score = float(trial["score"])
                history.append({"stage": f"accepted_{i+1}", "score": current_score, "render": trial.get("render", {}).get("path")})
                improved = True
                break
            _restore(before)
            rejected.append({"candidate": candidate, "reason": "no_improvement", "delta": round(delta, 3)})
        if not improved:
            break

    final = visual_quality_score(project, page, f"{label}_final")
    if not final.get("ok") or float(final.get("score", 0)) + 1e-9 < float(initial.get("score", 0)):
        _restore(original)
        final = visual_quality_score(project, page, f"{label}_rollback")
        status = "rolled_back"
    else:
        status = "improved" if accepted else "unchanged"

    return {"ok": True, "status": status, "initial_score": initial.get("score"), "final_score": final.get("score"),
            "accepted": accepted, "rejected": rejected, "history": history,
            "final": final,
            "policy": "candidate changes are accepted only after deterministic re-rendered QA improves the measured score; regressions are restored"}


def optimizer_manifest(project: str, page: int = 1) -> dict:
    """Return a compact integrity manifest for the current project and latest render."""
    p = _load(project)
    raw = Path(__import__("tools.image_studio", fromlist=["_project_path"])._project_path(project)).read_bytes()
    return {"ok": True, "project": project, "page": page, "project_sha256": hashlib.sha256(raw).hexdigest(),
            "layer_count": len(p["pages"][page - 1].get("layers", []))}


def _schema(name, desc, props, req):
    return {"name": name, "description": desc, "parameters": {"type": "object", "properties": props, "required": req}}

P = {
    "project": {"type": "string"}, "page": {"type": "integer"}, "max_candidates": {"type": "integer"},
    "max_iterations": {"type": "integer"}, "min_improvement": {"type": "number"}, "label": {"type": "string"}
}
TOOLS = {
    "visual_quality_score": {"fn": visual_quality_score, "schema": _schema("visual_quality_score", "Render an Image Studio project and calculate a conservative combined structural/pixel quality score.", {k:P[k] for k in ("project","page","label")}, ["project"])},
    "visual_optimize_plan": {"fn": visual_optimize_plan, "schema": _schema("visual_optimize_plan", "Generate bounded visual optimization candidates without mutating the project.", {k:P[k] for k in ("project","page","max_candidates")}, ["project"])},
    "visual_optimize": {"fn": visual_optimize, "schema": _schema("visual_optimize", "Run a closed-loop render, measure, candidate-fix, rerender cycle and accept only measurable improvements.", {k:P[k] for k in ("project","page","max_iterations","min_improvement","label")}, ["project"])},
    "optimizer_manifest": {"fn": optimizer_manifest, "schema": _schema("optimizer_manifest", "Create an integrity manifest for an Image Studio project state.", {k:P[k] for k in ("project","page")}, ["project"])},
}
