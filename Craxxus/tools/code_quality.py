"""Additional coding-agent tools: format, lint, explain, test generation, diagnostics and multi-file patches."""
from __future__ import annotations

import ast
import json
import shutil
import subprocess
import time
from pathlib import Path

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    return p if p.is_absolute() else FILES_DIR / p


def _run(cmd: list[str], cwd: Path, timeout: int = 120) -> dict:
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=max(5, min(int(timeout), 600)),
                           encoding="utf-8", errors="replace")
        return {"ok": p.returncode == 0, "returncode": p.returncode,
                "stdout": p.stdout[-8000:], "stderr": p.stderr[-8000:], "command": cmd}
    except FileNotFoundError:
        return {"ok": False, "error": f"executable not found: {cmd[0]}", "command": cmd}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"timeout after {timeout}s", "command": cmd}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "command": cmd}


def _language(path: Path) -> str:
    return {".py":"python", ".js":"javascript", ".mjs":"javascript", ".cjs":"javascript",
            ".ts":"typescript", ".tsx":"typescript", ".jsx":"javascript", ".json":"json",
            ".css":"css", ".scss":"scss", ".html":"html", ".md":"markdown"}.get(path.suffix.lower(), "unknown")


def code_format(path: str, check: bool = False) -> dict:
    p = _resolve(path)
    if not p.exists(): return {"ok": False, "error": f"not found: {p}"}
    root = p if p.is_dir() else p.parent
    targets = [p] if p.is_file() else []
    if p.is_file():
        ext = p.suffix.lower()
        if ext == ".py" and shutil.which("black"):
            cmd = ["black", "--check" if check else "--quiet", str(p)]
        elif ext in {".js", ".jsx", ".ts", ".tsx", ".css", ".scss", ".json", ".md", ".html"} and shutil.which("prettier"):
            cmd = ["prettier", "--check" if check else "--write", str(p)]
        elif ext == ".py" and shutil.which("ruff"):
            cmd = ["ruff", "format", "--check" if check else "--diff", str(p)]
        else:
            return {"ok": False, "error": f"no supported formatter installed for {_language(p)}", "path": str(p)}
    else:
        if (root / "pyproject.toml").exists() or (root / "requirements.txt").exists():
            if shutil.which("black"): cmd = ["black", "--check" if check else "--quiet", str(root)]
            elif shutil.which("ruff"): cmd = ["ruff", "format", "--check" if check else "--diff", str(root)]
            else: return {"ok": False, "error": "no Python formatter installed", "path": str(root)}
        elif (root / "package.json").exists() and shutil.which("prettier"):
            cmd = ["prettier", "--check" if check else "--write", "."]
        else: return {"ok": False, "error": "could not select a formatter for this project", "path": str(root)}
    return _run(cmd, root)


def code_lint(path: str, fix: bool = False) -> dict:
    p = _resolve(path)
    if not p.exists(): return {"ok": False, "error": f"not found: {p}"}
    root = p if p.is_dir() else p.parent
    if (p.is_file() and p.suffix.lower() == ".py") or (p.is_dir() and ((root / "pyproject.toml").exists() or (root / "requirements.txt").exists())):
        if shutil.which("ruff"):
            cmd = ["ruff", "check"] + (["--fix"] if fix else []) + [str(p)]
        elif shutil.which("flake8"):
            cmd = ["flake8", str(p)]
        else: return {"ok": False, "error": "no Python linter installed"}
    elif (root / "package.json").exists() and shutil.which("eslint"):
        cmd = ["eslint"] + (["--fix"] if fix else []) + ([str(p)] if p.is_file() else ["."])
    else:
        return {"ok": False, "error": "no supported linter installed for this project"}
    return _run(cmd, root)


def explain_code(path: str, start_line: int = 1, end_line: int = 250) -> dict:
    p = _resolve(path)
    if not p.exists() or not p.is_file(): return {"ok": False, "error": f"file not found: {p}"}
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(1, int(start_line)); end = min(len(lines), max(start, int(end_line)))
    context = "\n".join(f"{i}: {lines[i-1]}" for i in range(start, end + 1))
    try:
        from config import CODER_ENABLED, CODER_MODEL
        from llm import chat_once
        if not CODER_ENABLED: return {"ok": False, "error": "coder model disabled"}
        result = chat_once([
            {"role":"system","content":"Explain code accurately. Identify purpose, control flow, important dependencies, side effects, and suspicious behavior. Do not invent facts."},
            {"role":"user","content":f"File: {p}\nLanguage: {_language(p)}\n\n{context}"},
        ], model=CODER_MODEL)
        return {"ok": True, "path": str(p), "range":[start,end], "explanation": result.get("content", ""), "model": CODER_MODEL}
    except Exception as e:
        return {"ok": False, "error": f"coder failed: {type(e).__name__}: {e}"}


def generate_tests(path: str, focus: str = "") -> dict:
    p = _resolve(path)
    if not p.exists() or not p.is_file(): return {"ok": False, "error": f"file not found: {p}"}
    try:
        from config import CODER_ENABLED, CODER_MODEL
        from llm import chat_once
        if not CODER_ENABLED: return {"ok": False, "error": "coder model disabled"}
        code = p.read_text(encoding="utf-8", errors="replace")[:18000]
        prompt = f"Generate focused automated tests for this {_language(p)} file. Prefer the project's existing test framework. Focus: {focus or 'important public behavior and edge cases'}. Return ONLY the test source, no markdown fences.\n\nFILE:\n{code}"
        result = chat_once([{"role":"system","content":"You are a senior test engineer. Generate executable, realistic tests without inventing APIs."},{"role":"user","content":prompt}], model=CODER_MODEL)
        return {"ok": True, "source_file": str(p), "tests": result.get("content", "").strip(), "model": CODER_MODEL}
    except Exception as e:
        return {"ok": False, "error": f"coder failed: {type(e).__name__}: {e}"}


