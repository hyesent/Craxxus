"""Text-to-speech using edge-tts (free, no API key)."""

import asyncio
import time
from pathlib import Path

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _out_dir() -> Path:
    d = FILES_DIR / "audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tts_speak(text: str, voice: str = "en-US-AriaNeural",
              name: str = "") -> dict:
    """Generate an audio file from text using edge-tts."""
    if not text or not text.strip():
        return {"ok": False, "error": "text required"}

    try:
        import edge_tts
    except ImportError:
        return {"ok": False, "error": "edge-tts not installed: pip install edge-tts"}

    fname = name or f"tts_{int(time.time())}.mp3"
    if not fname.endswith(".mp3"):
        fname += ".mp3"
    out = _out_dir() / fname

    try:
        async def run():
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(out))

        asyncio.run(run())
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {"ok": True, "path": str(out), "size": out.stat().st_size}


TOOLS = {
    "tts_speak": {
        "fn": tts_speak,
        "schema": {
            "name": "tts_speak",
            "description": (
                "Generate an MP3 audio file from text using Microsoft Edge TTS (free). "
                "Default voice is en-US-AriaNeural. "
                "Only use when the user asks to hear something or generate audio."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "voice": {"type": "string", "description": "Default en-US-AriaNeural."},
                    "name": {"type": "string"},
                },
                "required": ["text"],
            },
        },
    },
}