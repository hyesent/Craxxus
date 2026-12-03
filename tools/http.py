"""Raw HTTP requests — beyond what web_fetch provides."""

import json as jsonlib

from config import FILES_DIR


MAX_BODY = 8000
DEFAULT_TIMEOUT = 20


def http_request(url: str, method: str = "GET",
                 headers: dict | None = None,
                 body: str = "",
                 json_body: dict | None = None,
                 timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Make an HTTP request and return status, headers, and body."""
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "url must start with http:// or https://"}

    try:
        import httpx
    except ImportError:
        return {"ok": False, "error": "httpx not installed"}

    method = method.upper()
    try:
        kwargs = {
            "method": method,
            "url": url,
            "headers": headers or {},
            "timeout": max(1, min(int(timeout), 120)),
        }
        if json_body is not None:
            kwargs["json"] = json_body
        elif body:
            kwargs["content"] = body.encode("utf-8")

        with httpx.Client(follow_redirects=True) as client:
            r = client.request(**kwargs)

        text = r.text[:MAX_BODY]
        truncated = len(r.text) > MAX_BODY

        return {
            "ok": True,
            "status": r.status_code,
            "headers": dict(r.headers),
            "truncated": truncated,
            "body": text,
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "http_request": {
        "fn": http_request,
        "schema": {
            "name": "http_request",
            "description": (
                "Make a raw HTTP request (GET/POST/PUT/DELETE/PATCH). "
                "Use when you need headers, auth, or a request body — things web_fetch doesn't do. "
                "For simple page reading, use web_fetch instead. "
                "For searching, use web_search."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string"},
                    "method": {"type": "string", "description": "Default GET."},
                    "headers": {"type": "object", "description": "Optional header dict."},
                    "body": {"type": "string", "description": "Raw body."},
                    "json_body": {"type": "object", "description": "JSON body (mutually exclusive with body)."},
                    "timeout": {"type": "integer", "description": "Default 20s."},
                },
                "required": ["url"],
            },
        },
    },
}