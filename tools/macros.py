"""Plan and macro tools. A macro is a saved plan."""

import json
import time
import uuid
from pathlib import Path

from config import ROOT


MACROS_PATH = ROOT / "macros.json"


def _load() -> dict:
    if not MACROS_PATH.exists():
        return {}
    try:
        return json.loads(MACROS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(data: dict) -> None:
    MACROS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


# ----------------------------------------------------------------- plan

def make_plan(steps: list, goal: str = "") -> dict:
    """
    Declare a plan as a list of steps. Each step is:
      {"tool": "<tool_name>", "args": {...}, "why": "short reason"}
    The plan is returned to you (the model) so you can execute it.
    """
    if not isinstance(steps, list) or not steps:
        return {"ok": False, "error": "steps must be a non-empty list"}

    normalized = []
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            return {"ok": False, "error": f"step {i} is not an object"}
        tool = s.get("tool")
        args = s.get("args") or {}
        why = s.get("why", "")
        if not tool:
            return {"ok": False, "error": f"step {i} missing 'tool'"}
        if not isinstance(args, dict):
            return {"ok": False, "error": f"step {i} 'args' must be an object"}
        normalized.append({"tool": tool, "args": args, "why": why})

    return {
        "ok": True,
        "goal": goal,
        "steps": normalized,
        "count": len(normalized),
        "note": "Execute these steps one at a time, in order. After each step, check the result before continuing.",
    }


# ----------------------------------------------------------------- macros

def save_macro(name: str, steps: list, description: str = "") -> dict:
    """Save a named macro (a reusable plan)."""
    if not name or not isinstance(name, str):
        return {"ok": False, "error": "name must be a non-empty string"}
    if not isinstance(steps, list) or not steps:
        return {"ok": False, "error": "steps must be a non-empty list"}

    clean_name = "".join(c for c in name if c.isalnum() or c in "-_")[:64]
    if not clean_name:
        return {"ok": False, "error": "name has no valid characters"}

    macros = _load()
    macros[clean_name] = {
        "id": uuid.uuid4().hex[:8],
        "description": description,
        "steps": steps,
        "created_at": time.time(),
        "runs": macros.get(clean_name, {}).get("runs", 0),
    }
    _save(macros)
    return {"ok": True, "name": clean_name, "steps": len(steps)}


def list_macros() -> dict:
    """List all saved macros."""
    macros = _load()
    items = []
    for name, m in macros.items():
        items.append({
            "name": name,
            "description": m.get("description", ""),
            "steps": len(m.get("steps", [])),
            "runs": m.get("runs", 0),
        })
    return {"ok": True, "count": len(items), "macros": items}


def get_macro(name: str) -> dict:
    """Fetch a macro's steps so you can execute them."""
    macros = _load()
    m = macros.get(name)
    if not m:
        return {"ok": False, "error": f"no macro named {name!r}",
                "available": sorted(macros.keys())}
    return {
        "ok": True,
        "name": name,
        "description": m.get("description", ""),
        "steps": m.get("steps", []),
        "note": "Execute the steps one at a time, in order.",
    }


def delete_macro(name: str) -> dict:
    """Delete a macro by name."""
    macros = _load()
    if name not in macros:
        return {"ok": False, "error": f"no macro named {name!r}"}
    del macros[name]
    _save(macros)
    return {"ok": True, "deleted": name}


# ----------------------------------------------------------------- schemas

TOOLS = {
    "make_plan": {
        "fn": make_plan,
        "schema": {
            "name": "make_plan",
            "description": (
                "Declare a plan BEFORE executing a multi-step task. "
                "Use when a request needs 3 or more tool calls, or when "
                "you need to think step by step. Each step is "
                "{'tool': name, 'args': {...}, 'why': 'short reason'}. "
                "After making the plan, execute the steps one at a time."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "goal": {"type": "string", "description": "One-sentence goal."},
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "tool": {"type": "string"},
                                "args": {"type": "object"},
                                "why": {"type": "string"},
                            },
                            "required": ["tool"],
                        },
                    },
                },
                "required": ["steps"],
            },
        },
    },
    "save_macro": {
        "fn": save_macro,
        "schema": {
            "name": "save_macro",
            "description": (
                "Save a reusable named sequence of tool calls. "
                "Use ONLY when the user explicitly asks to save a macro or "
                "reuse a sequence later."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "description": {"type": "string"},
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "tool": {"type": "string"},
                                "args": {"type": "object"},
                                "why": {"type": "string"},
                            },
                            "required": ["tool"],
                        },
                    },
                },
                "required": ["name", "steps"],
            },
        },
    },
    "list_macros": {
        "fn": list_macros,
        "schema": {
            "name": "list_macros",
            "description": "List all saved macros.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "get_macro": {
        "fn": get_macro,
        "schema": {
            "name": "get_macro",
            "description": (
                "Fetch a saved macro's steps so you can run them. "
                "Use when the user says 'run the X macro' or 'do the X routine'."
            ),
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    "delete_macro": {
        "fn": delete_macro,
        "schema": {
            "name": "delete_macro",
            "description": "Delete a saved macro.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
}