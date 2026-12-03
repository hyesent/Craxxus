"""Read and write .ics calendar files (no OAuth needed)."""

from datetime import datetime, timedelta
from pathlib import Path
import uuid

from config import FILES_DIR


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _fmt_dt(dt: datetime) -> str:
    # Preserve timezone information when supplied; otherwise emit a floating local time.
    if dt.tzinfo is not None:
        return dt.strftime("%Y%m%dT%H%M%S%z")
    return dt.strftime("%Y%m%dT%H%M%S")


def _ics_text(value: str) -> str:
    """Escape TEXT values for RFC 5545 and prevent raw newlines."""
    return (str(value or "")
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\r\n", "\\n")
            .replace("\r", "\\n")
            .replace("\n", "\\n"))


def calendar_add(ics_path: str, title: str, start: str, end: str = "",
                 location: str = "", description: str = "") -> dict:
    """Add an event to an .ics file. `start`/`end` are ISO-ish: '2026-10-05 14:00'."""
    p = _resolve(ics_path)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Craxxus//EN\r\n",
            encoding="utf-8",
        )

    try:
        dt_start = datetime.fromisoformat(start)
        dt_end = datetime.fromisoformat(end) if end else dt_start + timedelta(hours=1)
    except Exception as e:
        return {"ok": False, "error": f"bad datetime: {e}"}

    uid = f"{uuid.uuid4().hex}@craxxus"
    event = (
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"SUMMARY:{_ics_text(title)}\r\n"
        f"DTSTART:{_fmt_dt(dt_start)}\r\n"
        f"DTEND:{_fmt_dt(dt_end)}\r\n"
        f"LOCATION:{_ics_text(location)}\r\n"
        f"DESCRIPTION:{_ics_text(description)}\r\n"
        "END:VEVENT\r\n"
    )

    text = p.read_text(encoding="utf-8")
    if text.endswith("END:VCALENDAR\r\n"):
        text = text[:-len("END:VCALENDAR\r\n")]
    text += event + "END:VCALENDAR\r\n"

    try:
        p.write_text(text, encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": f"write failed: {e}"}

    return {"ok": True, "path": str(p), "uid": uid, "start": dt_start.isoformat()}


def calendar_list(ics_path: str) -> dict:
    """List events in an .ics file."""
    p = _resolve(ics_path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    try:
        text = p.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    events = []
    current = {}
    for line in text.splitlines():
        line = line.strip()
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT":
            if current:
                events.append(current)
            current = {}
        elif ":" in line:
            k, v = line.split(":", 1)
            current[k] = v

    return {"ok": True, "path": str(p), "count": len(events), "events": events}


TOOLS = {
    "calendar_add": {
        "fn": calendar_add,
        "schema": {
            "name": "calendar_add",
            "description": (
                "Add an event to an .ics calendar file. "
                "Start/end are strings like '2026-10-05 14:00'. "
                "Creates the .ics file if it doesn't exist."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "ics_path": {"type": "string", "description": "Path to .ics file."},
                    "title": {"type": "string"},
                    "start": {"type": "string"},
                    "end": {"type": "string", "description": "Optional. Defaults to start + 1 hour."},
                    "location": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["ics_path", "title", "start"],
            },
        },
    },
    "calendar_list": {
        "fn": calendar_list,
        "schema": {
            "name": "calendar_list",
            "description": "List events in an .ics file.",
            "parameters": {
                "type": "object",
                "properties": {"ics_path": {"type": "string"}},
                "required": ["ics_path"],
            },
        },
    },
}