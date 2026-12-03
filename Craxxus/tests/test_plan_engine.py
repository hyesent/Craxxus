import plan_engine


class DummyRegistry:
    def names(self):
        return ["boom"]

    def schema(self, name):
        return {"name": name, "description": "dummy", "parameters": {"type": "object"}}

    def validate_args(self, name, args):
        return {"ok": True}

    def call(self, name, args):
        raise RuntimeError("boom")


def test_execute_step_contains_tool_exception(monkeypatch):
    monkeypatch.setattr(plan_engine, "chat_stream", lambda *a, **k: iter([
        {"type": "tool", "name": "boom", "args": {}},
        {"type": "done"},
    ]))
    result = plan_engine._execute_step(
        {"id": 1, "title": "Boom", "objective": "run boom", "capability": "test", "tool": "boom",
         "done_when": "done", "depends_on": []},
        "run boom", [], DummyRegistry()
    )
    assert result["ok"] is False
    assert "RuntimeError" in result["error"]
    assert result["retryable"] is True


def test_review_failure_is_not_success(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("model unavailable")
    monkeypatch.setattr(plan_engine, "chat_stream", fail)
    result = plan_engine._review_step(
        {"id": 1, "title": "x", "objective": "x", "done_when": "x"},
        {"ok": True}, "x", DummyRegistry()
    )
    assert result["step_complete"] is False
    assert result["failure_type"] == "unknown"


def test_review_low_confidence_cannot_complete(monkeypatch):
    monkeypatch.setattr(plan_engine, "chat_stream", lambda *a, **k: iter([
        {"type": "text", "text": '{"step_complete": true, "confidence": 0.4, "note": "ambiguous", "evidence": []}'},
        {"type": "done"},
    ]))
    result = plan_engine._review_step(
        {"id": 1, "title": "x", "objective": "x", "done_when": "x"},
        {"ok": True}, "x", DummyRegistry()
    )
    assert result["step_complete"] is False
    assert result["confidence"] == 0.4
    assert result["uncertainty"]


def test_execution_intent_callback_runs_before_tool(monkeypatch):
    seen = []
    class SafeRegistry(DummyRegistry):
        def call(self, name, args):
            assert seen == [(name, args)]
            return {"ok": True, "value": 1}

    monkeypatch.setattr(plan_engine, "chat_stream", lambda *a, **k: iter([
        {"type": "tool", "name": "boom", "args": {"x": 1}},
        {"type": "done"},
    ]))
    result = plan_engine._execute_step(
        {"id": 1, "title": "Boom", "objective": "run boom", "capability": "test", "tool": "boom",
         "done_when": "done", "depends_on": []},
        "run boom", [], SafeRegistry(), before_tool_call=lambda name, args: seen.append((name, args))
    )
    assert result["ok"] is True
    assert seen == [("boom", {"x": 1})]


def test_recover_running_becomes_uncertain(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plan = {"id":"abc","status":"running","steps":[{"id":1,"status":"running"}]}
    recovered = plans.recover_for_resume(plan)
    assert recovered["status"] == "needs_confirmation"
    assert recovered["steps"][0]["status"] == "execution_uncertain"
    assert recovered["steps"][0]["confidence"] == 0.0


def test_resume_requires_confirmation_for_uncertain_step(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plan = {"id":"resume1","request":"do it","status":"needs_confirmation","steps":[{
        "id":1,"title":"side effect","objective":"do it","status":"execution_uncertain",
        "depends_on":[],"attempts":1,"max_attempts":2
    }]}
    plans.save_plan(plan)
    ok, message, loaded = plan_engine.resume_plan("resume1", lambda e: None, DummyRegistry(), confirm_uncertain=False)
    assert ok is False
    assert "confirmation" in message.lower()
    assert loaded["steps"][0]["status"] == "execution_uncertain"


def test_plan_id_rejects_path_traversal(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    assert plans.load_plan("../escape") is None


def test_resume_confirm_releases_uncertain_step(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plan = {"id":"resume2","request":"do it","status":"needs_confirmation","steps":[{
        "id":1,"title":"side effect","objective":"do it","status":"execution_uncertain",
        "depends_on":[],"attempts":1,"max_attempts":2
    }]}
    plans.save_plan(plan)
    monkeypatch.setattr(plan_engine, "_execute_step", lambda step, *args, **kwargs: {"ok": True, "result": "done", "_tool": "boom"})
    monkeypatch.setattr(plan_engine, "_review_step", lambda *args, **kwargs: {
        "step_complete": True, "confidence": 1.0, "note": "verified", "failure_type": "none",
        "uncertainty": "", "evidence": ["done"], "next_step_adjustments": []
    })
    monkeypatch.setattr(plan_engine, "chat_stream", lambda *a, **k: iter([
        {"type":"text","text":"Completed safely."},{"type":"done"}
    ]))
    ok, text, loaded = plan_engine.resume_plan("resume2", lambda e: None, DummyRegistry(), confirm_uncertain=True)
    assert ok is True
    assert loaded["status"] == "completed"
    assert loaded["steps"][0]["status"] == "completed"


def test_resume_requires_confirmation_for_low_confidence_success(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plan = {"id":"resume_low","request":"do it","status":"needs_confirmation","steps":[{
        "id":1,"title":"side effect","objective":"do it","status":"needs_confirmation",
        "depends_on":[],"attempts":1,"max_attempts":2,"confidence":0.4,"result":"done"
    }]}
    plans.save_plan(plan)
    calls=[]
    monkeypatch.setattr(plan_engine, "_execute_step", lambda *args, **kwargs: calls.append(1) or {"ok": True, "result": "DUPLICATE"})
    ok, message, loaded = plan_engine.resume_plan("resume_low", lambda e: None, DummyRegistry(), confirm_uncertain=False)
    assert ok is False
    assert "accept" in message.lower()
    assert calls == []
    assert loaded["steps"][0]["status"] == "needs_confirmation"


def test_accept_low_confidence_does_not_retry(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plan = {"id":"resume_accept","request":"do it","status":"needs_confirmation","steps":[{
        "id":1,"title":"side effect","objective":"do it","status":"needs_confirmation",
        "depends_on":[],"attempts":1,"max_attempts":2,"confidence":0.4,"result":"done"
    }]}
    plans.save_plan(plan)
    calls=[]
    monkeypatch.setattr(plan_engine, "_execute_step", lambda *args, **kwargs: calls.append(1) or {"ok": True})
    monkeypatch.setattr(plan_engine, "chat_stream", lambda *a, **k: iter([]))
    ok, message, loaded = plan_engine.resume_plan("resume_accept", lambda e: None, DummyRegistry(), confirm_uncertain=True, confirmation_action="accept")
    assert calls == []
    assert ok is True
    assert loaded["steps"][0]["status"] == "completed"
    assert loaded["steps"][0]["human_confirmed"] is True


def test_invalid_confirmation_action_is_rejected(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plan = {"id":"resume_bad_action","request":"do it","status":"needs_confirmation","steps":[{
        "id":1,"title":"x","objective":"x","status":"needs_confirmation","depends_on":[]
    }]}
    plans.save_plan(plan)
    ok, message, _ = plan_engine.resume_plan("resume_bad_action", lambda e: None, DummyRegistry(), confirm_uncertain=True, confirmation_action="wat")
    assert ok is False
    assert "invalid confirmation action" in message.lower()


def test_adaptive_replan_never_rewrites_completed_steps(monkeypatch):
    plan = {
        "id": "adaptive1",
        "request": "finish the task",
        "steps": [
            {"id": 1, "title": "done", "status": "completed", "result": "kept"},
            {"id": 2, "title": "old", "status": "pending"},
        ],
    }
    decision = {"decision": "replan", "reason": "new evidence", "steps": [
        {"id": 99, "title": "replacement", "objective": "new action", "status": "pending", "depends_on": []}
    ]}
    plan_engine._apply_adaptive_replan(plan, plan["steps"][1], decision)
    assert [s["id"] for s in plan["steps"] if s["status"] == "completed"] == [1]
    assert plan["steps"][0]["result"] == "kept"
    assert any(s["title"] == "replacement" for s in plan["steps"])
    assert plan["replan_count"] == 1


def test_adaptive_supervisor_normalizes_invalid_decision(monkeypatch):
    monkeypatch.setattr(plan_engine, "chat_stream", lambda *a, **k: iter([
        {"type": "text", "text": '{"decision":"nonsense","reason":"x","steps":[]}'},
        {"type": "done"},
    ]))
    result = plan_engine._adaptive_replan(
        {"request": "x", "steps": []},
        {"id": 1, "status": "failed"},
        {"ok": False, "error": "bad"},
        {"step_complete": False},
        DummyRegistry(),
    )
    assert result["decision"] == "continue"


def test_adaptive_replan_replaces_failed_and_future_work(monkeypatch, tmp_path):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plan_engine.save_plan({
        "id": "adaptive2", "request": "do task", "status": "running",
        "steps": [
            {"id": 1, "title": "done", "objective": "done", "status": "completed", "result": "ok", "confidence": 1.0},
            {"id": 2, "title": "failed", "objective": "bad", "status": "pending", "depends_on": [1], "attempts": 0, "max_attempts": 2},
            {"id": 3, "title": "future", "objective": "old", "status": "pending", "depends_on": [2], "attempts": 0, "max_attempts": 2},
        ],
    })
    monkeypatch.setattr(plan_engine, "_execute_step", lambda *a, **k: {"ok": False, "error": "nope", "retryable": True})
    monkeypatch.setattr(plan_engine, "_review_step", lambda *a, **k: {
        "step_complete": False, "confidence": 0.0, "note": "failed", "failure_type": "wrong_tool",
        "uncertainty": "", "evidence": [], "next_step_adjustments": []
    })
    monkeypatch.setattr(plan_engine, "_adaptive_replan", lambda *a, **k: {
        "decision": "replan", "reason": "wrong approach", "clarification": "", "steps": [{
            "id": 4, "title": "replacement", "objective": "use another approach", "capability": "files",
            "done_when": "done", "depends_on": [1], "status": "pending", "attempts": 0, "max_attempts": 2
        }]
    })
    # First approach fails; replacement completes, so the plan can finish.
    calls = {"n": 0}
    def execute(step, *a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"ok": False, "error": "nope", "retryable": True}
        return {"ok": True, "result": "replacement", "_tool": "boom"}
    monkeypatch.setattr(plan_engine, "_execute_step", execute)
    def review(step, result, *args, **kwargs):
        if not result.get("ok"):
            return {"step_complete": False, "confidence": 0.0, "note": "failed", "failure_type": "wrong_tool",
                    "uncertainty": "", "evidence": [], "next_step_adjustments": []}
        return {"step_complete": True, "confidence": 1.0, "note": "verified", "failure_type": "none",
                "uncertainty": "", "evidence": ["replacement"], "next_step_adjustments": []}
    monkeypatch.setattr(plan_engine, "_review_step", review)
    monkeypatch.setattr(plan_engine, "chat_stream", lambda *a, **k: iter([]))
    ok, _, loaded = plan_engine.resume_plan("adaptive2", lambda e: None, DummyRegistry(), confirm_uncertain=True)
    assert ok is True
    assert loaded["status"] == "completed"
    assert any(s["title"] == "done" and s["status"] == "completed" for s in loaded["steps"])
    assert any(s["title"] == "replacement" and s["status"] == "completed" for s in loaded["steps"])
    assert not any(s["title"] in {"failed", "future"} for s in loaded["steps"])
    assert calls["n"] >= 1


def test_resume_user_update_can_pause_for_clarification(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plans.save_plan({
        "id": "update1", "request": "original", "status": "paused",
        "steps": [{"id": 1, "title": "work", "objective": "work", "status": "pending", "depends_on": []}]
    })
    monkeypatch.setattr(plan_engine, "_adaptive_replan", lambda *a, **k: {
        "decision": "ask_user", "reason": "choice required", "clarification": "Which file should I use?", "steps": []
    })
    ok, message, loaded = plan_engine.resume_plan(
        "update1", lambda e: None, DummyRegistry(), user_update="Actually use the other file."
    )
    assert ok is False
    assert message == "Which file should I use?"
    assert loaded["status"] == "needs_user_input"
    assert loaded["clarification"] == message


def test_gated_step_stops_unrelated_pending_work(tmp_path, monkeypatch):
    import plans
    monkeypatch.setattr(plans, "PLANS_DIR", tmp_path)
    plans.save_plan({
        "id": "gate1", "request": "do both", "status": "running",
        "steps": [
            {"id": 1, "title": "uncertain", "objective": "side effect", "status": "needs_confirmation", "depends_on": []},
            {"id": 2, "title": "other", "objective": "other work", "status": "pending", "depends_on": []},
        ],
    })
    calls=[]
    monkeypatch.setattr(plan_engine, "_execute_step", lambda *a, **k: calls.append(1) or {"ok": True})
    ok, message, loaded = plan_engine.resume_plan("gate1", lambda e: None, DummyRegistry(), confirm_uncertain=False)
    assert ok is False
    assert calls == []
    assert loaded["status"] == "needs_confirmation"
    assert loaded["steps"][1]["status"] == "pending"
    assert "confirmation" in message.lower()
