"""VS Code CLI integration.

Uses the user's installed `code` command. Craxxus does not depend on VS Code
being open and does not inject credentials or workspace content into VS Code.
"""
import os
import shutil
import subprocess
from pathlib import Path

MAX_OUT = 4000

def _code_path():
    return shutil.which("code")

def _run(args, timeout=30):
    exe = _code_path()
    if not exe:
        return {"ok": False, "error": "VS Code CLI (code) is not installed or not on PATH.",
                "hint": "Install VS Code and enable its command-line interface."}
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace")
        return {"ok": p.returncode == 0, "returncode": p.returncode,
                "stdout": (p.stdout or "")[:MAX_OUT], "stderr": (p.stderr or "")[:MAX_OUT]}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"VS Code CLI timed out after {timeout}s"}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

def vscode_status():
    exe = _code_path()
    if not exe:
        return {"ok": False, "installed": False, "error": "VS Code CLI (code) is not on PATH."}
    result = _run(["--version"])
    result["installed"] = result.get("ok", False)
    result["executable"] = exe
    return result

def vscode_open(path: str = ".", new_window: bool = False, reuse_window: bool = False):
    p = Path(os.path.expandvars(os.path.expanduser(path))).resolve()
    if not p.exists():
        return {"ok": False, "error": f"Path does not exist: {p}"}
    args = []
    if new_window:
        args.append("--new-window")
    elif reuse_window:
        args.append("--reuse-window")
    args.append(str(p))
    result = _run(args)
    result["path"] = str(p)
    return result

def vscode_open_file(path: str, line: int = 0, column: int = 0, new_window: bool = False):
    p = Path(os.path.expandvars(os.path.expanduser(path))).resolve()
    if not p.is_file():
        return {"ok": False, "error": f"File does not exist: {p}"}
    args = []
    if new_window:
        args.append("--new-window")
    location = str(p)
    if line and line > 0:
        location += f":{int(line)}"
        if column and column > 0:
            location += f":{int(column)}"
    args.append(location)
    result = _run(args)
    result["path"] = str(p)
    if line > 0:
        result["line"] = int(line)
    if column > 0:
        result["column"] = int(column)
    return result

def vscode_extensions():
    result = _run(["--list-extensions", "--show-versions"])
    if result.get("ok"):
        result["extensions"] = [x.strip() for x in result.get("stdout", "").splitlines() if x.strip()]
    return result

TOOLS = {
    "vscode_status": {"fn": vscode_status, "schema": {"name":"vscode_status","description":"Check whether the VS Code CLI is available and report its version.","parameters":{"type":"object","properties":{},"required":[]}}},
    "vscode_open": {"fn": vscode_open, "schema": {"name":"vscode_open","description":"Open a project folder or path in VS Code.","parameters":{"type":"object","properties":{"path":{"type":"string"},"new_window":{"type":"boolean"},"reuse_window":{"type":"boolean"}},"required":[]}}},
    "vscode_open_file": {"fn": vscode_open_file, "schema": {"name":"vscode_open_file","description":"Open a specific file in VS Code, optionally at a line and column.","parameters":{"type":"object","properties":{"path":{"type":"string"},"line":{"type":"integer"},"column":{"type":"integer"},"new_window":{"type":"boolean"}},"required":["path"]}}},
    "vscode_extensions": {"fn": vscode_extensions, "schema": {"name":"vscode_extensions","description":"List installed VS Code extensions.","parameters":{"type":"object","properties":{},"required":[]}}},
}
