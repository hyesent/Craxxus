"""System tools: clipboard, notifications, machine stats."""


def clipboard_read() -> dict:
    """Read the current clipboard text."""
    try:
        import pyperclip
    except ImportError:
        return {"ok": False, "error": "pyperclip not installed: pip install pyperclip"}
    try:
        text = pyperclip.paste()
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "length": len(text or ""), "content": text or ""}


def clipboard_write(text: str) -> dict:
    """Copy text to the clipboard."""
    try:
        import pyperclip
    except ImportError:
        return {"ok": False, "error": "pyperclip not installed"}
    try:
        pyperclip.copy(str(text))
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "length": len(str(text))}


def notify(title: str, message: str = "") -> dict:
    """Show a desktop notification."""
    try:
        from plyer import notification
    except ImportError:
        return {"ok": False, "error": "plyer not installed: pip install plyer"}
    try:
        notification.notify(
            title=str(title)[:64] or "Craxxus",
            message=str(message)[:256],
            app_name="Craxxus",
            timeout=5,
        )
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "title": title}


def system_stats() -> dict:
    """Return CPU, memory, disk, and battery stats for the machine."""
    try:
        import psutil
    except ImportError:
        return {"ok": False, "error": "psutil not installed: pip install psutil"}

    try:
        vm = psutil.virtual_memory()
        du = psutil.disk_usage("/")
        out = {
            "ok": True,
            "cpu_percent": psutil.cpu_percent(interval=0.3),
            "cpu_cores": psutil.cpu_count(logical=True),
            "memory_total_gb": round(vm.total / 1e9, 2),
            "memory_used_gb": round(vm.used / 1e9, 2),
            "memory_percent": vm.percent,
            "disk_total_gb": round(du.total / 1e9, 2),
            "disk_used_gb": round(du.used / 1e9, 2),
            "disk_percent": du.percent,
        }
        try:
            batt = psutil.sensors_battery()
            if batt:
                out["battery_percent"] = round(batt.percent, 1)
                out["battery_plugged"] = bool(batt.power_plugged)
        except Exception:
            pass
        return out
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "clipboard_read": {
        "fn": clipboard_read,
        "schema": {
            "name": "clipboard_read",
            "description": "Read the current text on the user's clipboard.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "clipboard_write": {
        "fn": clipboard_write,
        "schema": {
            "name": "clipboard_write",
            "description": "Copy text to the user's clipboard.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
    "notify": {
        "fn": notify,
        "schema": {
            "name": "notify",
            "description": "Show a desktop notification to the user.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "message": {"type": "string"},
                },
                "required": ["title"],
            },
        },
    },
    "system_stats": {
        "fn": system_stats,
        "schema": {
            "name": "system_stats",
            "description": (
                "Get machine stats: CPU %, memory, disk, battery. "
                "Use when the user asks how their computer is doing."
            ),
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
}