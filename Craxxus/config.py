"""Central config — paths, model, limits, features."""

import json
import os
from pathlib import Path

# ============================================================
# runtime root
# ============================================================

ROOT = Path(os.environ.get("CRAXXUS_HOME", Path.home() / ".myai"))

CHATS_DIR      = ROOT / "chats"
CACHE_DIR      = ROOT / "cache"
FILES_DIR      = ROOT / "files"
UPLOADS_DIR    = FILES_DIR / "uploads"
SANDBOX_DIR    = ROOT / "sandbox"
INDEX_DIR      = ROOT / "index"
MEMORY_DIR     = ROOT / "memory"
BACKUPS_DIR    = ROOT / "backups"
RUNS_DIR       = ROOT / "runs"
PLANS_DIR      = ROOT / "plans"
RESEARCH_DIR   = ROOT / "research"
TRASH_DIR      = ROOT / "trash"

for d in (CHATS_DIR, CACHE_DIR, FILES_DIR, UPLOADS_DIR,
          SANDBOX_DIR, INDEX_DIR, MEMORY_DIR, BACKUPS_DIR, RUNS_DIR, PLANS_DIR,
          RESEARCH_DIR, TRASH_DIR):
    d.mkdir(parents=True, exist_ok=True)

# top-level file paths (not settings)
SETTINGS_FILE     = ROOT / "settings.json"
PERSONA_FILE      = ROOT / "persona.md"
FACTS_FILE        = ROOT / "facts.json"
SCHEDULES_FILE    = ROOT / "schedules.json"
WATCHES_FILE      = ROOT / "watches.json"
CURRENT_CHAT_FILE = ROOT / "current_chat.txt"

# ============================================================
# defaults (overridable via ~/.myai/settings.json)
# ============================================================

DEFAULTS = {
    # ---- models ----
    # MODEL        → chat, greetings, titles, quick replies
    # AGENT_MODEL  → tool calling, planning, agentic turns
    # CODER_MODEL  → code generation via delegate_code
    "MODEL":       "qwen2.5:1.5b",
    "AGENT_MODEL": "refinedneuro/refinedtoolcallv5-3b",
    "CODER_MODEL": "qwen2.5-coder:1.5b",
    "CODER_ENABLED": True,

    "OLLAMA_HOST": "http://localhost:11434",

    # agent limits
    "MAX_HISTORY_TURNS": 12,
    "MAX_TOOL_STEPS": 8,
    "MAX_TOOL_RESULT": 4000,
    "MAX_FILE_READ": 6000,

    # routing
    "SMART_ROUTING": True,
    "ROUTER_HISTORY_TURNS": 2,
    "ROUTER_LOG": True,
    "ROUTER_UNDER_ROUTE_RETRY": True,
    "ROUTER_HEURISTIC_FIRST": True,

    # memory
    "AUTO_RECALL": True,
    "RECALL_K": 3,
    "RECALL_MIN_SCORE": 0.40,
    "INDEX_TURNS": False,
    "MEMORY_CATEGORIES": True,
    "MEMORY_MAX_SNIPPET": 360,
    "MEMORY_MAX_INJECTION_CHARS": 1800,
    "MEMORY_MAX_PER_CATEGORY": 2,
    "SEMANTIC_RECALL": False,  # optional; never download/warm an embedding model on hot path
    "MEMORY_DEEP_SEARCH": True,
    "MEMORY_SEARCH_CACHE_TTL": 20.0,
    "MEMORY_PROGRESS": True,
    "ADAPTIVE_EFFORT": True,
    "VERIFY_AGENT_RESULTS": True,

    # titles
    "AUTO_TITLE": True,
    "AUTO_TITLE_MAX_WORDS": 6,

    # uploads
    "MAX_UPLOAD_BYTES": 100 * 1024 * 1024,
    "UPLOAD_ALLOWED_EXTS": None,
    "UPLOAD_DEDUP": False,

    # runs
    "CAPTURE_RUNS": True,
    "RUN_RETENTION_DAYS": 0,

    # artifacts / research
    "TRACK_ARTIFACTS": True,
    "TRACK_RESEARCH": True,

    # trash
    "TRASH_RETENTION_DAYS": 7,

    # backup
    "BACKUP_FORMATS": ["json", "zip"],
    "BACKUP_WARN_OVER_MB": 100,

    # ui
    "UI_HOST": "127.0.0.1",
    "UI_PORT": 8765,
    "UI_TITLE": "Craxxus",
    # weather/dashboard
    "WEATHER_LOCATION": "Lagos",

    # persona / identity
    "AGENT_NAME": "Craxxus",
    "OWNER_NAME": "Hyesent",
}


def _load_settings() -> dict:
    if not SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


_user = _load_settings()
_cfg = {**DEFAULTS, **_user}

# env overrides (highest priority — useful for testing)
_cfg["MODEL"]       = os.environ.get("CRAXXUS_MODEL", _cfg["MODEL"])
_cfg["AGENT_MODEL"] = os.environ.get("CRAXXUS_AGENT_MODEL", _cfg["AGENT_MODEL"])
_cfg["WEATHER_LOCATION"] = os.environ.get("CRAXXUS_WEATHER_LOCATION", _cfg["WEATHER_LOCATION"])
_cfg["CODER_MODEL"] = os.environ.get("CRAXXUS_CODER_MODEL", _cfg["CODER_MODEL"])
_cfg["OLLAMA_HOST"] = os.environ.get("OLLAMA_HOST", _cfg["OLLAMA_HOST"])

for _k, _v in _cfg.items():
    globals()[_k] = _v

# backup excludes
BACKUP_EXCLUDE = (
    "sandbox/venv",
    "sandbox/run",
    "cache",
    "__pycache__",
    ".cache",
)