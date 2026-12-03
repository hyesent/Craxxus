from registry import Registry
import router
from risk_policy import classify_tool
import audit


def test_every_routed_tool_is_registered_and_every_registered_tool_is_routed():
    reg = Registry()
    router.configure_available_tools(reg.names())
    registered = set(reg.names())
    routed = {name for names in router.GROUP_TOOLS.values() for name in names}
    assert routed == registered


def test_audit_code_is_registered_and_routed():
    reg = Registry()
    router.configure_available_tools(reg.names())
    assert reg.has("audit_code")
    assert "audit_code" in router.GROUP_TOOLS["code_quality"]


def test_github_write_actions_require_confirmation():
    for name in (
        "github_auth_login", "github_auth_logout", "github_repo_create",
        "github_pr_create", "github_issue_create",
    ):
        decision = classify_tool(name)
        assert decision.level == "external"
        assert decision.action == "confirm"


def test_github_read_status_does_not_require_confirmation():
    decision = classify_tool("github_auth_status")
    assert decision.action == "allow"


def test_unparseable_audit_fails_closed(monkeypatch):
    monkeypatch.setattr(audit, "chat_once", lambda *args, **kwargs: {"content": "not json"})
    result = audit.audit_code("write a function", "def f(): pass")
    assert result["ok"] is False
    assert result["verdict"] == "unknown"
