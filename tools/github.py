"""GitHub account integration through the official GitHub CLI (gh).

Craxxus never stores or exposes GitHub access tokens. Authentication is delegated
entirely to `gh auth login`, which uses GitHub's browser/device flow and stores
credentials in the user's normal GitHub CLI credential store.
"""

import shutil
import subprocess

MAX_OUT = 6000


def _gh_available() -> bool:
    return shutil.which("gh") is not None


def _run(args: list[str], timeout: int = 60) -> dict:
    if not _gh_available():
        return {
            "ok": False,
            "error": "GitHub CLI (gh) is not installed or not on PATH.",
            "install": "Install GitHub CLI from https://cli.github.com/ and restart Craxxus.",
        }
    try:
        proc = subprocess.run(
            ["gh", *args], capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[:MAX_OUT],
            "stderr": (proc.stderr or "")[:MAX_OUT],
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"GitHub CLI timed out after {timeout}s"}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def github_auth_status() -> dict:
    """Show GitHub authentication status without exposing tokens."""
    result = _run(["auth", "status", "--hostname", "github.com"], timeout=30)
    # gh may return non-zero when logged out; normalize useful state.
    if result.get("ok"):
        result["authenticated"] = True
    else:
        text = f"{result.get('stdout', '')}\n{result.get('stderr', '')}".lower()
        result["authenticated"] = False if "not logged in" in text or "not authenticated" in text else None
    return result


def github_auth_login() -> dict:
    """Start GitHub's browser-based login; no token is accepted as an argument."""
    return _run([
        "auth", "login", "--hostname", "github.com",
        "--git-protocol", "https", "--web",
    ], timeout=300)


def github_auth_logout() -> dict:
    """Log out of GitHub CLI for github.com."""
    return _run(["auth", "logout", "--hostname", "github.com", "--yes"], timeout=30)


def github_repo_list(limit: int = 30) -> dict:
    """List repositories visible to the authenticated GitHub account."""
    limit = max(1, min(int(limit), 100))
    return _run([
        "repo", "list", "--limit", str(limit),
        "--json", "nameWithOwner,isPrivate,description,url,defaultBranchRef",
    ], timeout=60)


def github_repo_create(name: str, private: bool = True, description: str = "", source: str = "") -> dict:
    """Create a GitHub repository, optionally pushing an existing local project."""
    if not name.strip():
        return {"ok": False, "error": "name required"}
    args = ["repo", "create", name.strip(), "--private" if private else "--public"]
    if description.strip():
        args += ["--description", description.strip()]
    if source.strip():
        args += ["--source", source.strip(), "--remote", "origin", "--push"]
    return _run(args, timeout=180)


def github_pr_create(repo: str = "", title: str = "", body: str = "", base: str = "", head: str = "") -> dict:
    """Create a pull request from the current repository branch."""
    if not title.strip():
        return {"ok": False, "error": "title required"}
    args = ["pr", "create", "--title", title.strip()]
    if body:
        args += ["--body", body]
    if base:
        args += ["--base", base]
    if head:
        args += ["--head", head]
    if repo:
        args += ["--repo", repo]
    return _run(args, timeout=120)


def github_issue_create(repo: str = "", title: str = "", body: str = "") -> dict:
    """Create a GitHub issue."""
    if not title.strip():
        return {"ok": False, "error": "title required"}
    args = ["issue", "create", "--title", title.strip()]
    if body:
        args += ["--body", body]
    if repo:
        args += ["--repo", repo]
    return _run(args, timeout=120)


TOOLS = {
    "github_auth_status": {"fn": github_auth_status, "schema": {"name": "github_auth_status", "description": "Check whether GitHub is connected to Craxxus without exposing credentials.", "parameters": {"type": "object", "properties": {}, "required": []}}},
    "github_auth_login": {"fn": github_auth_login, "schema": {"name": "github_auth_login", "description": "Connect the user's GitHub account using GitHub's browser login flow.", "parameters": {"type": "object", "properties": {}, "required": []}}},
    "github_auth_logout": {"fn": github_auth_logout, "schema": {"name": "github_auth_logout", "description": "Disconnect the GitHub account from GitHub CLI.", "parameters": {"type": "object", "properties": {}, "required": []}}},
    "github_repo_list": {"fn": github_repo_list, "schema": {"name": "github_repo_list", "description": "List repositories available to the authenticated GitHub account.", "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": []}}},
    "github_repo_create": {"fn": github_repo_create, "schema": {"name": "github_repo_create", "description": "Create a GitHub repository and optionally push a local project into it.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "private": {"type": "boolean"}, "description": {"type": "string"}, "source": {"type": "string"}}, "required": ["name"]}}},
    "github_pr_create": {"fn": github_pr_create, "schema": {"name": "github_pr_create", "description": "Create a GitHub pull request.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "title": {"type": "string"}, "body": {"type": "string"}, "base": {"type": "string"}, "head": {"type": "string"}}, "required": ["title"]}}},
    "github_issue_create": {"fn": github_issue_create, "schema": {"name": "github_issue_create", "description": "Create a GitHub issue.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "title": {"type": "string"}, "body": {"type": "string"}}, "required": ["title"]}}},
}
