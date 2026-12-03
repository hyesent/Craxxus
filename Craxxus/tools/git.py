"""Full git wrapper: status, branch, merge, push, pull, stash, reset, reflog, blame."""

from pathlib import Path

from config import FILES_DIR


MAX_OUT = 6000


def _resolve_repo(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _run(repo: Path, args: list[str], timeout: int = 30) -> dict:
    import subprocess
    try:
        proc = subprocess.run(
            ["git"] + args,
            cwd=str(repo),
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[:MAX_OUT],
            "stderr": (proc.stderr or "")[:MAX_OUT],
        }
    except FileNotFoundError:
        return {"ok": False, "error": "git not installed or not on PATH"}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _r(repo: str) -> Path:
    return _resolve_repo(repo or str(FILES_DIR))


# ---------- read-only ----------

def git_status(repo: str = "") -> dict:
    return _run(_r(repo), ["status", "--short", "--branch"])


def git_log(repo: str = "", n: int = 20) -> dict:
    return _run(_r(repo), ["log", f"-{int(n)}", "--oneline", "--decorate"])


def git_diff(repo: str = "", staged: bool = False) -> dict:
    args = ["diff"] + (["--cached"] if staged else [])
    return _run(_r(repo), args)


def git_branch(repo: str = "") -> dict:
    return _run(_r(repo), ["branch", "-vv"])


def git_reflog(repo: str = "", n: int = 30) -> dict:
    return _run(_r(repo), ["reflog", f"-{int(n)}"])


def git_blame(repo: str = "", file: str = "") -> dict:
    if not file:
        return {"ok": False, "error": "file required"}
    return _run(_r(repo), ["blame", file])


def git_remote(repo: str = "") -> dict:
    return _run(_r(repo), ["remote", "-v"])


def git_stash_list(repo: str = "") -> dict:
    return _run(_r(repo), ["stash", "list"])


def git_show(repo: str = "", ref: str = "HEAD") -> dict:
    return _run(_r(repo), ["show", "--stat", ref])


# ---------- write ----------

def git_add(repo: str = "", paths: str = ".") -> dict:
    return _run(_r(repo), ["add", paths])


def git_commit(repo: str = "", message: str = "") -> dict:
    if not message.strip():
        return {"ok": False, "error": "message required"}
    return _run(_r(repo), ["commit", "-m", message.strip()])


def git_branch_create(repo: str = "", name: str = "", checkout: bool = True) -> dict:
    if not name:
        return {"ok": False, "error": "name required"}
    args = ["checkout", "-b", name] if checkout else ["branch", name]
    return _run(_r(repo), args)


def git_checkout(repo: str = "", ref: str = "") -> dict:
    if not ref:
        return {"ok": False, "error": "ref required"}
    return _run(_r(repo), ["checkout", ref])


def git_branch_delete(repo: str = "", name: str = "", force: bool = False) -> dict:
    if not name:
        return {"ok": False, "error": "name required"}
    return _run(_r(repo), ["branch", "-D" if force else "-d", name])


def git_merge(repo: str = "", branch: str = "") -> dict:
    if not branch:
        return {"ok": False, "error": "branch required"}
    return _run(_r(repo), ["merge", branch])


def git_push(repo: str = "", remote: str = "origin", branch: str = "") -> dict:
    args = ["push", remote]
    if branch:
        args.append(branch)
    return _run(_r(repo), args)


def git_pull(repo: str = "", remote: str = "origin", branch: str = "") -> dict:
    args = ["pull", remote]
    if branch:
        args.append(branch)
    return _run(_r(repo), args)


def git_fetch(repo: str = "") -> dict:
    return _run(_r(repo), ["fetch", "--all"])


def git_stash(repo: str = "", message: str = "") -> dict:
    args = ["stash"]
    if message:
        args.extend(["-m", message])
    return _run(_r(repo), args)


def git_stash_pop(repo: str = "") -> dict:
    return _run(_r(repo), ["stash", "pop"])


def git_reset(repo: str = "", ref: str = "HEAD", mode: str = "soft") -> dict:
    if mode not in ("soft", "mixed", "hard"):
        return {"ok": False, "error": "mode must be soft/mixed/hard"}
    return _run(_r(repo), ["reset", f"--{mode}", ref])


def git_clone(url: str, dest: str = "") -> dict:
    if not url:
        return {"ok": False, "error": "url required"}
    target = _resolve_repo(dest) if dest else FILES_DIR / "clones"
    import subprocess
    try:
        proc = subprocess.run(
            ["git", "clone", url, str(target)],
            capture_output=True, text=True, timeout=120,
            encoding="utf-8", errors="replace",
        )
        return {
            "ok": proc.returncode == 0,
            "stdout": (proc.stdout or "")[:MAX_OUT],
            "stderr": (proc.stderr or "")[:MAX_OUT],
            "path": str(target),
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "git_status": {"fn": git_status, "schema": {"name": "git_status", "description": "Show git status (branch, changes).", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}}, "required": []}}},
    "git_log": {"fn": git_log, "schema": {"name": "git_log", "description": "Recent commits.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "n": {"type": "integer"}}, "required": []}}},
    "git_diff": {"fn": git_diff, "schema": {"name": "git_diff", "description": "Show diff of unstaged or staged changes.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "staged": {"type": "boolean"}}, "required": []}}},
    "git_branch": {"fn": git_branch, "schema": {"name": "git_branch", "description": "List branches.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}}, "required": []}}},
    "git_reflog": {"fn": git_reflog, "schema": {"name": "git_reflog", "description": "Show reflog for recovering lost commits.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "n": {"type": "integer"}}, "required": []}}},
    "git_blame": {"fn": git_blame, "schema": {"name": "git_blame", "description": "Show who last edited each line of a file.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "file": {"type": "string"}}, "required": ["file"]}}},
    "git_remote": {"fn": git_remote, "schema": {"name": "git_remote", "description": "List remotes.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}}, "required": []}}},
    "git_stash_list": {"fn": git_stash_list, "schema": {"name": "git_stash_list", "description": "List stashed changes.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}}, "required": []}}},
    "git_show": {"fn": git_show, "schema": {"name": "git_show", "description": "Show a commit or ref.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "ref": {"type": "string"}}, "required": []}}},
    "git_add": {"fn": git_add, "schema": {"name": "git_add", "description": "Stage changes.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "paths": {"type": "string"}}, "required": []}}},
    "git_commit": {"fn": git_commit, "schema": {"name": "git_commit", "description": "Commit staged changes.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "message": {"type": "string"}}, "required": ["message"]}}},
    "git_branch_create": {"fn": git_branch_create, "schema": {"name": "git_branch_create", "description": "Create a new branch.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "name": {"type": "string"}, "checkout": {"type": "boolean"}}, "required": ["name"]}}},
    "git_checkout": {"fn": git_checkout, "schema": {"name": "git_checkout", "description": "Switch branch or ref.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "ref": {"type": "string"}}, "required": ["ref"]}}},
    "git_branch_delete": {"fn": git_branch_delete, "schema": {"name": "git_branch_delete", "description": "Delete a branch.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "name": {"type": "string"}, "force": {"type": "boolean"}}, "required": ["name"]}}},
    "git_merge": {"fn": git_merge, "schema": {"name": "git_merge", "description": "Merge a branch into current.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "branch": {"type": "string"}}, "required": ["branch"]}}},
    "git_push": {"fn": git_push, "schema": {"name": "git_push", "description": "Push to remote.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "remote": {"type": "string"}, "branch": {"type": "string"}}, "required": []}}},
    "git_pull": {"fn": git_pull, "schema": {"name": "git_pull", "description": "Pull from remote.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "remote": {"type": "string"}, "branch": {"type": "string"}}, "required": []}}},
    "git_fetch": {"fn": git_fetch, "schema": {"name": "git_fetch", "description": "Fetch from all remotes.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}}, "required": []}}},
    "git_stash": {"fn": git_stash, "schema": {"name": "git_stash", "description": "Stash current changes.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "message": {"type": "string"}}, "required": []}}},
    "git_stash_pop": {"fn": git_stash_pop, "schema": {"name": "git_stash_pop", "description": "Pop the latest stash.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}}, "required": []}}},
    "git_reset": {"fn": git_reset, "schema": {"name": "git_reset", "description": "Reset to a ref (soft/mixed/hard). Use only on explicit request.", "parameters": {"type": "object", "properties": {"repo": {"type": "string"}, "ref": {"type": "string"}, "mode": {"type": "string"}}, "required": []}}},
    "git_clone": {"fn": git_clone, "schema": {"name": "git_clone", "description": "Clone a repository.", "parameters": {"type": "object", "properties": {"url": {"type": "string"}, "dest": {"type": "string"}}, "required": ["url"]}}},
}