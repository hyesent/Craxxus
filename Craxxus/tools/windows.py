"""List and interact with OS windows (Windows only)."""

def window_list() -> dict:
    """List open windows."""
    try:
        import pygetwindow as gw
    except ImportError:
        return {"ok": False, "error": "pygetwindow not installed: pip install pygetwindow"}

    try:
        titles = [t for t in gw.getAllTitles() if t.strip()]
        return {"ok": True, "count": len(titles), "windows": titles}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def window_focus(title_substring: str) -> dict:
    """Bring a window to front by partial title match."""
    try:
        import pygetwindow as gw
    except ImportError:
        return {"ok": False, "error": "pygetwindow not installed"}

    try:
        matches = gw.getWindowsWithTitle(title_substring)
        if not matches:
            return {"ok": False, "error": "no window matched"}
        w = matches[0]
        try:
            w.activate()
        except Exception:
            w.minimize()
            w.restore()
        return {"ok": True, "focused": w.title}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def gui_click(x: int, y: int) -> dict:
    """Click at screen coordinates."""
    try:
        import pyautogui
    except ImportError:
        return {"ok": False, "error": "pyautogui not installed: pip install pyautogui"}

    try:
        pyautogui.click(x, y)
        return {"ok": True, "clicked": (x, y)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def gui_type(text: str) -> dict:
    """Type text into the focused window."""
    try:
        import pyautogui
    except ImportError:
        return {"ok": False, "error": "pyautogui not installed"}

    try:
        pyautogui.typewrite(text, interval=0.02)
        return {"ok": True, "typed": len(text)}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "window_list": {
        "fn": window_list,
        "schema": {
            "name": "window_list",
            "description": "List open window titles.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "window_focus": {
        "fn": window_focus,
        "schema": {
            "name": "window_focus",
            "description": "Bring a window to front by partial title.",
            "parameters": {
                "type": "object",
                "properties": {"title_substring": {"type": "string"}},
                "required": ["title_substring"],
            },
        },
    },
    "gui_click": {
        "fn": gui_click,
        "schema": {
            "name": "gui_click",
            "description": "Click at screen coordinates. Only use when the user explicitly asks to control the GUI.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "integer"},
                    "y": {"type": "integer"},
                },
                "required": ["x", "y"],
            },
        },
    },
    "gui_type": {
        "fn": gui_type,
        "schema": {
            "name": "gui_type",
            "description": "Type text into the currently focused window.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        },
    },
}