def analyze_errors(output: str, context: str = "", language: str = "") -> dict:
    text = (output or "").strip()
    if not text: return {"ok": False, "error": "output required"}
    # Deterministic first pass: pull common file/line and exception markers.
    import re
    locations = re.findall(r"(?:^|\s)([^\s:]+\.(?:py|js|ts|tsx|jsx|java|go|rs|c|cpp)):(\d+)(?::(\d+))?", text)
    errors = re.findall(r"(?:SyntaxError|TypeError|ValueError|NameError|ImportError|ModuleNotFoundError|ReferenceError|Error|FAIL|FAILED)[^\n]{0,300}", text, re.I)
    summary = {"locations": locations[:50], "markers": errors[:50]}
    try:
        from config import CODER_ENABLED, CODER_MODEL
        from llm import chat_once
        if CODER_ENABLED:
            result = chat_once([
                {"role":"system","content":"Analyze program/test errors. Separate observed evidence from hypotheses. Identify likely root cause, useful next inspection, and a minimal fix strategy."},
                {"role":"user","content":f"Language: {language}\nContext:\n{context[:6000]}\n\nOutput/errors:\n{text[:12000]}"},
            ], model=CODER_MODEL)
            summary["analysis"] = result.get("content", "")
            summary["model"] = CODER_MODEL
    except Exception as e:
        summary["analysis_error"] = f"{type(e).__name__}: {e}"
    return {"ok": True, **summary}


def apply_multi_patch(patches: list[dict], create_backups: bool = True) -> dict:
    if not isinstance(patches, list) or not patches: return {"ok": False, "error": "patches must be a non-empty array"}
    applied = []
    backups = []
    for i, item in enumerate(patches):
        if not isinstance(item, dict) or not all(k in item for k in ("path","old_text","new_text")):
            return {"ok": False, "error": f"patch {i} is missing path/old_text/new_text", "applied": applied}
        p = _resolve(str(item["path"]))
        if not p.exists() or not p.is_file(): return {"ok": False, "error": f"patch {i}: file not found: {p}", "applied": applied}
        text = p.read_text(encoding="utf-8")
        old = str(item["old_text"]); new = str(item["new_text"])
        if text.count(old) != 1: return {"ok": False, "error": f"patch {i}: expected exactly one match", "applied": applied}
        if create_backups:
            stamp = time.strftime("%Y%m%d_%H%M%S") + "_" + str(time.time_ns())[-6:]
            bdir = p.parent / ".craxxus_backups"
            bdir.mkdir(exist_ok=True)
            b = bdir / f"{stamp}_{p.name}.bak"
            b.write_bytes(p.read_bytes()); backups.append(str(b))
        p.write_text(text.replace(old, new, 1), encoding="utf-8")
        applied.append(str(p))
    return {"ok": True, "applied": applied, "backups": backups, "count": len(applied)}


TOOLS = {
    "code_format": {"fn": code_format, "schema": {"name":"code_format","description":"Format a code file or project using an installed formatter such as Black, Ruff, or Prettier. Use check=true to verify without changing files.","parameters":{"type":"object","properties":{"path":{"type":"string"},"check":{"type":"boolean"}},"required":["path"]}}},
    "code_lint": {"fn": code_lint, "schema": {"name":"code_lint","description":"Lint a code file or project using an installed linter such as Ruff, Flake8, or ESLint. Optionally apply safe linter fixes.","parameters":{"type":"object","properties":{"path":{"type":"string"},"fix":{"type":"boolean"}},"required":["path"]}}},
    "explain_code": {"fn": explain_code, "schema": {"name":"explain_code","description":"Ask the coding specialist to explain a selected code file/range accurately and identify important behavior or concerns.","parameters":{"type":"object","properties":{"path":{"type":"string"},"start_line":{"type":"integer"},"end_line":{"type":"integer"}},"required":["path"]}}},
    "generate_tests": {"fn": generate_tests, "schema": {"name":"generate_tests","description":"Use the coding specialist to generate focused executable tests for an existing source file.","parameters":{"type":"object","properties":{"path":{"type":"string"},"focus":{"type":"string"}},"required":["path"]}}},
    "analyze_errors": {"fn": analyze_errors, "schema": {"name":"analyze_errors","description":"Analyze test/build/runtime output, extract error locations, and optionally ask the coding specialist for root-cause analysis.","parameters":{"type":"object","properties":{"output":{"type":"string"},"context":{"type":"string"},"language":{"type":"string"}},"required":["output"]}}},
    "apply_multi_patch": {"fn": apply_multi_patch, "schema": {"name":"apply_multi_patch","description":"Apply several exact, unambiguous text patches across a project with optional backups. Refuses ambiguous matches.","parameters":{"type":"object","properties":{"patches":{"type":"array"},"create_backups":{"type":"boolean"}},"required":["patches"]}}},
}
