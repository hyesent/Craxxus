import json
import tempfile
from pathlib import Path


def _module(tmp_path, monkeypatch):
    import data_generation as dg
    monkeypatch.setattr(dg, "DATA_DIR", tmp_path)
    monkeypatch.setattr(dg, "TEMPLATE_FILE", tmp_path / "template.json")
    monkeypatch.setattr(dg, "QUEUE_FILE", tmp_path / "jobs.json")
    monkeypatch.setattr(dg, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(dg, "ARTIFACTS_MANIFEST_DIR", tmp_path / "artifacts")
    dg.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    dg.ARTIFACTS_MANIFEST_DIR.mkdir(parents=True, exist_ok=True)
    return dg


def test_template_validation_and_save(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    result = dg.save_template({
        "name": "qa", "description": "test", "fields": [
            {"name": "question", "type": "string", "required": True},
            {"name": "answer", "type": "string", "required": True},
            {"name": "topic", "type": "string", "required": True},
        ], "rules": [], "output": {"format": "jsonl"}
    })
    assert result["ok"]
    assert dg.load_template()["version"] == 2


def test_bulk_request_only_queues(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    job = dg.create_job("Biology", ["Cells", "Genetics"], 5)
    assert job["ok"]
    assert job["job"]["total"] == 5
    assert job["job"]["cursor"] == 0
    assert len(dg.load_jobs()) == 1


def test_worker_processes_exactly_one_item(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    dg.save_template({
        "name": "qa", "fields": [
            {"name": "question", "type": "string", "required": True},
            {"name": "answer", "type": "string", "required": True},
            {"name": "topic", "type": "string", "required": True},
        ], "rules": [], "output": {"format": "jsonl"}
    })
    dg.create_job("Biology", ["Cells", "Genetics"], 3)
    calls = []
    monkeypatch.setattr(dg, "_generate_one", lambda template, topic, subtopic, index, context="": calls.append((topic, subtopic, index)) or {"question": "q", "answer": "a", "topic": topic})
    first = dg.run_next()
    assert first["result"]["ok"]
    assert len(calls) == 1
    job = dg.load_jobs()[0]
    assert job["cursor"] == 1
    assert job["completed"] == 1


def test_extra_fields_are_rejected():
    import data_generation as dg
    template = {"fields": [{"name": "topic", "type": "string", "required": True}]}
    result = dg.audit_item({"topic": "x", "hallucinated": "y"}, template, "x")
    assert not result["ok"]
    assert "unexpected fields" in result["errors"][0]


def test_data_mode_is_public():
    import modes
    assert modes.normalize_mode("data") == "data_generation"
    assert any(x["id"] == "data_generation" for x in modes.public_modes())


def test_data_chat_control_is_not_free_form_generation(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    monkeypatch.setattr(dg, "chat_once", lambda *a, **k: (_ for _ in ()).throw(AssertionError("model should not be called for queue control")))
    result = dg.process_chat("generate 25 items for Chemistry")
    assert result["kind"] == "job_created"
    assert result["job"]["total"] == 25


def test_data_chat_asks_for_template_and_topic_when_missing(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    result = dg.process_chat("hello")
    assert result["kind"] == "needs_input"
    assert "template" in result["message"].lower()
    assert "topic" in result["message"].lower()


def test_calculation_verification_is_deterministic():
    import data_generation as dg
    template = {
        "fields": [
            {"name": "mass", "type": "number", "required": True},
            {"name": "acceleration", "type": "number", "required": True},
            {"name": "force", "type": "number", "required": True},
            {"name": "topic", "type": "string", "required": True},
        ],
        "calculations": [{"name": "F=ma", "expression": "mass * acceleration", "variables": {"mass": "mass", "acceleration": "acceleration"}, "output_field": "force"}],
    }
    assert dg.verify_calculations({"mass": 4, "acceleration": 3, "force": 12, "topic": "Newton's laws"}, template)["ok"]
    bad = dg.verify_calculations({"mass": 4, "acceleration": 3, "force": 13, "topic": "Newton's laws"}, template)
    assert not bad["ok"]


def test_visual_spec_is_validated_and_svg_is_built(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    template = {
        "fields": [
            {"name": "topic", "type": "string", "required": True},
            {"name": "visual_spec", "type": "object", "required": True},
        ],
        "visuals": [{"type": "svg", "spec_field": "visual_spec", "required": True, "required_labels": ["cell"]}],
    }
    item = {"topic": "biology", "visual_spec": {"width": 300, "height": 200, "elements": [{"type": "text", "x": 20, "y": 30, "text": "cell"}]}}
    built = dg.build_visuals(item, template, "jobx", 1)
    assert built["ok"]
    assert built["artifacts"] and built["artifacts"][0]["type"] == "svg"


def test_visual_required_label_rejects_incomplete_diagram():
    import data_generation as dg
    template = {"visuals": [{"type": "svg", "spec_field": "diagram", "required": True, "required_labels": ["mitochondrion"]}]}
    item = {"diagram": {"width": 100, "height": 100, "elements": [{"type": "text", "x": 1, "y": 1, "text": "cell"}]}}
    result = dg._validate_visual_spec(item["diagram"], template["visuals"][0])
    assert not result["ok"]


def test_bulk_worker_keeps_model_and_artifact_work_item_bounded(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    dg.save_template({"name": "physics", "fields": [
        {"name": "topic", "type": "string", "required": True},
        {"name": "mass", "type": "number", "required": True},
        {"name": "acceleration", "type": "number", "required": True},
        {"name": "force", "type": "number", "required": True},
        {"name": "visual_spec", "type": "object", "required": True},
    ], "rules": [], "calculations": [{"expression": "mass * acceleration", "variables": {"mass": "mass", "acceleration": "acceleration"}, "output_field": "force"}], "visuals": [{"type": "svg", "spec_field": "visual_spec", "required": True}]})
    dg.create_job("Mechanics", ["Force"], 2)
    calls = []
    item = {"topic": "Mechanics", "mass": 2, "acceleration": 5, "force": 10, "visual_spec": {"width": 120, "height": 80, "elements": [{"type": "text", "x": 10, "y": 20, "text": "F"}]}}
    monkeypatch.setattr(dg, "_generate_one", lambda *a, **k: calls.append(1) or item)
    result = dg.run_next()
    assert result["result"]["ok"]
    assert len(calls) == 1
    assert result["result"]["calculations"]["checks"][0]["ok"]
    assert result["result"]["artifacts"][0]["type"] == "svg"


def test_visual_artifacts_keep_sidecar_manifest(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    dg.save_template({"name": "diagram", "fields": [
        {"name": "topic", "type": "string", "required": True},
        {"name": "visual_spec", "type": "object", "required": True},
    ], "rules": [], "visuals": [{"type": "svg", "spec_field": "visual_spec", "required": True}]})
    dg.create_job("Cells", ["Cell structure"], 1)
    item = {"topic": "Cells", "visual_spec": {"width": 120, "height": 80, "elements": [{"type": "text", "x": 5, "y": 15, "text": "cell"}]}}
    monkeypatch.setattr(dg, "chat_once", lambda *a, **k: {"content": json.dumps(item)})
    result = dg.run_next()
    assert result["result"]["ok"]
    job_id = result["job"]["id"]
    manifest = tmp_path / "artifacts" / f"{job_id}.jsonl"
    assert manifest.exists()
    assert json.loads(manifest.read_text())["item_index"] == 1


def test_visual_svg_is_embedded_in_declared_output_field_and_artifact_matches(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    dg.save_template({"name": "lesson", "fields": [
        {"name": "topic", "type": "string", "required": True},
        {"name": "visual_spec", "type": "object", "required": True},
        {"name": "diagram_svg", "type": "string", "required": True},
    ], "rules": [], "output": {"format": "jsonl"}, "visuals": [
        {"type": "svg", "spec_field": "visual_spec", "output_field": "diagram_svg", "required": True,
         "required_labels": ["cell"]}
    ]})
    dg.create_job("Biology", ["Cells"], 1)
    item = {"topic": "Biology", "visual_spec": {"width": 120, "height": 80,
        "elements": [{"type": "text", "x": 5, "y": 15, "text": "cell"}]}}
    monkeypatch.setattr(dg, "chat_once", lambda *a, **k: {"content": json.dumps(item)})
    result = dg.run_next()
    assert result["result"]["ok"]
    final = result["result"]["item"]
    assert final["diagram_svg"].startswith("<svg")
    assert isinstance(final["visual_spec"], dict)
    manifest = tmp_path / "artifacts" / f"{result['job']['id']}.jsonl"
    record = json.loads(manifest.read_text().splitlines()[0])
    artifact = record["artifacts"][0]
    assert artifact["output_field"] == "diagram_svg"
    assert artifact["sha256"]
    assert artifact["sha256"] == __import__("hashlib").sha256(final["diagram_svg"].encode()).hexdigest()


def test_visual_output_field_must_be_declared_string(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    result = dg.save_template({"name": "bad", "fields": [
        {"name": "topic", "type": "string"},
        {"name": "visual_spec", "type": "object"},
        {"name": "diagram_svg", "type": "object"},
    ], "visuals": [{"type": "svg", "spec_field": "visual_spec", "output_field": "diagram_svg"}]})
    assert not result["ok"]
    assert "output_field must be a string" in result["errors"][0]


def test_saved_jsonl_contains_embedded_svg(tmp_path, monkeypatch):
    dg = _module(tmp_path, monkeypatch)
    dg.save_template({"name": "lesson", "fields": [
        {"name": "topic", "type": "string", "required": True},
        {"name": "diagram", "type": "object", "required": True},
        {"name": "svg", "type": "string", "required": True},
    ], "visuals": [{"type": "svg", "spec_field": "diagram", "output_field": "svg", "required": True}]})
    job = dg.create_job("Physics", ["Forces"], 1)["job"]
    item = {"topic": "Physics", "diagram": {"width": 100, "height": 60,
        "elements": [{"type": "line", "x1": 10, "y1": 30, "x2": 90, "y2": 30}]}}
    monkeypatch.setattr(dg, "chat_once", lambda *a, **k: {"content": json.dumps(item)})
    result = dg.run_next()
    assert result["result"]["ok"]
    saved = json.loads((tmp_path / "results" / f"{job['id']}.jsonl").read_text().splitlines()[0])
    assert saved["svg"].startswith("<svg")
