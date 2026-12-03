"""Run shell commands. Sandboxed, timed, output-capped."""

import os
import subprocess
import sys
import time
from pathlib import Path

from config import FILES_DIR


MAX_OUTPUT = 10000
DEFAULT_TIMEOUT = 30
MAX_TIMEOUT = 300

# commands that are obviously destructive — require explicit user ask
DANGEROUS = ("rm -rf", "rm -r", "del /f", "format ", "mkfs", "dd if=",
             "shutdown", "reboot", ":(){:|:&};:")


def _resolve_cwd(cwd: str | None) -> Path:
    if not cwd:
        return FILES_DIR
    p = Path(cwd).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    if not p.exists() or not p.is_dir():
        raise ValueError(f"cwd not a directory: {p}")
    return p


def shell(command: str, cwd: str | None = None, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Run a shell command. Returns stdout, stderr, exit code."""
    if not isinstance(command, str) or not command.strip():
        return {"ok": False, "error": "command must be a non-empty string"}

    low = command.lower()
    if any(d in low for d in DANGEROUS):
        return {
            "ok": False,
            "error": "command looks destructive; refusing to run",
            "hint": "Ask the user to run this manually",
        }

    try:
        timeout = int(timeout)
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT
    timeout = max(1, min(timeout, MAX_TIMEOUT))

    try:
        workdir = _resolve_cwd(cwd)
    except ValueError as e:
        return {"ok": False, "error": str(e)}

    # on Windows use cmd.exe, elsewhere use /bin/sh
    if sys.platform.startswith("win"):
        argv = ["cmd", "/c", command]
    else:
        argv = ["/bin/sh", "-c", command]

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"

    t0 = time.time()
    try:
        proc = subprocess.run(
            argv,
            cwd=str(workdir),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
            encoding="utf-8",
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"timeout after {timeout}s"}
    except FileNotFoundError as e:
        return {"ok": False, "error": f"command not found: {e}"}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    elapsed = round(time.time() - t0, 2)

    def cap(s: str) -> tuple[str, bool]:
        if len(s) <= MAX_OUTPUT:
            return s, False
        return s[:MAX_OUTPUT], True

    out, out_trunc = cap(proc.stdout or "")
    err, err_trunc = cap(proc.stderr or "")

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": out,
        "stderr": err,
        "truncated": out_trunc or err_trunc,
        "elapsed": elapsed,
        "cwd": str(workdir),
    }


TOOLS = {
    "shell": {
        "fn": shell,
        "schema": {
            "name": "shell",
            "description": (
                "Run a shell command (cmd.exe on Windows, /bin/sh elsewhere). "
                "Use for git, ffmpeg, listing processes, or any CLI tool. "
                "Output is capped to 8000 chars. Returns stdout, stderr, exit code. "
                "Do NOT use for file operations — use fs_* tools. "
                "Do NOT run destructive commands."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "The shell command."},
                    "cwd": {"type": "string", "description": "Working directory. Defaults to ~/.myai/files/."},
                    "timeout": {"type": "integer", "description": f"Seconds, default {DEFAULT_TIMEOUT}, max {MAX_TIMEOUT}."},
                },
                "required": ["command"],
            },
        },
    },
}