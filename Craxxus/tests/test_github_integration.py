import importlib
from unittest.mock import patch

import tools.github as github
from registry import Registry
from router import GROUP_TOOLS, configure_available_tools


def test_github_tools_registered_and_routed():
    r = Registry()
    configure_available_tools(r.names())
    expected = {
        "github_auth_status", "github_auth_login", "github_auth_logout",
        "github_repo_list", "github_repo_create", "github_pr_create",
        "github_issue_create",
    }
    assert expected.issubset(set(r.names()))
    assert expected.issubset(set(GROUP_TOOLS["github"]))


def test_github_commands_never_accept_tokens(monkeypatch):
    calls = []

    def fake_run(args, timeout=60):
        calls.append((args, timeout))
        return {"ok": True, "stdout": "Logged in", "stderr": ""}

    monkeypatch.setattr(github, "_run", fake_run)
    result = github.github_auth_login()
    assert result["ok"] is True
    assert calls == [(["auth", "login", "--hostname", "github.com", "--git-protocol", "https", "--web"], 300)]


def test_github_auth_status_does_not_expose_credentials(monkeypatch):
    monkeypatch.setattr(github, "_run", lambda *a, **k: {"ok": True, "stdout": "Logged in to github.com as test-user", "stderr": ""})
    result = github.github_auth_status()
    assert result["authenticated"] is True
    assert "token" not in result
    assert "oauth" not in result


def test_github_login_requires_no_token_argument():
    schema = github.TOOLS["github_auth_login"]["schema"]
    assert schema["parameters"]["properties"] == {}
    assert schema["parameters"]["required"] == []
