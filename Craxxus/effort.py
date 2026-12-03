"""Adaptive effort policy for Craxxus.

Chooses how much work to spend without changing the installed model stack.
The policy is deterministic and cheap; deeper work is earned by ambiguity,
complexity, or verification needs rather than requested blindly.
"""
from __future__ import annotations
import re


def choose(message: str, *, mode: str = "general", has_attachments: bool = False,
           memory_signal: bool = False) -> dict:
    text = (message or "").strip().lower()
    words = re.findall(r"[a-z0-9_]+", text)
    score = 0
    reasons = []
    if len(words) > 18:
        score += 1; reasons.append("long_request")
    if any(x in text for x in ("and then", "step by step", "after that", "compare", "research", "investigate", "analyze")):
        score += 2; reasons.append("multi_step")
    if any(x in text for x in ("verify", "check", "test", "make sure", "validate", "audit")):
        score += 1; reasons.append("verification")
    if has_attachments:
        score += 1; reasons.append("attachment")
    if memory_signal or any(x in text for x in ("remember", "earlier", "before", "we decided", "you said", "my project")):
        score += 1; reasons.append("memory")
    if mode in {"planning", "coding", "data_generation"}:
        score += 1; reasons.append(f"mode:{mode}")
    level = 0 if score <= 0 else 1 if score <= 2 else 2 if score <= 4 else 3
    return {"level": level, "reasons": reasons}
