"""Run scripts, install packages, serve folders."""

import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

from config import FILES_DIR


MAX_OUT = 6000
_servers: dict[int, dict] = {}


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def run_script(path: str, timeout: int = 120) -> dict:
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    ext = p.suffix.lower()
    if ext == ".ps1":
        argv = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(p)]
    elif ext == ".bat" or ext == ".cmd":
        argv = [str(p)]
    elif ext == ".sh":
        argv = ["bash", str(p)] if platform.system() != "Windows" else ["cmd", "/c", str(p)]
    elif ext == ".py":
        argv = [sys.executable, str(p)]
    else:
        return {"ok": False, "error": f"unsupported script type: {ext}"}

    try:
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=int(timeout),
            encoding="utf-8", errors="replace", cwd=str(p.parent),
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[:MAX_OUT],
            "stderr": (proc.stderr or "")[:MAX_OUT],
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def pip_install(packages: str) -> dict:
    if not packages.strip():
        return {"ok": False, "error": "packages required"}
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install"] + packages.split(),
            capture_output=True, text=True, timeout=300,
            encoding="utf-8", errors="replace",
        )
        return {"ok": proc.returncode == 0,
                "stdout": (proc.stdout or "")[-3000:],
                "stderr": (proc.stderr or "")[-2000:]}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def pip_list() -> dict:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "list"],
            capture_output=True, text=True, timeout=60,
            encoding="utf-8", errors="replace",
        )
        lines = [l for l in (proc.stdout or "").splitlines() if l.strip()]
        return {"ok": True, "count": len(lines) - 2, "packages": lines[:300]}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def pip_freeze(out_file: str = "") -> dict:
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "freeze"],
            capture_output=True, text=True, timeout=60,
            encoding="utf-8", errors="replace",
        )
        content = proc.stdout or ""
        if out_file:
            target = _resolve(out_file)
            target.write_text(content, encoding="utf-8")
            return {"ok": True, "path": str(target), "count": len(content.splitlines())}
        return {"ok": True, "content": content[:MAX_OUT], "count": len(content.splitlines())}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def serve_folder(path: str = "", port: int = 8080) -> dict:
    """Start a static HTTP server on a folder. Returns the port."""
    p = _resolve(path) if path else FILES_DIR
    if not p.exists() or not p.is_dir():
        return {"ok": False, "error": f"not a directory: {p}"}

    try:
        port = int(port)
    except (TypeError, ValueError):
        port = 8080

    if port in _servers:
        return {"ok": False, "error": f"port {port} already serving"}

    def run():
        try:
            from functools import partial
            from http.server import HTTPServer, SimpleHTTPRequestHandler
            handler = partial(SimpleHTTPRequestHandler, directory=str(p))
            httpd = HTTPServer(("127.0.0.1", port), handler)
            _servers[port] = {"httpd": httpd, "path": str(p), "started": time.time()}
            httpd.serve_forever()
        except Exception as e:
            _servers.pop(port, None)
            print(f"[serve_folder] {port}: {e}")

    t = threading.Thread(target=run, daemon=True)
    t.start()
    time.sleep(0.5)
    return {"ok": True, "port": port, "url": f"http://127.0.0.1:{port}", "path": str(p)}


def serve_stop(port: int) -> dict:
    try:
        port = int(port)
    except (TypeError, ValueError):
        return {"ok": False, "error": "bad port"}
    srv = _servers.pop(port, None)
    if not srv:
        return {"ok": False, "error": "not serving"}
    try:
        srv["httpd"].shutdown()
        return {"ok": True, "stopped": port}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def serve_list() -> dict:
    items = []
    for port, srv in _servers.items():
        items.append({
            "port": port,
            "path": srv["path"],
            "uptime": round(time.time() - srv["started"], 1),
        })
    return {"ok": True, "count": len(items), "servers": items}


TOOLS = {
    "run_script": {"fn": run_script, "schema": {"name": "run_script", "description": "Run a .py, .ps1, .bat, or .sh script and capture output.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "timeout": {"type": "integer"}}, "required": ["path"]}}},
    "pip_install": {"fn": pip_install, "schema": {"name": "pip_install", "description": "Install Python packages.", "parameters": {"type": "object", "properties": {"packages": {"type": "string"}}, "required": ["packages"]}}},
    "pip_list": {"fn": pip_list, "schema": {"name": "pip_list", "description": "List installed Python packages.", "parameters": {"type": "object", "properties": {}, "required": []}}},
    "pip_freeze": {"fn": pip_freeze, "schema": {"name": "pip_freeze", "description": "Output pip freeze (optionally to a file).", "parameters": {"type": "object", "properties": {"out_file": {"type": "string"}}, "required": []}}},
    "serve_folder": {"fn": serve_folder, "schema": {"name": "serve_folder", "description": "Start a static HTTP server on a folder.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "port": {"type": "integer"}}, "required": []}}},
    "serve_stop": {"fn": serve_stop, "schema": {"name": "serve_stop", "description": "Stop a running static HTTP server.", "parameters": {"type": "object", "properties": {"port": {"type": "integer"}}, "required": ["port"]}}},
    "serve_list": {"fn": serve_list, "schema": {"name": "serve_list", "description": "List running static HTTP servers.", "parameters": {"type": "object", "properties": {}, "required": []}}},
}