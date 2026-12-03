"""Central request decision layer.

Keeps the top-level cognitive decision separate from routing and execution:
understand enough to classify the task, decide whether to answer directly,
use one tool, or create a structured plan, then let the existing subsystems act.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class RequestDecision:
    decision: str                 # chat|tool|plan
    confidence: float
    reasons: tuple[str, ...]
    needs_tools: bool = False


_MULTI_MARKERS = (
    " and then ", " then ", " after that", " first ", " next ", " finally ",
    " step by step", " one by one", " research and ", " compare and ",
)
_COMPLEX_MARKERS = (
    "project", "repository", "repo", "codebase", "whole folder", "entire folder",
    "audit", "inspect and fix", "fix and test", "implement and test", "research",
    "build and", "create and save", "generate and save", "process all", "refactor",
)
_TOOL_MARKERS = (
    "file", "folder", "zip", "pdf", "image", "photo", "screenshot", "search",
    "web", "url", "calendar", "timer", "git", "code", "run", "execute", "create",
    "save", "download", "convert", "resize", "crop", "calculate", "query",
)


def decide_request(text: str, attachments: list[dict] | None = None, mode: str = "general") -> RequestDecision:
    low = f" {(text or '').lower().strip()} "
    if mode == "conversation":
        return RequestDecision("chat", 0.99, ("conversation mode disables agentic tools",), False)
    if attachments:
        return RequestDecision("plan", 0.90, ("attachments require inspection",), True)
    if not low.strip():
        return RequestDecision("chat", 0.99, ("empty request",), False)

    multi = sum(1 for m in _MULTI_MARKERS if m in low)
    complex_hits = sum(1 for m in _COMPLEX_MARKERS if m in low)
    tool_hits = sum(1 for m in _TOOL_MARKERS if m in low)
    length = len(low.strip())

    if mode == "planning" and (tool_hits >= 1 or multi >= 1 or complex_hits >= 1):
        return RequestDecision("plan", 0.94, ("Planning mode favors deliberate execution",), True)
    if mode in {"coding", "image"} and (multi >= 1 or complex_hits >= 1 or length >= 160):
        return RequestDecision("plan", 0.90, (f"{mode} mode task benefits from staged execution",), True)
    if multi >= 1 or complex_hits >= 2 or length >= 260:
        return RequestDecision("plan", 0.92, ("multi-step or substantial task",), True)
    if complex_hits == 1 and (tool_hits >= 1 or length >= 100):
        return RequestDecision("plan", 0.82, ("complex task with an execution requirement",), True)
    if tool_hits >= 1:
        return RequestDecision("tool", 0.78, ("single actionable tool intent",), True)
    return RequestDecision("chat", 0.88, ("no strong execution requirement",), False)


def should_plan(text: str, attachments: list[dict] | None = None, mode: str = "general") -> bool:
    return decide_request(text, attachments, mode).decision == "plan"
