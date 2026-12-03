"""Ollama client — streaming chat + tool calling."""

import json
from typing import Iterator

import httpx

from config import MODEL, OLLAMA_HOST


def wrap_tool_schemas(schemas: list[dict]) -> list[dict]:
    """
    Convert flat OpenAI-style schemas:
        {"name": ..., "description": ..., "parameters": {...}}
    into Ollama's expected format:
        {"type": "function", "function": {"name": ..., ...}}
    """
    return [{"type": "function", "function": s} for s in schemas]


def chat_stream(messages: list[dict], tools: list[dict] | None = None, model: str | None = None) -> Iterator[dict]:
    """
    Stream a chat completion from Ollama.

    `tools` must already be in Ollama format (use wrap_tool_schemas).

    Yields dicts of shape:
      {"type": "text",  "text": "..."}
      {"type": "tool",  "name": "...", "args": {...}}
      {"type": "done",  "message": {...}}
    """
    payload = {
        "model": model or MODEL,
        "messages": messages,
        "stream": True,
        "options": {"temperature": 0.3},
    }
    if tools:
        payload["tools"] = tools

    collected_text: list[str] = []
    collected_tools: list[dict] = []

    with httpx.stream(
        "POST",
        f"{OLLAMA_HOST}/api/chat",
        json=payload,
        timeout=None,
    ) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError:
                continue

            # surface errors from Ollama directly
            if "error" in chunk:
                yield {"type": "text", "text": f"[ollama error] {chunk['error']}"}
                continue

            msg = chunk.get("message") or {}
            content = msg.get("content") or ""
            if content:
                collected_text.append(content)
                yield {"type": "text", "text": content}

            for tc in (msg.get("tool_calls") or []):
                fn = tc.get("function") or {}
                name = fn.get("name")
                args = fn.get("arguments")
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {"_raw": args}
                if name:
                    entry = {"name": name, "args": args or {}}
                    collected_tools.append(entry)
                    yield {"type": "tool", "name": name, "args": args or {}}

            if chunk.get("done"):
                final: dict = {
                    "role": "assistant",
                    "content": "".join(collected_text),
                }
                # Ollama expects tool_calls echoed back in this exact shape
                if collected_tools:
                    final["tool_calls"] = [
                        {
                            "function": {
                                "name": t["name"],
                                "arguments": t["args"],
                            }
                        }
                        for t in collected_tools
                    ]
                yield {"type": "done", "message": final}
                return

def chat_once(messages: list[dict], tools: list[dict] | None = None,
              model: str | None = None) -> dict:
    """Non-streaming Ollama chat helper used by specialist tools."""
    payload = {
        "model": model or MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0.3},
    }
    if tools:
        payload["tools"] = tools
    with httpx.Client(timeout=None) as client:
        r = client.post(f"{OLLAMA_HOST}/api/chat", json=payload)
        r.raise_for_status()
        data = r.json()
    msg = data.get("message") or {}
    return {
        "role": msg.get("role", "assistant"),
        "content": msg.get("content") or "",
        "tool_calls": msg.get("tool_calls") or [],
    }
