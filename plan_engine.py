"""Step-scoped agent planning/execution engine.

A plan is persistent state. Only the tool(s) required by the current step are
exposed to the agent model. Results are observed before the next step is run.
"""
from __future__ import annotations

import json
import re
import time
from typing import Callable

from config import AGENT_MODEL, MAX_TOOL_RESULT, MAX_TOOL_STEPS
from llm import chat_stream, wrap_tool_schemas
from plans import save_plan, load_plan, recover_for_resume
from prompts import STRUCTURED_PLANNER_PROMPT, STEP_EXECUTOR_PROMPT, PLAN_REVIEW_PROMPT
from registry import Registry


def _extract_json(text: str) -> dict | None:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
        text = re.sub(r"\s*```$", "", text)
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        value = json.loads(m.group(0))
        return value if isinstance(value, dict) else None
    except Exception:
        return None


def _catalog(registry: Registry) -> str:
    # Planner sees capabilities, not the full tool registry. This reduces the
    # decision space for small agent models; exact tools are resolved later.
    from router import GROUP_TOOLS
    available = set(registry.names())
    descriptions = {
        "files": "read/write/list/move/delete files",
        "search": "find files and search their contents",
        "shell": "run terminal commands",
        "web": "search/fetch/crawl web content",
        "svg": "create/render/preview SVG",
        "python": "run Python and generate programmatic artifacts",
        "data": "JSON/CSV/SQLite data operations",
        "docs": "PDF/DOCX/XLSX/Markdown document operations",
        "media": "image/media operations",
        "memory": "index/recall/remember information",
        "ocr": "extract text from images",
        "vision": "image/object understanding",
        "images": "screenshots and image metadata",
        "system": "machine/system operations",
        "git": "Git/GitHub operations",
        "docker": "Docker operations",
        "schedule": "timers/watches/calendar",
        "build": "packages/scripts/local servers",
        "social": "public social/reverse-image intelligence",
        "macros": "save/replay macros",
        "facts": "owner facts and memory",
        "code_project": "inspect/search/build/fix/test an entire software project folder",
        "code_quality": "format/lint/review/analyze/repair code",
        "planning": "persistent multi-step planning and step-scoped execution",
    }
    rows = []
    for group, names in sorted(GROUP_TOOLS.items()):
        if any(n in available for n in names):
            rows.append(f"{group}: {descriptions.get(group, group)}")
    return "\n".join(rows)


def _plan_from_model(user_request: str, registry: Registry, conversation_context: str = "") -> dict | None:
    prompt = STRUCTURED_PLANNER_PROMPT.replace("{capability_catalog}", _catalog(registry)).replace("{conversation_context}", conversation_context[-6000:])
    msgs = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": user_request},
    ]
    buf = []
    try:
        for ev in chat_stream(msgs, tools=None, model=AGENT_MODEL):
            if ev.get("type") == "text":
                buf.append(ev.get("text", ""))
            elif ev.get("type") == "done":
                break
    except Exception:
        return None
    plan = _extract_json("".join(buf))
    if not plan:
        return None
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        return None

    valid = set(registry.names())
    cleaned = []
    for i, raw in enumerate(steps[:12], 1):
        if not isinstance(raw, dict):
            continue
        capability = str(raw.get("capability") or "").strip().lower() or None
        title = str(raw.get("title") or f"Step {i}").strip()[:120]
        objective = str(raw.get("objective") or title).strip()[:500]
        done_when = str(raw.get("done_when") or "The step's objective is completed.").strip()[:300]
        deps = []
        for d in raw.get("depends_on") or []:
            try:
                d = int(d)
                if 1 <= d < i:
                    deps.append(d)
            except Exception:
                pass
        cleaned.append({
            "id": i,
            "title": title,
            "objective": objective,
            "capability": capability,
            "tool": None,
            "done_when": done_when,
            "depends_on": sorted(set(deps)),
            "status": "pending",
            "attempts": 0,
            "max_attempts": 2,
        })
    if not cleaned:
        return None
    return {
        "goal": str(plan.get("goal") or user_request[:160]).strip()[:200],
        "constraints": [str(x)[:400] for x in (plan.get("constraints") or []) if str(x).strip()][:12],
        "success_criteria": [str(x)[:400] for x in (plan.get("success_criteria") or []) if str(x).strip()][:12],
        "status": "running",
        "current_step": 1,
        "steps": cleaned,
    }


