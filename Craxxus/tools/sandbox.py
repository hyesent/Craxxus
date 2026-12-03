"""Python execution tools: private eval + user-facing run."""

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from config import FILES_DIR, SANDBOX_DIR


VENV_DIR = SANDBOX_DIR / "venv"
VENV_PYTHON = VENV_DIR / "Scripts" / "python.exe"   # Windows
VENV_PYTHON_UNIX = VENV_DIR / "bin" / "python"      # posix

WORK_DIR = FILES_DIR / "scripts"
WORK_DIR.mkdir(parents=True, exist_ok=True)

EVAL_TIMEOUT = 5
RUN_TIMEOUT_DEFAULT = 60
RUN_TIMEOUT_MAX = 300


# ----------------------------------------------------------------- helpers

def _venv_python() -> Path | None:
    if VENV_PYTHON.exists():
        return VENV_PYTHON
    if VENV_PYTHON_UNIX.exists():
        return VENV_PYTHON_UNIX
    return None


def _clean_env() -> dict:
    """Environment with network-y things stripped (default)."""
    keep = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP",
            "USERPROFILE", "HOMEDRIVE", "HOMEPATH",
            "PYTHONIOENCODING", "PYTHONUTF8"}
    return {k: v for k, v in os.environ.items() if k in keep}


def _full_env() -> dict:
    return dict(os.environ)


def _run_python(code: str, timeout: int, network: bool,
                cwd: Path, python: Path) -> dict:
    """Execute code with the given interpreter. Returns stdout/stderr/returncode."""
    env = _full_env() if network else _clean_env()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    try:
        proc = subprocess.run(
            [str(python), "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(cwd),
            env=env,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"timeout after {timeout}s", "timeout": True}
    except FileNotFoundError:
        return {"ok": False, "error": f"python not found at {python}"}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


# ----------------------------------------------------------------- tools

def python_eval(code: str) -> dict:
    """
    Private reasoning: run a short Python snippet, return stdout to the model.
    Uses the system Python. Stdlib only. No files saved.
    """
    if not isinstance(code, str) or not code.strip():
        return {"ok": False, "error": "code must be a non-empty string"}

    if len(code) > 8000:
        return {"ok": False, "error": "code too long for python_eval (>8000 chars). Use python_run."}

    # eval runs in an ephemeral temp dir
    with tempfile.TemporaryDirectory(prefix="reach_eval_") as td:
        result = _run_python(
            code=code,
            timeout=EVAL_TIMEOUT,
            network=False,
            cwd=Path(td),
            python=Path(sys.executable),
        )

    if not result.get("ok") and "timeout" in result:
        return result
    if not result.get("ok"):
        # return the error so the model can learn from it
        return {
            "ok": False,
            "error": "script failed",
            "stdout": result.get("stdout", ""),
            "stderr": result.get("stderr", ""),
            "returncode": result.get("returncode"),
        }

    return {
        "ok": True,
        "stdout": result.get("stdout", ""),
        "stderr": result.get("stderr", ""),
    }


def python_run(code: str, purpose: str = "",
               network: bool = False,
               timeout: int = RUN_TIMEOUT_DEFAULT,
               stdin: str = "") -> dict:
    """
    User-facing: run a Python script that CREATES artifacts.
    Uses the sandbox venv (drawsvg, Pillow, matplotlib, numpy, requests).
    Files written to the run directory are preserved.
    """
    if not isinstance(code, str) or not code.strip():
        return {"ok": False, "error": "code must be a non-empty string"}

    if len(code) > 30000:
        return {"ok": False, "error": "code too long (>30000 chars)"}

    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        timeout = RUN_TIMEOUT_DEFAULT
    timeout = max(5, min(timeout, RUN_TIMEOUT_MAX))

    venv_py = _venv_python()
    if venv_py is None:
        return {
            "ok": False,
            "error": (
                "sandbox venv not found. Create it once with:\n"
                "  python -m venv $HOME\\.myai\\sandbox\\venv\n"
                "  & \"$HOME\\.myai\\sandbox\\venv\\Scripts\\pip.exe\" "
                "install drawsvg Pillow matplotlib numpy requests"
            ),
        }

    # each run gets its own dir under files/scripts/
    stamp = time.strftime("%Y%m%d_%H%M%S")
    short = uuid.uuid4().hex[:6]
    run_dir = WORK_DIR / f"{stamp}_{short}"
    run_dir.mkdir(parents=True, exist_ok=True)

    # also let the script write to ~/.myai/files/ directly
    # by exposing it via an env var the script can read
    env = _full_env() if network else _clean_env()
    env["CRAXXUS_FILES"] = str(FILES_DIR)
    env["CRAXXUS_RUN_DIR"] = str(run_dir)

    t0 = time.time()
    try:
        proc = subprocess.run(
            [str(venv_py), "-c", code],
            capture_output=True,
            input=stdin or None,
            text=True,
            timeout=timeout,
            cwd=str(run_dir),
            env=env,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"timeout after {timeout}s",
                "run_dir": str(run_dir)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}",
                "run_dir": str(run_dir)}

    elapsed = round(time.time() - t0, 2)

    # collect files created in the run dir
    created = []
    for p in run_dir.rglob("*"):
        if p.is_file():
            created.append({
                "path": str(p),
                "size": p.stat().st_size,
            })

    result = {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout[-4000:],
        "stderr": proc.stderr[-4000:],
        "elapsed": elapsed,
        "run_dir": str(run_dir),
        "files_created": created,
    }
    if purpose:
        result["purpose"] = purpose
    return result


# ----------------------------------------------------------------- schemas

TOOLS = {
    "python_eval": {
        "fn": python_eval,
        "schema": {
            "name": "python_eval",
            "description": (
                "Run a SHORT Python snippet to compute, parse, transform, or check something. "
                "Returns stdout to you as text. Stdlib only. No files saved. 5 second limit. "
                "Use for math, string manipulation, regex, datetime math, quick checks. "
                "Do NOT use this to create files for the user — use python_run for that."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Python source. Must print() what you want to see.",
                    },
                },
                "required": ["code"],
            },
        },
    },
    "python_run": {
        "fn": python_run,
        "schema": {
            "name": "python_run",
            "description": (
                "Run a Python script that CREATES a file or artifact for the user "
                "(image, chart, SVG, CSV, text file, generated data). "
                "Has drawsvg, Pillow, matplotlib, numpy, requests available. "
                "Runs in an isolated directory; any files the script writes there are "
                "preserved and their paths returned. 60s default, 300s max. "
                "Use ONLY when the user asks you to MAKE or GENERATE something. "
                "For calculations use python_eval instead."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Python source. Write files to relative paths "
                                       "(they'll be captured) or use env var CRAXXUS_FILES "
                                       "to write into the user's files dir.",
                    },
                    "purpose": {
                        "type": "string",
                        "description": "Short description, e.g. 'bar chart of monthly sales'.",
                    },
                    "network": {
                        "type": "boolean",
                        "description": "Allow network access. Default false. "
                                       "Set true ONLY if the script needs to download or call an API.",
                    },
                    "timeout": {
                        "type": "integer",
                        "description": f"Seconds, 5-{RUN_TIMEOUT_MAX}. Default {RUN_TIMEOUT_DEFAULT}.",
                    },
                    "stdin": {
                        "type": "string",
                        "description": "Optional standard input supplied to input().",
                    },
                },
                "required": ["code"],
            },
        },
    },
}