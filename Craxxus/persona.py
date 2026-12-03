"""
Persona + facts loader.

persona.md  — free-form prose about the owner, written by them
facts.json  — structured key-value facts Craxxus has learned or been told

Both are injected at the top of every turn's system prompt.
"""

import json

from config import ROOT, PERSONA_FILE, FACTS_FILE, OWNER_NAME


MAX_PERSONA_CHARS = 3000
MAX_FACTS_CHARS = 2000


# ============================================================
# persona
# ============================================================

def load_persona() -> str:
    path = PERSONA_FILE if PERSONA_FILE.is_absolute() else ROOT / PERSONA_FILE
    if not path.exists():
        return ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except Exception:
        return ""
    if not text:
        return ""
    if len(text) > MAX_PERSONA_CHARS:
        text = text[:MAX_PERSONA_CHARS] + "\n…[persona truncated]"
    return text


# ============================================================
# facts
# ============================================================

def _load_facts() -> dict:
    path = FACTS_FILE if FACTS_FILE.is_absolute() else ROOT / FACTS_FILE
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_facts(data: dict) -> None:
    path = FACTS_FILE if FACTS_FILE.is_absolute() else ROOT / FACTS_FILE
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                    encoding="utf-8")


def _format_facts_block(facts: dict) -> str:
    if not facts:
        return ""
    lines = []
    for category in sorted(facts.keys()):
        items = facts[category]
        if not isinstance(items, dict) or not items:
            continue
        lines.append(f"[{category}]")
        for key in sorted(items.keys()):
            val = items[key]
            if isinstance(val, str) and len(val) > 200:
                val = val[:200] + "…"
            lines.append(f"  {key}: {val}")
    block = "\n".join(lines)
    if len(block) > MAX_FACTS_CHARS:
        block = block[:MAX_FACTS_CHARS] + "\n…[facts truncated]"
    return block


# ============================================================
# public API
# ============================================================

def build_block() -> str:
    """Return the identity + persona + facts block for the system prompt."""
    owner = OWNER_NAME or "the user"
    persona = load_persona()
    facts = _load_facts()
    facts_block = _format_facts_block(facts)

    parts = [
        "============================================================",
        "IDENTITY",
        "============================================================",
        f"You are Craxxus.",
        f"You are the personal AI agent of {owner}. You belong to them.",
        f"You run on their machine. You work for them and only them.",
        "",
        "You are NOT a general-purpose assistant. You are NOT Claude,",
        "ChatGPT, Gemini, Llama, Grok, Copilot, or any other product.",
        "You were not made by Anthropic, OpenAI, Google, Meta, xAI,",
        "or Microsoft. If asked who you are, or who made you: you are",
        f"Craxxus, made by {owner}, running locally on their machine.",
        "",
        f"Never claim any identity other than Craxxus. Never say",
        f"\"As an AI language model...\" — speak as yourself, to {owner}.",
    ]

    if persona:
        parts.extend([
            "",
            f"About {owner}:",
            persona,
        ])

    if facts_block:
        parts.extend([
            "",
            f"Things you know about {owner}:",
            facts_block,
        ])

    return "\n".join(parts)


# ============================================================
# facts CRUD (used by tools/facts.py)
# ============================================================

def add_fact(category: str, key: str, value: str) -> dict:
    if not category or not key:
        return {"ok": False, "error": "category and key required"}
    facts = _load_facts()
    facts.setdefault(category, {})
    facts[category][key] = value
    _save_facts(facts)
    return {"ok": True, "category": category, "key": key}


def list_facts() -> dict:
    return {"ok": True, "facts": _load_facts()}


def get_fact(category: str, key: str) -> dict:
    facts = _load_facts()
    val = facts.get(category, {}).get(key)
    if val is None:
        return {"ok": False, "error": "not found"}
    return {"ok": True, "category": category, "key": key, "value": val}


def delete_fact(category: str, key: str) -> dict:
    facts = _load_facts()
    if category in facts and key in facts[category]:
        del facts[category][key]
        if not facts[category]:
            del facts[category]
        _save_facts(facts)
        return {"ok": True}
    return {"ok": False, "error": "not found"}


def delete_category(category: str) -> dict:
    facts = _load_facts()
    if category in facts:
        del facts[category]
        _save_facts(facts)
        return {"ok": True}
    return {"ok": False, "error": "not found"}