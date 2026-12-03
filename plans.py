"""Persistent structured plans for agentic task execution."""
from __future__ import annotations

import json
import time
import uuid
import re
from pathlib import Path
from typing import Any

from config import ROOT

PLANS_DIR = ROOT / "plans"
PLANS_DIR.mkdir(parents=True, exist_ok=True)
PLAN_SCHEMA_VERSION = 2



def new_plan_id() -> str:
    return time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]


def _path(plan_id: str) -> Path:
    plan_id = str(plan_id or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", plan_id):
        raise ValueError("invalid plan id")
    return PLANS_DIR / f"{plan_id}.json"


def save_plan(plan: dict[str, Any]) -> dict[str, Any]:
    plan = dict(plan)
    plan.setdefault("id", new_plan_id())
    plan.setdefault("created_at", time.time())
    plan["updated_at"] = time.time()
    target = _path(plan["id"])
    tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    plan.setdefault("schema_version", PLAN_SCHEMA_VERSION)
    plan.setdefault("status", "running")
    plan.setdefault("resumable", plan.get("status") in {"running", "incomplete", "cancelled", "paused", "needs_confirmation", "needs_user_input"})
    # Atomic replace prevents a crash from leaving a half-written JSON plan.
    tmp.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    with tmp.open("rb") as f:
        import os
        os.fsync(f.fileno())
    tmp.replace(target)
    # Persist the directory entry too, so an abrupt power loss is less likely
    # to lose the atomic rename.
    try:
        import os
        dfd = os.open(str(target.parent), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except OSError:
        pass
    return plan


def load_plan(plan_id: str) -> dict[str, Any] | None:
    try:
        p = _path(plan_id)
    except ValueError:
        return None
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def recover_for_resume(plan: dict[str, Any]) -> dict[str, Any]:
    """Normalize a persisted plan after an interruption without guessing that a tool ran."""
    plan = dict(plan)
    if plan.get("status") in {"completed", "failed"}:
        return plan
    plan["resumable"] = True
    # Convert any in-flight step first; its new state determines whether
    # explicit confirmation is required.
    for step in plan.get("steps", []):
        if step.get("status") == "running":
            step["status"] = "execution_uncertain"
            step["uncertainty"] = "The process stopped while this step may have been executing. It must not be retried automatically."
            step["confidence"] = 0.0
    plan["status"] = "needs_confirmation" if any(
        s.get("status") == "execution_uncertain" for s in plan.get("steps", [])
    ) else "paused"
    return plan


def update_plan(plan: dict[str, Any], **changes: Any) -> dict[str, Any]:
    plan.update(changes)
    return save_plan(plan)


def list_plans(limit: int = 100) -> list[dict[str, Any]]:
    rows = []
    for p in sorted(PLANS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            rows.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
        if len(rows) >= limit:
            break
    return rows
