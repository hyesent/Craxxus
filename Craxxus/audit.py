"""Audit — a code review pass on generated code before it's applied."""

import json
import re
import time

from config import AGENT_MODEL, MODEL
from llm import chat_once
from prompts import AUDIT_PROMPT


def _extract_json(text: str) -> dict | None:
    if not text:
        return None
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        pass
    depth = 0
    start = -1
    for i, ch in enumerate(text):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    return json.loads(text[start:i + 1])
                except Exception:
                    start = -1
    return None


def audit_code(task: str, code: str, model: str | None = None) -> dict:
    """
    Ask the agent model: does this code solve the task?
    Returns {"ok", "verdict": "pass"|"fail", "issues": [...], "reason": str}.
    """
    if not task or not code:
        return {"ok": False, "error": "task and code required"}

    t0 = time.time()
    active_model = model or AGENT_MODEL or MODEL

    user_block = f"TASK:\n{task.strip()[:1500]}\n\nCODE:\n{code[:4000]}"

    messages = [
        {"role": "system", "content": AUDIT_PROMPT},
        {"role": "user", "content": user_block},
    ]

    try:
        result = chat_once(messages, tools=None, model=active_model)
    except Exception as e:
        return {"ok": False,
                "error": f"audit call failed: {type(e).__name__}: {e}",
                "verdict": "unknown"}

    raw = (result.get("content") or "").strip()
    parsed = _extract_json(raw)

    if not parsed:
        # An unparseable audit is not evidence of correctness.
        return {
            "ok": False,
            "verdict": "unknown",
            "issues": ["Audit output was not valid JSON and could not be verified."],
            "reason": "audit output unparseable; verification required",
            "raw": raw[:300],
            "elapsed": round(time.time() - t0, 2),
        }

    verdict = str(parsed.get("verdict", "")).lower()
    if verdict not in ("pass", "fail"):
        verdict = "unknown"

    issues = parsed.get("issues") or []
    if not isinstance(issues, list):
        issues = [str(issues)]

    return {
        "ok": True,
        "verdict": verdict,
        "issues": [str(x)[:300] for x in issues][:10],
        "reason": str(parsed.get("reason", ""))[:300],
        "elapsed": round(time.time() - t0, 2),
    }