def _resolve_tool(step: dict, registry: Registry) -> str | None:
    """Resolve a planner capability/objective to one concrete tool deterministically."""
    capability = (step.get("capability") or "").strip()
    objective = step.get("objective") or step.get("title") or ""
    if step.get("tool") in registry.names():
        return step["tool"]
    from router import GROUP_TOOLS, _select_tools
    groups = {capability} if capability in GROUP_TOOLS else set()
    if groups:
        selected = _select_tools(groups, objective)
        if selected:
            return selected[0]
    # Let the existing deterministic/LLM router resolve only this step's intent.
    try:
        from router import route
        routed = route(objective)
        tools = routed.get("tools") or []
        if tools:
            return tools[0]
    except Exception:
        pass
    return None


def _execute_step(step: dict, user_request: str, observations: list[dict], registry: Registry, before_tool_call: Callable[[str, dict], None] | None = None) -> dict:
    tool = _resolve_tool(step, registry)
    step["tool"] = tool
    if not tool:
        # Reason-only step: ask the agent to produce the observation, but no tools are exposed.
        msgs = [{"role": "system", "content": STEP_EXECUTOR_PROMPT.format(
            step=json.dumps(step, ensure_ascii=False),
            user_request=user_request,
            observations=json.dumps(observations[-6:], ensure_ascii=False)[:6000],
        )}]
        buf = []
        try:
            for ev in chat_stream(msgs, tools=None, model=AGENT_MODEL):
                if ev.get("type") == "text":
                    buf.append(ev.get("text", ""))
                elif ev.get("type") == "done":
                    break
            return {"ok": True, "reasoning": "".join(buf).strip()}
        except Exception as e:
            return {"ok": False, "error": f"reasoning step failed: {type(e).__name__}: {e}"}

    schema = registry.schema(tool)
    if not schema:
        return {"ok": False, "error": f"planned tool is unavailable: {tool}"}

    system = STEP_EXECUTOR_PROMPT.format(
        step=json.dumps(step, ensure_ascii=False),
        user_request=user_request,
        observations=json.dumps(observations[-6:], ensure_ascii=False)[:6000],
    )
    msgs = [{"role": "system", "content": system}]
    tool_schema = wrap_tool_schemas([schema])
    tool_call = None
    text_buf = []
    try:
        for ev in chat_stream(msgs, tools=tool_schema, model=AGENT_MODEL):
            if ev.get("type") == "text":
                text_buf.append(ev.get("text", ""))
            elif ev.get("type") == "tool":
                # One-step contract: only accept the planned tool.
                if ev.get("name") == tool and tool_call is None:
                    tool_call = {"name": tool, "args": ev.get("args") or {}}
            elif ev.get("type") == "done":
                break
    except Exception as e:
        return {"ok": False, "error": f"step model failed: {type(e).__name__}: {e}"}

    if tool_call is None:
        return {
            "ok": False,
            "error": f"agent did not call planned tool '{tool}'",
            "model_text": "".join(text_buf)[-1200:],
            "retryable": True,
        }

    args = tool_call["args"]
    check = registry.validate_args(tool, args)
    if not check.get("ok"):
        return {"ok": False, "error": check.get("error", "invalid arguments"),
                "tool": tool, "args": args, "retryable": True}

    started = time.time()
    if before_tool_call:
        try:
            before_tool_call(tool, args)
        except Exception as e:
            return {"ok": False, "error": f"could not persist execution intent: {type(e).__name__}: {e}",
                    "tool": tool, "args": args, "retryable": False, "execution_uncertain": True}
    try:
        result = registry.call(tool, args)
    except Exception as e:
        return {
            "ok": False,
            "error": f"tool '{tool}' failed: {type(e).__name__}: {e}",
            "tool": tool,
            "args": args,
            "retryable": True,
            "_tool": tool,
            "_args": args,
            "_elapsed": round(time.time() - started, 2),
        }
    if not isinstance(result, dict):
        result = {"ok": True, "result": result}
    result["_tool"] = tool
    result["_args"] = args
    result["_elapsed"] = round(time.time() - started, 2)
    return result


