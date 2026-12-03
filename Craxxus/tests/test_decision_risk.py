from decision_engine import decide_request
from risk_policy import classify_tool


def test_simple_chat_does_not_plan():
    d = decide_request("what is the capital of Nigeria?")
    assert d.decision == "chat"


def test_single_action_is_tool_not_plan():
    d = decide_request("resize this image")
    assert d.decision == "tool"


def test_substantial_work_plans():
    d = decide_request("inspect the project, fix the bugs, then run the tests and report what changed")
    assert d.decision == "plan"


def test_conversation_mode_never_plans():
    d = decide_request("inspect this project and fix it", mode="conversation")
    assert d.decision == "chat"


def test_risk_policy_read_only():
    d = classify_tool("project_search", {"description": "search project"})
    assert d.level == "read"
    assert d.action == "allow"


def test_risk_policy_destructive_requires_confirmation():
    d = classify_tool("fs_delete", {"description": "delete a file"})
    assert d.level in {"destructive", "irreversible"}
    assert d.action == "confirm"


def test_risk_policy_unknown_is_verified_not_auto_allowed():
    d = classify_tool("mystery_tool", {"description": "does something unusual"})
    assert d.level == "uncertain"
    assert d.action == "verify"
