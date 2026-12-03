"""Project-level coding tools used by the planner and coding specialist."""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from config import FILES_DIR, ROOT

MAX_MATCHES = 250
MAX_FILE_BYTES = 1_500_000
BACKUP_DIR = ROOT / "code_backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build", ".cache"}
TEXT_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".html", ".css", ".scss", ".json", ".md", ".txt", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml", ".sql", ".sh", ".ps1", ".bat", ".svg", ".vue", ".svelte", ".java", ".go", ".rs", ".c", ".cpp", ".h", ".hpp"}


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    return p if p.is_absolute() else FILES_DIR / p


def _files(root: Path):
    if root.is_file():
        yield root
        return
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            p = Path(base) / name
            try:
                if p.stat().st_size <= MAX_FILE_BYTES:
                    yield p
            except OSError:
                continue


def project_tree(path: str, depth: int = 4) -> dict:
    root = _resolve(path)
    if not root.exists():
        return {"ok": False, "error": f"not found: {root}"}
    depth = max(0, min(int(depth), 12))
    rows = []
    base_depth = len(root.parts)
    for p in _files(root):
        rel = p.relative_to(root) if root.is_dir() else Path(p.name)
        if len(rel.parts) <= depth:
            rows.append({"path": str(rel), "type": "file", "size": p.stat().st_size})
    if root.is_dir():
        for d in sorted(root.rglob("*")):
            if not d.is_dir() or any(part in SKIP_DIRS for part in d.parts):
                continue
            rel = d.relative_to(root)
            if len(rel.parts) <= depth:
                rows.append({"path": str(rel), "type": "dir"})
    rows.sort(key=lambda x: (x["path"].count(os.sep), x["path"]))
    return {"ok": True, "root": str(root), "entries": rows[:1000], "count": len(rows)}


def project_search(path: str, query: str, glob: str = "") -> dict:
    root = _resolve(path)
    if not root.exists():
        return {"ok": False, "error": f"not found: {root}"}
    if not query:
        return {"ok": False, "error": "query required"}
    pattern = re.compile(query, re.I)
    matches = []
    for p in _files(root):
        if glob and not p.match(glob):
            continue
        if p.suffix.lower() not in TEXT_EXTS and p.name not in {"Dockerfile", "Makefile", "Procfile"}:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                matches.append({"path": str(p), "line": i, "text": line[:500]})
                if len(matches) >= MAX_MATCHES:
                    return {"ok": True, "matches": matches, "truncated": True}
    return {"ok": True, "matches": matches, "truncated": False}


def project_dependencies(path: str) -> dict:
    root = _resolve(path)
    if not root.exists():
        return {"ok": False, "error": f"not found: {root}"}
    candidates = [
        "requirements.txt", "pyproject.toml", "Pipfile", "package.json", "package-lock.json",
        "pnpm-lock.yaml", "yarn.lock", "Cargo.toml", "go.mod", "Gemfile", "composer.json",
        "environment.yml", "Dockerfile", "docker-compose.yml", "docker-compose.yaml",
    ]
    found = []
    for name in candidates:
        p = root / name
        if p.exists() and p.is_file():
            item = {"file": str(p), "size": p.stat().st_size}
            if name == "package.json":
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    item["dependencies"] = data.get("dependencies", {})
                    item["devDependencies"] = data.get("devDependencies", {})
                    item["scripts"] = data.get("scripts", {})
                except Exception:
                    pass
            found.append(item)
    return {"ok": True, "root": str(root), "manifests": found}


def code_check(path: str) -> dict:
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    targets = [p] if p.is_file() else list(_files(p))
    errors = []
    checked = 0
    for f in targets:
        ext = f.suffix.lower()
        try:
            if ext == ".py":
                text = f.read_text(encoding="utf-8", errors="replace")
                try:
                    ast.parse(text, filename=str(f))
                except SyntaxError as e:
                    errors.append({"path": str(f), "error": str(e)})
                checked += 1
            elif ext in {".js", ".mjs", ".cjs"} and shutil.which("node"):
                proc = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, timeout=20)
                checked += 1
                if proc.returncode:
                    errors.append({"path": str(f), "stderr": proc.stderr[-1200:]})
        except Exception as e:
            errors.append({"path": str(f), "error": str(e)})
    return {"ok": not errors, "root": str(p), "checked": checked, "errors": errors[:100]}


def project_test(path: str, command: str = "", timeout: int = 300) -> dict:
    root = _resolve(path)
    if not root.exists() or not root.is_dir():
        return {"ok": False, "error": f"project directory not found: {root}"}
    if command:
        cmd = command
    elif (root / "pytest.ini").exists() or (root / "pyproject.toml").exists() or (root / "tests").is_dir():
        cmd = f'"{sys.executable}" -m pytest'
    elif (root / "package.json").exists():
        cmd = "npm test"
    elif (root / "Cargo.toml").exists():
        cmd = "cargo test"
    elif (root / "go.mod").exists():
        cmd = "go test ./..."
    else:
        return {"ok": False, "error": "no test command detected; provide command explicitly"}
    timeout = max(5, min(int(timeout), 900))
    try:
        proc = subprocess.run(cmd, cwd=str(root), shell=True, capture_output=True, text=True, timeout=timeout,
                              encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"test timeout after {timeout}s", "command": cmd}
    except Exception as e:
        return {"ok": False, "error": str(e), "command": cmd}
    return {"ok": proc.returncode == 0, "command": cmd, "returncode": proc.returncode,
            "stdout": proc.stdout[-6000:], "stderr": proc.stderr[-6000:]}


