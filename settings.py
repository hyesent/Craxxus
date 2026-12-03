"""
User settings — persisted to ~/.myai/settings.json.

config.py loads this file at import time and merges it over defaults.
This module gives the UI read/write access without importing config
(mutation here changes the file, not the loaded module — a restart is
required for changes to take effect, which is fine).
"""

import json
from pathlib import Path

from config import DEFAULTS, SETTINGS_FILE


# ============================================================
# editable keys (with type hints for the UI)
# ============================================================

EDITABLE = {
    "MODEL":                 {"type": "string"},
    "OLLAMA_HOST":           {"type": "string"},
    "SMART_ROUTING":         {"type": "bool"},
    "ROUTER_HISTORY_TURNS":  {"type": "int", "min": 0, "max": 10},
    "ROUTER_LOG":            {"type": "bool"},
    "ROUTER_UNDER_ROUTE_RETRY": {"type": "bool"},
    "MAX_HISTORY_TURNS":     {"type": "int", "min": 2, "max": 50},
    "MAX_TOOL_STEPS":        {"type": "int", "min": 1, "max": 30},
    "MAX_TOOL_RESULT":       {"type": "int", "min": 500, "max": 50000},
    "MAX_FILE_READ":         {"type": "int", "min": 500, "max": 50000},
    "AUTO_RECALL":           {"type": "bool"},
    "INDEX_TURNS":           {"type": "bool"},
    "AUTO_TITLE":            {"type": "bool"},
    "MAX_UPLOAD_BYTES":      {"type": "int", "min": 1048576, "max": 1073741824},
    "CAPTURE_RUNS":          {"type": "bool"},
    "RUN_RETENTION_DAYS":    {"type": "int", "min": 0, "max": 3650},
    "TRACK_ARTIFACTS":       {"type": "bool"},
    "TRACK_RESEARCH":        {"type": "bool"},
    "BACKUP_WARN_OVER_MB":   {"type": "int", "min": 1, "max": 5000},
    "UI_PORT":               {"type": "int", "min": 1024, "max": 65535},
    "AGENT_NAME":            {"type": "string"},
}


# ============================================================
# storage
# ============================================================

def _load_raw() -> dict:
    if not SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_raw(data: dict) -> None:
    SETTINGS_FILE.write_text(
        json.dumps(data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


# ============================================================
# validation
# ============================================================

def _validate(key: str, value):
    spec = EDITABLE.get(key)
    if not spec:
        raise ValueError(f"unknown or non-editable key: {key}")

    t = spec["type"]
    if t == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ("true", "1", "yes", "on")
        return bool(value)

    if t == "int":
        try:
            v = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be an integer")
        if "min" in spec and v < spec["min"]:
            raise ValueError(f"{key} must be >= {spec['min']}")
        if "max" in spec and v > spec["max"]:
            raise ValueError(f"{key} must be <= {spec['max']}")
        return v

    if t == "string":
        return str(value)

    return value


# ============================================================
# public API
# ============================================================

def get_all() -> dict:
    """Return current effective values (defaults + overrides)."""
    user = _load_raw()
    return {
        "effective": {**DEFAULTS, **user},
        "overrides": user,
        "editable": EDITABLE,
    }


def update(patch: dict) -> dict:
    """Validate and write a partial update."""
    if not isinstance(patch, dict):
        return {"ok": False, "error": "patch must be an object"}

    current = _load_raw()
    errors: dict[str, str] = {}
    validated: dict = {}

    # Validate the entire patch before writing anything so a failed patch is atomic.
    for k, v in patch.items():
        try:
            validated[k] = _validate(k, v)
        except ValueError as e:
            errors[k] = str(e)

    if errors:
        return {"ok": False, "errors": errors, "applied": {}}

    current.update(validated)
    _save_raw(current)
    return {"ok": True, "applied": validated}


def reset(key: str | None = None) -> dict:
    """Reset one key or all overrides."""
    if key is None:
        if SETTINGS_FILE.exists():
            try:
                SETTINGS_FILE.unlink()
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": True, "reset": "all"}

    current = _load_raw()
    if key in current:
        del current[key]
        _save_raw(current)
    return {"ok": True, "reset": key}