def _review_step(step: dict, result: dict, user_request: str, registry: Registry) -> dict:
    prompt = PLAN_REVIEW_PROMPT + "\n\nUSER REQUEST:\n" + user_request
    prompt += "\n\nCURRENT STEP:\n" + json.dumps(step, ensure_ascii=False)
    prompt += "\n\nRESULT:\n" + json.dumps(result, ensure_ascii=False, default=str)[:7000]
    buf = []
    try:
        for ev in chat_stream([{"role": "system", "content": prompt}], tools=None, model=AGENT_MODEL):
            if ev.get("type") == "text":
                buf.append(ev.get("text", ""))
            elif ev.get("type") == "done":
                break
    except Exception:
        # A review failure is uncertainty, not proof of completion. Never let a
        # transport/LLM error silently turn a tool result into a completed step.
        return {
            "step_complete": False,
            "note": "Step result could not be independently verified.",
            "failure_type": "unknown",
            "next_step_adjustments": [],
        }
    parsed = _extract_json("".join(buf)) or {}
    if not isinstance(parsed.get("step_complete"), bool):
        parsed["step_complete"] = False
    try:
        confidence = float(parsed.get("confidence", 0.0))
    except (TypeError, ValueError):
        confidence = 0.0
    confidence = max(0.0, min(1.0, confidence))
    parsed["confidence"] = confidence
    if not isinstance(parsed.get("uncertainty"), str):
        parsed["uncertainty"] = ""
    parsed["evidence"] = [str(x)[:300] for x in (parsed.get("evidence") or []) if str(x).strip()][:8]
    if parsed.get("step_complete") and (not result.get("ok") or confidence < 0.75):
        parsed["step_complete"] = False
        if confidence < 0.75 and not parsed["uncertainty"]:
            parsed["uncertainty"] = "Verification confidence is below the required threshold."
    parsed.setdefault("failure_type", "none" if parsed.get("step_complete") else "unknown")
    additions = []
    for raw in parsed.get("next_step_adjustments") or []:
        if not isinstance(raw, dict):
            continue
        capability = str(raw.get("capability") or "").strip().lower() or None
        additions.append({
            "title": str(raw.get("title") or "Follow-up")[:120],
            "objective": str(raw.get("objective") or raw.get("title") or "Follow-up")[:500],
            "capability": capability,
            "tool": None,
            "done_when": str(raw.get("done_when") or "Follow-up completed.")[:300],
            "depends_on": [],
            "status": "pending",
            "attempts": 0,
            "max_attempts": 2,
        })
    parsed["next_step_adjustments"] = additions[:4]
    return parsed



