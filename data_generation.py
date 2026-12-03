"""Template-first, bounded data generation for Craxxus Data Generation mode.

The 1.5B model never receives a whole bulk job. A persistent job queue expands
items deterministically, then the model is called for exactly one item at a time.
Every item is structurally validated and audited before it is accepted.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from config import ROOT, MODEL
from llm import chat_once
from data_verification import verify_calculations

DATA_DIR = ROOT / "data_generation"
DATA_DIR.mkdir(parents=True, exist_ok=True)
TEMPLATE_FILE = DATA_DIR / "template.json"
QUEUE_FILE = DATA_DIR / "jobs.json"
RESULTS_DIR = DATA_DIR / "results"
ARTIFACTS_MANIFEST_DIR = DATA_DIR / "artifacts"
ARTIFACTS_MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

HARD_PROMPT = (
    "DATA GENERATION MODE: Always use the active template as the schema. "
    "Generate exactly one item at a time. Never invent fields, counts, formats, "
    "or requirements outside the template. If required information is missing, "
    "return a clarification object instead of guessing."
)

DEFAULT_TEMPLATE = {
    "name": "default",
    "version": 1,
    "description": "Generic structured data item",
    "fields": [
        {"name": "question", "type": "string", "required": True},
        {"name": "answer", "type": "string", "required": True},
        {"name": "topic", "type": "string", "required": True},
    ],
    "rules": ["Return JSON only.", "Do not add fields not listed in the template."],
    "output": {"format": "jsonl"},
}


def _atomic_write(path: Path, data: Any) -> None:
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_template() -> dict:
    if not TEMPLATE_FILE.exists():
        _atomic_write(TEMPLATE_FILE, DEFAULT_TEMPLATE)
        return json.loads(json.dumps(DEFAULT_TEMPLATE))
    try:
        value = json.loads(TEMPLATE_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else json.loads(json.dumps(DEFAULT_TEMPLATE))
    except Exception:
        return json.loads(json.dumps(DEFAULT_TEMPLATE))


def validate_template(template: dict) -> dict:
    errors = []
    if not isinstance(template, dict):
        return {"ok": False, "errors": ["template must be an object"]}
    fields = template.get("fields")
    if not isinstance(fields, list) or not fields:
        errors.append("fields must be a non-empty list")
    else:
        names = []
        for i, field in enumerate(fields):
            if not isinstance(field, dict):
                errors.append(f"field {i} must be an object")
                continue
            name = str(field.get("name", "")).strip()
            typ = str(field.get("type", "")).strip()
            if not name:
                errors.append(f"field {i} missing name")
            if name in names:
                errors.append(f"duplicate field: {name}")
            names.append(name)
            if typ not in {"string", "integer", "number", "boolean", "array", "object"}:
                errors.append(f"unsupported type for {name}: {typ}")
    rules = template.get("rules", [])
    if not isinstance(rules, list):
        errors.append("rules must be a list")
    calculations = template.get("calculations", [])
    if calculations is not None and not isinstance(calculations, list):
        errors.append("calculations must be a list")
    visuals = template.get("visuals", [])
    if visuals is not None and not isinstance(visuals, list):
        errors.append("visuals must be a list")
    field_map = {str(f.get("name")): f for f in fields if isinstance(f, dict)} if isinstance(fields, list) else {}
    if isinstance(visuals, list):
        for i, visual in enumerate(visuals):
            if not isinstance(visual, dict):
                errors.append(f"visual {i} must be an object")
                continue
            if str(visual.get("type", "svg")).lower() != "svg":
                errors.append(f"unsupported visual type: {visual.get('type')}")
                continue
            spec_field = str(visual.get("spec_field", visual.get("field", "visual_spec")))
            if spec_field not in field_map:
                errors.append(f"visual {i} spec_field is not declared: {spec_field}")
            output_field = visual.get("output_field")
            if output_field is not None:
                output_field = str(output_field).strip()
                if not output_field:
                    errors.append(f"visual {i} output_field cannot be empty")
                elif output_field not in field_map:
                    errors.append(f"visual {i} output_field is not declared: {output_field}")
                elif output_field == spec_field:
                    errors.append(f"visual {i} output_field must differ from spec_field")
                elif field_map[output_field].get("type") != "string":
                    errors.append(f"visual {i} output_field must be a string field: {output_field}")
    return {"ok": not errors, "errors": errors, "field_names": [f.get("name") for f in fields if isinstance(f, dict)] if isinstance(fields, list) else []}


def save_template(template: dict) -> dict:
    check = validate_template(template)
    if not check["ok"]:
        return check
    current = load_template()
    template = json.loads(json.dumps(template))
    template["version"] = int(current.get("version", 0)) + 1
    template.setdefault("name", "active")
    _atomic_write(TEMPLATE_FILE, template)
    return {"ok": True, "template": template}


def _extract_json(text: str) -> Any:
    text = (text or "").strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)
    if m:
        try:
            return json.loads(m.group(1).strip())
        except Exception:
            pass
    for start, end in [("{", "}"), ("[", "]")]:
        i, j = text.find(start), text.rfind(end)
        if i >= 0 and j > i:
            try:
                return json.loads(text[i:j + 1])
            except Exception:
                continue
    return None


def _schema_for_model(template: dict) -> str:
    return json.dumps({
        "fields": template.get("fields", []),
        "rules": template.get("rules", []),
        "calculations": template.get("calculations", []),
        "visuals": template.get("visuals", []),
        "output": template.get("output", {}),
    }, ensure_ascii=False)


def audit_item(item: Any, template: dict, topic: str, allow_deferred_visual_outputs: bool = False) -> dict:
    errors = []
    if not isinstance(item, dict):
        return {"ok": False, "errors": ["item must be a JSON object"]}
    fields = template.get("fields", [])
    allowed = {str(f.get("name")) for f in fields if isinstance(f, dict)}
    deferred = set()
    if allow_deferred_visual_outputs:
        for visual in template.get("visuals", []) or []:
            if isinstance(visual, dict) and visual.get("output_field"):
                deferred.add(str(visual["output_field"]))
    extra = sorted(set(item) - allowed)
    if extra:
        errors.append(f"unexpected fields: {extra}")
    for field in fields:
        if not isinstance(field, dict):
            continue
        name = str(field.get("name", ""))
        if field.get("required") and name not in item and name not in deferred:
            errors.append(f"missing required field: {name}")
        if name not in item:
            continue
        typ = field.get("type")
        value = item[name]
        valid = {
            "string": isinstance(value, str),
            "integer": isinstance(value, int) and not isinstance(value, bool),
            "number": isinstance(value, (int, float)) and not isinstance(value, bool),
            "boolean": isinstance(value, bool),
            "array": isinstance(value, list),
            "object": isinstance(value, dict),
        }.get(typ, False)
        if not valid:
            errors.append(f"{name} must be {typ}")
    topic_field = next((f.get("name") for f in fields if isinstance(f, dict) and f.get("name") == "topic"), None)
    if topic_field and item.get(topic_field) != topic:
        errors.append("topic field does not match the requested topic")
    return {"ok": not errors, "errors": errors}


def _generate_one(template: dict, topic: str, subtopic: str, index: int, context: str = "") -> dict:
    schema = _schema_for_model(template)
    messages = [
        {"role": "system", "content": HARD_PROMPT},
        {"role": "system", "content": f"Active template/schema:\n{schema}"},
        {"role": "user", "content": (
            f"Generate exactly ONE item. Topic: {topic}\nSubtopic: {subtopic}\n"
            f"Item number: {index}\nContext allowed by the template: {context[:2500]}\n"
            "Return only one JSON object matching the template."
        )},
    ]
    response = chat_once(messages, model=MODEL)
    return _extract_json(response.get("content", ""))



def _validate_visual_spec(spec: Any, visual: dict) -> dict:
    if not isinstance(spec, dict):
        return {"ok": False, "errors": ["visual spec must be an object"]}
    width, height = spec.get("width", 0), spec.get("height", 0)
    if not isinstance(width, (int, float)) or not isinstance(height, (int, float)) or width <= 0 or height <= 0 or width > 5000 or height > 5000:
        return {"ok": False, "errors": ["visual width/height must be finite positive values <= 5000"]}
    elements = spec.get("elements")
    if not isinstance(elements, list) or len(elements) > 250:
        return {"ok": False, "errors": ["visual elements must be a list of at most 250 elements"]}
    allowed = {"rect", "circle", "ellipse", "line", "polyline", "polygon", "path", "text", "group"}
    labels = []
    for i, element in enumerate(elements):
        if not isinstance(element, dict) or element.get("type") not in allowed:
            return {"ok": False, "errors": [f"visual element {i} has an unsupported type"]}
        if element.get("type") == "text":
            labels.append(str(element.get("text", "")))
    required = visual.get("required_labels", []) or []
    missing = [str(x) for x in required if str(x) not in labels]
    if missing:
        return {"ok": False, "errors": [f"visual is missing required labels: {missing}"]}
    return {"ok": True, "errors": []}


def _set_item_field(item: dict, field: str, value: Any) -> None:
    item[field] = value


def build_visuals(item: dict, template: dict, job_id: str, index: int) -> dict:
    visuals = template.get("visuals", []) or []
    if not visuals:
        return {"ok": True, "artifacts": [], "item": item}
    artifacts = []
    from tools.svg import svg_create
    for i, visual in enumerate(visuals):
        if not isinstance(visual, dict) or str(visual.get("type", "svg")).lower() != "svg":
            continue
        field = str(visual.get("spec_field", visual.get("field", "visual_spec")))
        required = bool(visual.get("required", False))
        spec = item.get(field)
        if spec is None:
            if required:
                return {"ok": False, "errors": [f"required visual field missing: {field}"]}
            continue
        check = _validate_visual_spec(spec, visual)
        if not check["ok"]:
            return {"ok": False, "errors": check["errors"]}
        name = f"data_{job_id}_{index}_{i+1}"
        made = svg_create(spec, name=name)
        if not made.get("ok"):
            return {"ok": False, "errors": [made.get("error", "SVG creation failed")]}
        svg_text = made.get("svg")
        if not isinstance(svg_text, str) or not svg_text.strip():
            return {"ok": False, "errors": ["SVG builder did not return SVG source"]}

        # The SVG is a first-class value in the generated record when the
        # template declares output_field. The same exact source is also kept
        # as a standalone artifact for downstream pipelines/inspection.
        output_field = visual.get("output_field")
        if output_field:
            _set_item_field(item, str(output_field), svg_text)

        artifacts.append({
            "type": "svg",
            "path": made.get("path"),
            "bytes": made.get("bytes"),
            "elements": made.get("elements", 0),
            "field": field,
            "output_field": output_field,
            "sha256": hashlib.sha256(svg_text.encode("utf-8")).hexdigest(),
        })
    return {"ok": True, "artifacts": artifacts, "item": item}

def generate_one(topic: str, subtopic: str = "", index: int = 1, context: str = "", artifact_namespace: str = "preview") -> dict:
    template = load_template()
    check = validate_template(template)
    if not check["ok"]:
        return {"ok": False, "stage": "template", "errors": check["errors"]}
    item = _generate_one(template, topic, subtopic, index, context)
    if item is None:
        return {"ok": False, "stage": "generate", "errors": ["model did not return valid JSON"]}
    audit = audit_item(item, template, topic, allow_deferred_visual_outputs=True)
    calc = verify_calculations(item, template)
    visual_cfg = template.get("visuals", []) or []
    visual_precheck = {"ok": True, "errors": []}
    if visual_cfg:
        for visual in visual_cfg:
            if isinstance(visual, dict) and visual.get("required") and not item.get(str(visual.get("spec_field", visual.get("field", "visual_spec")))):
                visual_precheck = {"ok": False, "errors": [f"required visual field missing: {visual.get('spec_field', visual.get('field', 'visual_spec'))}"]}
                break
    if not audit["ok"] or not calc["ok"] or not visual_precheck["ok"]:
        repair_messages = [
            {"role": "system", "content": HARD_PROMPT},
            {"role": "system", "content": f"Template:\n{_schema_for_model(template)}"},
            {"role": "user", "content": (
                f"Repair this ONE generated JSON object. Topic={topic}; subtopic={subtopic}.\n"
                f"Object:\n{json.dumps(item, ensure_ascii=False)}\n"
                f"Structural audit errors:\n{audit['errors']}\nCalculation verification errors:\n{calc['errors']}\nVisual validation errors:\n{visual_precheck['errors']}\n"
                "Return JSON only, with no extra fields. Any numeric answer must be mathematically correct. "
                "For requested visuals, provide the structured JSON SVG spec in its declared spec_field; "
                "do not generate raw SVG source because Craxxus builds and embeds the verified SVG."
            )},
        ]
        repaired = _extract_json(chat_once(repair_messages, model=MODEL).get("content", ""))
        if repaired is not None:
            item = repaired
            audit = audit_item(item, template, topic, allow_deferred_visual_outputs=True)
            calc = verify_calculations(item, template)
            visual_precheck = {"ok": True, "errors": []}
            for visual in visual_cfg:
                if isinstance(visual, dict) and visual.get("required") and not item.get(str(visual.get("spec_field", visual.get("field", "visual_spec")))):
                    visual_precheck = {"ok": False, "errors": [f"required visual field missing: {visual.get('spec_field', visual.get('field', 'visual_spec'))}"]}
                    break
    if not audit["ok"]:
        return {"ok": False, "stage": "audit", "errors": audit["errors"], "item": item}
    if not calc["ok"]:
        return {"ok": False, "stage": "calculation_verification", "errors": calc["errors"], "checks": calc["checks"], "item": item}
    if not visual_precheck["ok"]:
        return {"ok": False, "stage": "visual_validation", "errors": visual_precheck["errors"], "item": item}
    visuals = build_visuals(item, template, artifact_namespace, index)
    if not visuals["ok"]:
        return {"ok": False, "stage": "visual_build", "errors": visuals["errors"], "item": item}
    item = visuals["item"]

    # Final audit is performed after artifact construction/embedding so the
    # record written to JSONL is exactly the record that was verified.
    final_audit = audit_item(item, template, topic)
    if not final_audit["ok"]:
        return {"ok": False, "stage": "final_audit", "errors": final_audit["errors"], "item": item, "artifacts": visuals["artifacts"]}
    return {"ok": True, "item": item, "audit": final_audit, "calculations": calc, "artifacts": visuals["artifacts"], "template_version": template.get("version", 1)}


def create_job(topic: str, subtopics: list[str], count: int = 1, context: str = "") -> dict:
    topic = topic.strip()
    subtopics = [str(x).strip() for x in subtopics if str(x).strip()]
    if not topic:
        return {"ok": False, "error": "topic required"}
    count = max(1, min(int(count), 10000))
    items = []
    if not subtopics:
        subtopics = [topic]
    for i in range(count):
        items.append({"index": i + 1, "topic": topic, "subtopic": subtopics[i % len(subtopics)]})
    job = {
        "id": uuid.uuid4().hex[:12], "status": "queued", "created_at": time.time(),
        "topic": topic, "subtopics": subtopics, "context": context,
        "total": len(items), "completed": 0, "failed": 0, "cursor": 0, "items": items,
        "interval_seconds": 2, "next_run_at": time.time(),
    }
    jobs = load_jobs(); jobs.append(job); _atomic_write(QUEUE_FILE, jobs)
    return {"ok": True, "job": job}


def load_jobs() -> list[dict]:
    if not QUEUE_FILE.exists():
        return []
    try:
        value = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, list) else []
    except Exception:
        return []


def save_jobs(jobs: list[dict]) -> None:
    _atomic_write(QUEUE_FILE, jobs)


def run_next() -> dict:
    jobs = load_jobs()
    now = time.time()
    job = next((j for j in jobs if j.get("status") == "queued" and j.get("cursor", 0) < j.get("total", 0) and float(j.get("next_run_at", 0)) <= now), None)
    if not job:
        return {"ok": True, "idle": True}
    idx = int(job["cursor"])
    item_spec = job["items"][idx]
    job["status"] = "running"; save_jobs(jobs)
    result = generate_one(item_spec["topic"], item_spec["subtopic"], item_spec["index"], job.get("context", ""), artifact_namespace=job["id"])
    job["cursor"] = idx + 1
    if result.get("ok"):
        job["completed"] = int(job.get("completed", 0)) + 1
        out = RESULTS_DIR / f"{job['id']}.jsonl"
        with out.open("a", encoding="utf-8") as f:
            # The dataset contains the complete schema-defined record, including
            # embedded SVG source when the template declares an output_field.
            f.write(json.dumps(result["item"], ensure_ascii=False) + "\n")
        artifacts = result.get("artifacts") or []
        if artifacts:
            manifest = ARTIFACTS_MANIFEST_DIR / f"{job['id']}.jsonl"
            with manifest.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"item_index": item_spec["index"], "artifacts": artifacts}, ensure_ascii=False) + "\n")
    else:
        job["failed"] = int(job.get("failed", 0)) + 1
    job["status"] = "completed" if job["cursor"] >= job["total"] else "queued"
    job["next_run_at"] = time.time() + max(0, int(job.get("interval_seconds", 2)))
    job["last_result"] = result
    job["updated_at"] = time.time()
    save_jobs(jobs)
    return {"ok": True, "idle": False, "job": job, "result": result}


def status() -> dict:
    jobs = load_jobs()
    return {"ok": True, "template": load_template(), "jobs": [
        {k: j.get(k) for k in ("id", "status", "topic", "total", "completed", "failed", "cursor", "interval_seconds", "next_run_at", "created_at", "updated_at")}
        for j in jobs[-20:]
    ]}


def evaluate_template(request: str) -> dict:
    template = load_template()
    messages = [
        {"role": "system", "content": (
            "You are evaluating a data-generation template. Assess clarity, schema completeness, "
            "ambiguity, type consistency, and hallucination resistance. Do not silently rewrite it. "
            "Return JSON with keys: verdict, issues, suggestions, revised_template."
        )},
        {"role": "user", "content": f"Active template:\n{json.dumps(template, ensure_ascii=False)}\n\nRequest:\n{request}"},
    ]
    data = _extract_json(chat_once(messages, model=MODEL).get("content", ""))
    if not isinstance(data, dict):
        return {"ok": False, "error": "template evaluation did not return valid JSON"}
    revised = data.get("revised_template")
    if isinstance(revised, dict):
        check = validate_template(revised)
        data["revised_template_valid"] = check["ok"]
        data["revised_template_errors"] = check["errors"]
    return {"ok": True, "evaluation": data}


def update_template_from_chat(request: str) -> dict:
    messages = [
        {"role": "system", "content": (
            "You are a strict template editor. Return JSON only containing a complete revised template "
            "with name, description, fields, rules, and output. Preserve useful existing constraints; "
            "never remove required fields unless the user explicitly requests it."
        )},
        {"role": "user", "content": f"Current template:\n{json.dumps(load_template(), ensure_ascii=False)}\n\nChange request:\n{request}"},
    ]
    revised = _extract_json(chat_once(messages, model=MODEL).get("content", ""))
    if not isinstance(revised, dict):
        return {"ok": False, "error": "could not produce a valid revised template"}
    return save_template(revised)


def _parse_generation_request(message: str) -> dict | None:
    low = message.lower().strip()
    m = re.search(r"\b(?:generate|make|create)\s+(\d{1,5})\s+(?:items?|records?|examples?|questions?|rows?)\b(?:\s+(?:for|on|about)\s+)?(.+)$", message, re.I)
    if m:
        count = max(1, min(int(m.group(1)), 10000))
        rest = m.group(2).strip()
        subtopics = []
        topic = rest
        sm = re.search(r"(?:subtopics?|subtopics? are|covering)\s*[:=]\s*(.+)$", rest, re.I)
        if sm:
            topic = rest[:sm.start()].strip(" ,;:") or rest
            subtopics = [x.strip() for x in re.split(r"[,;|]", sm.group(1)) if x.strip()]
        return {"topic": topic, "subtopics": subtopics, "count": count}
    if low.startswith("topic:") or "count:" in low:
        topic_m = re.search(r"topic\s*:\s*([^\n]+)", message, re.I)
        count_m = re.search(r"count\s*:\s*(\d+)", message, re.I)
        subs_m = re.search(r"subtopics?\s*:\s*([^\n]+)", message, re.I)
        if topic_m:
            return {
                "topic": topic_m.group(1).strip(),
                "subtopics": [x.strip() for x in re.split(r"[,;|]", subs_m.group(1)) if x.strip()] if subs_m else [],
                "count": max(1, min(int(count_m.group(1)), 10000)) if count_m else 1,
            }
    return None


def process_chat(message: str) -> dict | None:
    """Handle Data Generation mode without allowing free-form dataset generation."""
    low = message.lower().strip()
    if low in {"template", "show template", "show active template", "what is the template"}:
        return {"ok": True, "kind": "template", "template": load_template()}
    if low in {"status", "generation status", "queue status", "show jobs"}:
        return {"ok": True, "kind": "status", **status()}
    if any(x in low for x in ("evaluate template", "review template", "is this template good", "improve template", "what do you think about the template", "what do you think of this template")):
        return {"ok": True, "kind": "evaluation", **evaluate_template(message)}
    if any(x in low for x in ("use this template", "set this template", "save this template")):
        candidate = _extract_json(message)
        if isinstance(candidate, dict):
            return {"kind": "template_update", **save_template(candidate)}
    if any(x in low for x in ("update template", "change template", "rewrite template", "restructure template")):
        return {"ok": True, "kind": "template_update", **update_template_from_chat(message)}
    req = _parse_generation_request(message)
    if req:
        return {"kind": "job_created", **create_job(req["topic"], req["subtopics"], req["count"])}
    if low.startswith("generate one "):
        topic = message[12:].strip()
        return {"kind": "generate", **generate_one(topic, topic, 1)}
    return {"ok": True, "kind": "needs_input", "message": (
        "Data Generation mode is template-first. Give me the template and the topic. "
        "For bulk work, specify the count and optional subtopics; I will queue the job "
        "and generate one item at a time, auditing each item before accepting it."
    )}