def backup_file(path: str) -> dict:
    p = _resolve(path)
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": f"file not found: {p}"}
    stamp = time.strftime("%Y%m%d_%H%M%S") + "_" + str(time.time_ns())[-6:]
    dest = BACKUP_DIR / f"{stamp}_{p.name}.bak"
    try:
        shutil.copy2(p, dest)
    except Exception as e:
        return {"ok": False, "error": f"backup failed: {e}"}
    return {"ok": True, "source": str(p), "backup": str(dest)}


def apply_patch(path: str, old_text: str, new_text: str, create_backup: bool = True) -> dict:
    p = _resolve(path)
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": f"file not found: {p}"}
    try:
        text = p.read_text(encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": f"read failed: {e}"}
    if old_text not in text:
        return {"ok": False, "error": "exact old_text was not found; refusing to modify file"}
    if text.count(old_text) != 1:
        return {"ok": False, "error": "old_text matched more than once; provide a more specific patch"}
    backup = None
    if create_backup:
        b = backup_file(str(p))
        if not b.get("ok"):
            return b
        backup = b.get("backup")
    try:
        p.write_text(text.replace(old_text, new_text, 1), encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": f"write failed: {e}", "backup": backup}
    return {"ok": True, "path": str(p), "backup": backup, "changed": True}


def rollback_file(path: str, backup: str) -> dict:
    p = _resolve(path)
    b = _resolve(backup)
    if not b.exists() or not b.is_file():
        return {"ok": False, "error": f"backup not found: {b}"}
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(b, p)
    except Exception as e:
        return {"ok": False, "error": f"rollback failed: {e}"}
    return {"ok": True, "path": str(p), "restored_from": str(b)}


def code_review(task: str, context: str = "", language: str = "python") -> dict:
    """Ask the specialized coding model for diagnosis; does not edit files."""
    from config import CODER_ENABLED, CODER_MODEL
    from llm import chat_once
    if not CODER_ENABLED:
        return {"ok": False, "error": "coder model disabled"}
    prompt = f"Language: {language}\nReview task: {task}\n\nCode/context:\n{context[:12000]}"
    try:
        r = chat_once([
            {"role": "system", "content": "You are a senior code reviewer. Diagnose concrete bugs and propose precise fixes. Be factual and concise."},
            {"role": "user", "content": prompt},
        ], model=CODER_MODEL)
        return {"ok": True, "review": r.get("content", ""), "model": CODER_MODEL}
    except Exception as e:
        return {"ok": False, "error": f"coder failed: {type(e).__name__}: {e}"}


TOOLS = {
    "project_tree": {"fn": project_tree, "schema": {"name":"project_tree", "description":"Inspect a project folder recursively and return its file/directory structure.", "parameters":{"type":"object","properties":{"path":{"type":"string"},"depth":{"type":"integer"}},"required":["path"]}}},
    "project_search": {"fn": project_search, "schema": {"name":"project_search", "description":"Search source/config files across an entire project folder for a text or regex pattern.", "parameters":{"type":"object","properties":{"path":{"type":"string"},"query":{"type":"string"},"glob":{"type":"string"}},"required":["path","query"]}}},
    "project_dependencies": {"fn": project_dependencies, "schema": {"name":"project_dependencies", "description":"Inspect common dependency manifests and project scripts.", "parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
    "code_check": {"fn": code_check, "schema": {"name":"code_check", "description":"Syntax-check Python and, when Node is installed, JavaScript files across a project.", "parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
    "project_test": {"fn": project_test, "schema": {"name":"project_test", "description":"Run a project's detected test suite or an explicitly supplied test command.", "parameters":{"type":"object","properties":{"path":{"type":"string"},"command":{"type":"string"},"timeout":{"type":"integer"}},"required":["path"]}}},
    "backup_file": {"fn": backup_file, "schema": {"name":"backup_file", "description":"Create a restorable backup of a file before editing it.", "parameters":{"type":"object","properties":{"path":{"type":"string"}},"required":["path"]}}},
    "apply_patch": {"fn": apply_patch, "schema": {"name":"apply_patch", "description":"Apply one exact text replacement to a file, refusing ambiguous matches; optionally creates a backup first.", "parameters":{"type":"object","properties":{"path":{"type":"string"},"old_text":{"type":"string"},"new_text":{"type":"string"},"create_backup":{"type":"boolean"}},"required":["path","old_text","new_text"]}}},
    "rollback_file": {"fn": rollback_file, "schema": {"name":"rollback_file", "description":"Restore a file from a previously created backup.", "parameters":{"type":"object","properties":{"path":{"type":"string"},"backup":{"type":"string"}},"required":["path","backup"]}}},
    "code_review": {"fn": code_review, "schema": {"name":"code_review", "description":"Ask the specialized coding model to inspect and diagnose code without editing files.", "parameters":{"type":"object","properties":{"task":{"type":"string"},"context":{"type":"string"},"language":{"type":"string"}},"required":["task"]}}},
}