def _adaptive_replan(plan: dict, step: dict, result: dict, review: dict, registry: Registry, user_update: str = "") -> dict:
    """Ask the supervisor whether the remaining plan still fits reality.

    Completed work is immutable. The supervisor may keep, replace, or block only
    the unfinished portion. It never executes tools and never gets to rewrite
    completed steps.
    """
    remaining = [s for s in plan.get("steps", [])
                 if s.get("status") not in {"completed", "running"} and s.get("id") != step.get("id")]
    prompt = f"""You are Craxxus's adaptive execution supervisor.

The original plan may no longer fit reality after the latest step result.
Decide whether the remaining plan should continue unchanged, be repaired, be
replanned, or wait for the user. Return ONLY JSON:
{{
  "decision": "continue|repair|replan|ask_user",
  "reason": "short factual explanation",
  "clarification": "question for the user, only when decision is ask_user",
  "steps": [
    {{"title":"...","objective":"...","capability":"...","done_when":"...","depends_on":[]}}
  ]
}}

RULES
- Completed steps are immutable and must never be returned in steps.
- Preserve useful remaining work when it is still valid.
- For repair/replan, return the complete desired UNFINISHED plan, not just one addition.
- Each step is one action and must use a capability, never an exact tool.
- Do not execute tools while deciding.
- Keep the replacement plan concise (normally 1-8 steps).
- Use ask_user only when a missing choice or contradiction materially changes the work.
- Never claim a failed step succeeded.

USER'S ORIGINAL REQUEST:
{plan.get('request', '')}

USER'S NEW UPDATE (may be empty):
{user_update}

CURRENT STEP:
{json.dumps(step, ensure_ascii=False)}

LATEST RESULT:
{json.dumps(result, ensure_ascii=False, default=str)[:7000]}

LATEST REVIEW:
{json.dumps(review, ensure_ascii=False, default=str)[:5000]}

REMAINING PLAN:
{json.dumps(remaining, ensure_ascii=False, default=str)[:7000]}
"""
    buf=[]
    try:
        for ev in chat_stream([{"role":"system","content":prompt}], tools=None, model=AGENT_MODEL):
            if ev.get("type") == "text":
                buf.append(ev.get("text", ""))
            elif ev.get("type") == "done":
                break
    except Exception:
        return {"decision":"continue","reason":"Adaptive supervisor unavailable; preserve the current remaining plan.","steps":[]}
    parsed=_extract_json("".join(buf)) or {}
    decision=str(parsed.get("decision") or "continue").strip().lower()
    if decision not in {"continue","repair","replan","ask_user"}:
        decision="continue"
    cleaned=[]
    next_id=max((int(s.get("id",0)) for s in plan.get("steps",[]) if str(s.get("id","")).isdigit()), default=0)+1
    for raw in (parsed.get("steps") or [])[:8]:
        if not isinstance(raw,dict):
            continue
        deps=[]
        for d in raw.get("depends_on") or []:
            try:
                d=int(d)
                if d < next_id:
                    deps.append(d)
            except Exception:
                pass
        cleaned.append({
            "id": next_id,
            "title": str(raw.get("title") or f"Adaptive step {next_id}")[:120],
            "objective": str(raw.get("objective") or raw.get("title") or "Adaptive follow-up")[:500],
            "capability": str(raw.get("capability") or "").strip().lower() or None,
            "tool": None,
            "done_when": str(raw.get("done_when") or "The step objective is completed.")[:300],
            "depends_on": sorted(set(deps)),
            "status": "pending",
            "attempts": 0,
            "max_attempts": 2,
        })
        next_id += 1
    return {
        "decision": decision,
        "reason": str(parsed.get("reason") or "")[:500],
        "clarification": str(parsed.get("clarification") or "")[:500],
        "steps": cleaned,
    }


def _apply_adaptive_replan(plan: dict, current_step: dict, decision: dict) -> None:
    """Replace only unfinished future work with a supervisor-approved plan."""
    mode=decision.get("decision")
    if mode not in {"repair","replan"}:
        return
    completed=[s for s in plan.get("steps", []) if s.get("status") == "completed"]
    preserved=[s for s in plan.get("steps", []) if s.get("status") in {"execution_uncertain","needs_confirmation"}]
    new_steps=decision.get("steps") or []
    # Keep completed and explicitly gated states; discard stale pending/failed/
    # blocked/running work because the adaptive supervisor has replaced it.
    plan["steps"]=completed + preserved + new_steps
    plan["current_step"]=new_steps[0]["id"] if new_steps else current_step.get("id")
    plan["replan_count"]=int(plan.get("replan_count",0))+1
    plan.setdefault("replan_history",[]).append({
        "at": time.time(),
        "after_step": current_step.get("id"),
        "decision": mode,
        "reason": decision.get("reason", ""),
        "new_step_ids":[s.get("id") for s in new_steps],
    })

