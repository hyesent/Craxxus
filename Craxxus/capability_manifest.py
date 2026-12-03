"""Human-readable capability contract loaded by Craxxus prompts and planners."""
from pathlib import Path

MANIFEST_PATH = Path(__file__).with_name("CAPABILITY_MANIFEST.md")


def load_manifest() -> str:
    try:
        return MANIFEST_PATH.read_text(encoding="utf-8")
    except Exception:
        return ""


CAPABILITY_MANIFEST = load_manifest()