def should_plan(user_request: str, attachments: list[dict] | None = None) -> bool:
    low = (user_request or "").lower()
    if attachments:
        return True
    strong = (
        "project", "folder", "zip", "repository", "repo", "codebase", "whole project",
        "inspect", "audit", "fix", "debug", "refactor", "implement", "test everything",
        "find the bugs", "research and", "compare and", "then ", "after that", "step by step",
        "build and", "create and save", "generate and save", "analyze and", "process all",
        "inspect and fix", "research first", "make changes and test", "audit and fix",
    )
    return len(low) >= 90 or sum(1 for x in strong if x in low) >= 2


def run_structured_plan(
    user_request: str,
    emit: Callable[[dict], None],
    registry: Registry,
    conversation_context: str = "",
    attachments: list[dict] | None = None,
    rec: Callable[[str, dict | None], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    plan_id: str | None = None,
    confirm_uncertain: bool = False,
    confirmation_action: str = "retry",
    user_update: str = "",
) -> tuple[bool, str, dict | None]:
    """Run a persistent plan, or safely resume a previously persisted plan."""
    if plan_id:
        plan = load_plan(plan_id)
        if not plan:
            return False, f"Plan not found: {plan_id}", None
        if plan.get("status") == "completed":
            return True, "That plan is already completed.", plan
        plan = recover_for_resume(plan)
        uncertain = [s for s in plan.get("steps", []) if s.get("status") == "execution_uncertain"]
        needs_confirmation = [s for s in plan.get("steps", []) if s.get("status") == "needs_confirmation"]
        gated = uncertain + needs_confirmation
        if gated and not confirm_uncertain:
            plan["status"] = "needs_confirmation"
            plan["resumable"] = True
            save_plan(plan)
            return False, "Confirmation is required because this plan contains an action whose outcome is not safe to assume. Choose whether to accept the result or explicitly retry the action.", plan
        if confirm_uncertain:
            action = (confirmation_action or "retry").strip().lower()
            if action not in {"retry", "accept"}:
                return False, "Invalid confirmation action. Use 'accept' or 'retry'.", plan
            if action == "accept":
                for step in needs_confirmation:
                    step["status"] = "completed"
                    step["human_confirmed"] = True
                    step["confirmation_action"] = "accept"
                    step["execution_state"] = "human_accepted"
                    step["uncertainty"] = step.get("uncertainty") or "Accepted by the user despite incomplete automated verification."
                if uncertain:
                    for step in uncertain:
                        step["status"] = "pending"
                        step["uncertainty"] = "User confirmed retry after an interrupted execution."
                        step["execution_state"] = "confirmed_for_retry"
                        step["confidence"] = 0.0
            else:
                for step in gated:
                    step["status"] = "pending"
                    step["uncertainty"] = "User confirmed retry after an uncertain execution or verification result."
                    step["execution_state"] = "confirmed_for_retry"
                    step["confidence"] = 0.0
            plan["status"] = "running"
        if user_update and user_update.strip():
            plan["latest_user_update"] = user_update.strip()[:2000]
            plan["request"] = plan.get("request") or user_request
            plan["status"] = "running"
            plan["user_update_count"] = int(plan.get("user_update_count", 0)) + 1
            # Re-evaluate the remaining work without touching completed steps.
            remaining = [s for s in plan.get("steps", []) if s.get("status") not in {"completed", "execution_uncertain", "needs_confirmation"}]
            if remaining:
                decision = _adaptive_replan(plan, remaining[0], {"ok": True, "context_update": user_update}, {"step_complete": False}, registry, user_update)
                if decision.get("decision") == "ask_user":
                    plan["status"] = "needs_user_input"
                    plan["clarification"] = decision.get("clarification") or "Please clarify how the remaining work should change."
                    save_plan(plan)
                    return False, plan["clarification"], plan
                _apply_adaptive_replan(plan, remaining[0], decision)
        user_request = plan.get("request") or user_request
        attachments = plan.get("attachments") or attachments or []
        plan = save_plan(plan)
        emit({"type": "plan_resumed", "plan": plan, "confirmed_uncertain": confirm_uncertain})
        if rec:
            rec("plan_resumed", {"plan_id": plan["id"], "confirmed_uncertain": confirm_uncertain})
    else:
        plan = _plan_from_model(user_request, registry, conversation_context)
        if not plan:
            return False, "", None
        plan["request"] = user_request
        plan["attachments"] = attachments or []
        plan["confidence"] = 0.0
        plan["resumable"] = True
        plan = save_plan(plan)
        emit({"type": "plan_created", "plan": plan})
        if rec:
            rec("plan_created", {"plan_id": plan["id"], "goal": plan["goal"], "steps": len(plan["steps"])})

    observations: list[dict] = []
    for prior in plan.get("steps", []):
        if prior.get("status") == "completed" and prior.get("result"):
            observations.append({"step": prior.get("id"), "title": prior.get("title", ""), "result": prior.get("result")})
    attempts = 0
    # Retries are bounded per step, so the execution budget must leave room
    # for them rather than silently truncating a larger plan halfway through.
    max_steps = max(MAX_TOOL_STEPS, len(plan["steps"]) * 2 + 4)
    while attempts < max_steps:
        gated_now = [s for s in plan.get("steps", []) if s.get("status") in {"needs_confirmation", "execution_uncertain", "needs_user_input"}]
        if gated_now:
            if any(s.get("status") == "needs_user_input" for s in gated_now):
                plan["status"] = "needs_user_input"
                plan["clarification"] = next((s.get("clarification") for s in gated_now if s.get("clarification")), "User input is required before continuing.")
            else:
                plan["status"] = "needs_confirmation"
            plan["resumable"] = True
            save_plan(plan)
            return False, (plan.get("clarification") or "Confirmation is required before any further plan steps can execute."), plan

        if cancel_check and cancel_check():
            plan["status"] = "cancelled"
            save_plan(plan)
            if rec:
                rec("plan_cancelled", {"plan_id": plan["id"], "current_step": plan.get("current_step")})
            return False, "Task cancelled. No further plan steps were executed.", plan

        completed_ids = {s.get("id") for s in plan["steps"] if s.get("status") == "completed"}
        pending = [s for s in plan["steps"]
                   if s.get("status") == "pending"
                   and all(d in completed_ids for d in (s.get("depends_on") or []))]
        if not pending:
            break
        # A failed/unverified step gets a bounded retry before the plan is
        # allowed to finish incomplete. This keeps recovery inside the plan
        # rather than falling back to an unrelated free-form tool loop.
        step = pending[0]
        step["attempts"] = int(step.get("attempts", 0)) + 1
        plan["current_step"] = step["id"]
        step["status"] = "running"
        save_plan(plan)
        emit({"type": "plan_step", "step": step, "plan_id": plan["id"]})
        emit({"type": "status", "status": f"Running step {step['id']}: {step['title']}"})
        if rec:
            rec("plan_step", {"plan_id": plan["id"], "step": step})

        def _persist_execution_intent(tool_name: str, args: dict) -> None:
            step["execution_state"] = "about_to_execute"
            step["execution_started_at"] = time.time()
            step["execution_tool"] = tool_name
            step["execution_args"] = args
            plan["status"] = "running"
            save_plan(plan)

        # Central risk policy applies to planned execution too. A user-confirmed
        # retry is the only path that may cross a confirmation gate.
        tool_for_risk = _resolve_tool(step, registry)
        from risk_policy import classify_tool
        risk = classify_tool(tool_for_risk, registry.schema(tool_for_risk) if tool_for_risk else None)
        step["risk"] = {"level": risk.level, "action": risk.action, "reason": risk.reason}
        if risk.requires_confirmation and step.get("execution_state") != "confirmed_for_retry":
            step["status"] = "needs_confirmation"
            step["execution_state"] = "awaiting_user_confirmation"
            step["uncertainty"] = risk.reason
            plan["status"] = "needs_confirmation"
            save_plan(plan)
            emit({"type": "risk_gate", "step": step, "risk": step["risk"]})
            if rec:
                rec("risk_gate", {"plan_id": plan["id"], "step_id": step["id"], "risk": step["risk"]})
            return False, f"Confirmation is required before step #{step['id']} ({step['title']}) can execute: {risk.reason}", plan
        result = _execute_step(step, user_request, observations, registry, before_tool_call=_persist_execution_intent)

        # Keep the same artifact/research capture guarantees as the legacy agent loop.
        if isinstance(result, dict):
            try:
                from config import TRACK_ARTIFACTS, TRACK_RESEARCH
                if TRACK_ARTIFACTS:
                    from artifacts import register as _register_artifact
                    _register_artifact(result.get("_tool") or step.get("tool") or "plan_step", result)
                if TRACK_RESEARCH:
                    from research import capture as _capture_research
                    _capture_research(result.get("_tool") or step.get("tool") or "plan_step", result)
            except Exception:
                pass

        compact = json.loads(json.dumps(result, default=str))
        compact_text = json.dumps(compact, ensure_ascii=False, default=str)
        observations.append({"step": step["id"], "title": step["title"], "result": compact_text[:MAX_TOOL_RESULT]})
        if rec:
            rec("plan_step_result", {"plan_id": plan["id"], "step_id": step["id"],
                                      "tool": result.get("_tool"), "ok": bool(result.get("ok")),
                                      "summary": compact_text[:1000]})
        emit({"type": "tool_result", "name": result.get("_tool"),
              "summary": compact_text[:1000], "raw": compact_text[:MAX_TOOL_RESULT]})

        review = _review_step(step, result, user_request, registry)
        step["result"] = compact_text[:MAX_TOOL_RESULT]
        step["note"] = str(review.get("note") or ("Completed" if review.get("step_complete") else "Needs follow-up"))[:500]
        step["failure_type"] = str(review.get("failure_type") or "none")[:40]
        step["confidence"] = float(review.get("confidence", 0.0) or 0.0)
        step["uncertainty"] = str(review.get("uncertainty") or "")[:500]
        step["evidence"] = list(review.get("evidence") or [])[:8]
        step["execution_state"] = "finished" if result.get("ok") else "failed"
        if step.get("execution_state") == "finished" and step.get("confirmation_action"):
            step["confirmation_action"] = None

        # Status the current step first. Adaptive replanning is applied only
        # after this transition so the current step cannot disappear from the
        # persisted state while later bookkeeping still references it.
        additions = review.get("next_step_adjustments") or []
        if review.get("step_complete"):
            step["status"] = "completed"
        elif result.get("execution_uncertain"):
            step["status"] = "execution_uncertain"
            step["uncertainty"] = step["uncertainty"] or result.get("error", "Execution state is uncertain.")
        elif result.get("ok") and step["confidence"] < 0.75:
            # A successful side-effect must not be repeated just to gain confidence.
            step["status"] = "needs_confirmation"
            plan["status"] = "needs_confirmation"
        elif (not result.get("ok")) and step["attempts"] < int(step.get("max_attempts", 2)):
            step["status"] = "pending"
            step["retry_reason"] = step["note"]
        else:
            step["status"] = "failed" if not result.get("ok") else "blocked"
        if additions:
            idx = plan["steps"].index(step) + 1
            next_id = max((s.get("id", 0) for s in plan["steps"]), default=0) + 1
            new_ids = []
            original_deps = list(step.get("depends_on") or [])
            for a in additions:
                a["id"] = next_id
                new_ids.append(next_id)
                next_id += 1
                # Follow-up/repair actions must happen before a retry of the
                # blocked step. This turns the supervisor's strategy change
                # into actual execution rather than dead metadata.
                a["depends_on"] = list(original_deps)
                plan["steps"].insert(idx, a)
                idx += 1
            if step.get("status") == "pending":
                step["depends_on"] = sorted(set(original_deps + new_ids))

        # Re-evaluate the unfinished strategy after any meaningful deviation.
        deviation = (not result.get("ok")) or (not review.get("step_complete")) or bool(additions)
        adaptive = _adaptive_replan(plan, step, result, review, registry, plan.get("latest_user_update", "")) if deviation else {"decision": "continue", "steps": []}
        if adaptive.get("decision") == "ask_user":
            step["status"] = "needs_user_input"
            step["clarification"] = adaptive.get("clarification") or "I need clarification before continuing."
            plan["status"] = "needs_user_input"
            plan["clarification"] = step["clarification"]
            save_plan(plan)
            return False, step["clarification"], plan
        if adaptive.get("decision") in {"repair", "replan"}:
            _apply_adaptive_replan(plan, step, adaptive)

        if any(s.get("status") in {"needs_confirmation", "execution_uncertain"} for s in plan["steps"]):
            plan["status"] = "needs_confirmation"
        save_plan(plan)
        emit({"type": "plan_updated", "plan": plan})
        attempts += 1

    if any(s.get("status") in ("pending", "running", "blocked", "failed", "needs_confirmation", "execution_uncertain") for s in plan["steps"]):
        if not any(s.get("status") in {"needs_confirmation", "execution_uncertain"} for s in plan["steps"]):
            plan["status"] = "incomplete"
        plan["resumable"] = True
        save_plan(plan)
        failed = [s for s in plan["steps"] if s.get("status") in ("blocked", "failed")]
        pending_left = [s for s in plan["steps"] if s.get("status") == "pending"]
        uncertain_left = [s for s in plan["steps"] if s.get("status") in ("needs_confirmation", "execution_uncertain")]
        lines = ["I couldn't safely complete the planned task."]
        if failed:
            lines.append("Blocked/failed steps: " + ", ".join(f"#{s['id']} {s['title']}" for s in failed[:5]))
        if pending_left:
            lines.append("Unfinished steps remain: " + ", ".join(f"#{s['id']} {s['title']}" for s in pending_left[:5]))
        if uncertain_left:
            lines.append("Confirmation is required before resuming: " + ", ".join(f"#{s['id']} {s['title']}" for s in uncertain_left[:5]))
        lines.append("The plan is saved and can be resumed safely.")
        if rec:
            rec("plan_incomplete", {"plan_id": plan["id"], "failed": len(failed), "pending": len(pending_left)})
        return False, " ".join(lines), plan

    completed_conf = [float(s.get("confidence", 0.0) or 0.0) for s in plan["steps"] if s.get("status") == "completed"]
    plan["confidence"] = min(completed_conf) if completed_conf else 0.0
    plan["status"] = "completed"
    plan["resumable"] = False
    save_plan(plan)
    emit({"type": "status", "status": "Finished"})

    # Final answer is synthesized only after execution, with no tools exposed.
    summary = json.dumps(observations, ensure_ascii=False, default=str)[:12000]
    final_msgs = [{"role": "system", "content": (
        "You are Craxxus. Give the user a concise factual completion report. "
        "State what was done, important findings, files/artifacts produced, and any limitations. "
        "Do not invent successful work.\n\nPLAN:\n" + json.dumps(plan, ensure_ascii=False) +
        "\n\nOBSERVATIONS:\n" + summary
    )}, {"role": "user", "content": user_request}]
    buf = []
    try:
        for ev in chat_stream(final_msgs, tools=None, model=AGENT_MODEL):
            if ev.get("type") == "text":
                buf.append(ev.get("text", ""))
                emit({"type": "token", "text": ev.get("text", "")})
            elif ev.get("type") == "done":
                break
    except Exception:
        pass
    final = "".join(buf).strip()
    if rec:
        rec("plan_completed", {"plan_id": plan["id"], "status": plan["status"]})
    return True, final, plan


def resume_plan(plan_id: str, emit: Callable[[dict], None], registry: Registry,
                confirm_uncertain: bool = False, confirmation_action: str = "retry",
                rec: Callable[[str, dict | None], None] | None = None,
                cancel_check: Callable[[], bool] | None = None,
                user_update: str = "") -> tuple[bool, str, dict | None]:
    """Resume a persisted plan; gated outcomes require explicit accept/retry choice."""
    return run_structured_plan("", emit, registry, rec=rec, cancel_check=cancel_check,
                               plan_id=plan_id, confirm_uncertain=confirm_uncertain,
                               confirmation_action=confirmation_action, user_update=user_update)
