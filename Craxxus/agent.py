"""Agent loop with routing, run capture, cancel, under-route retry."""

import json
import memory
import threading
import time
from typing import Callable

from config import (
    AGENT_NAME, AUTO_TITLE, CAPTURE_RUNS, MAX_TOOL_STEPS,
    MAX_TOOL_RESULT, MODEL, AGENT_MODEL, OWNER_NAME, ROUTER_UNDER_ROUTE_RETRY,
)
from llm import chat_stream, wrap_tool_schemas
from memory import (
    append, as_messages, current_chat_id, load_recent, recall,
    rename_chat, should_auto_title,
)
from prompts import TITLE_PROMPT, build_system_prompt
from registry import Registry
from router import (
    configure_available_tools, log_route, looks_under_routed, route, expand_route,
)

registry = Registry()

_chat_locks: dict[str, threading.Lock] = {}
_chat_locks_guard = threading.Lock()


def _chat_lock(chat_id: str) -> threading.Lock:
    with _chat_locks_guard:
        lock = _chat_locks.get(chat_id)
        if lock is None:
            lock = threading.Lock()
            _chat_locks[chat_id] = lock
        return lock


PLAN_TRIGGERS = (
    " and then ", " then ", " after that",
    " step by step", " plan ",
    " crawl", " search", " download", " compare", " summarize the",
    " research", " find and",
)


def _truncate(s: str, n: int) -> str:
    if len(s) <= n:
        return s
    return s[:n] + f"\n…[truncated {len(s) - n} chars]"


# ============================================================
# deterministic answers (no LLM, no tools)
# ============================================================

def _chunk_text(text: str, size: int):
    for i in range(0, len(text), size):
        yield text[i:i + size]


IDENTITY_TABLE = {
    "who are you":        "I'm Craxxus.",
    "who made you":       f"{OWNER_NAME} made me.",
    "who created you":    f"{OWNER_NAME} made me.",
    "who built you":      f"{OWNER_NAME} made me.",
    "what is your name":  "Craxxus.",
    "what's your name":   "Craxxus.",
    "are you claude":     f"No. I'm Craxxus, made by {OWNER_NAME}.",
    "are you gpt":        f"No. I'm Craxxus, made by {OWNER_NAME}.",
    "are you chatgpt":    f"No. I'm Craxxus, made by {OWNER_NAME}.",
    "are you gemini":     f"No. I'm Craxxus, made by {OWNER_NAME}.",
    "are you llama":      f"No. I'm Craxxus, made by {OWNER_NAME}.",
    "are you grok":       f"No. I'm Craxxus, made by {OWNER_NAME}.",
    "are you copilot":    f"No. I'm Craxxus, made by {OWNER_NAME}.",
}


def _identity_answer(message: str) -> str:
    low = (message or "").lower()
    for trigger, answer in IDENTITY_TABLE.items():
        if trigger in low:
            return answer
    return f"I'm Craxxus, made by {OWNER_NAME}."


# ============================================================
# emitters
# ============================================================

def _cli_emit(event: dict) -> None:
    from rich.console import Console
    c = Console()
    t = event.get("type")
    if t == "token":
        c.print(event["text"], end="")
    elif t == "tool_call":
        c.print(f"\n[cyan]→ {event['name']}[/cyan] "
                f"[dim]{json.dumps(event.get('args', {}), ensure_ascii=False)[:160]}[/dim]")
    elif t == "tool_result":
        c.print(f"[dim]← {(event.get('summary') or '')[:200]}[/dim]")
    elif t == "plan":
        c.print(f"[dim]plan: {(event.get('text') or '')[:100]}[/dim]")
    elif t == "route":
        mode = event.get("mode", "?")
        groups = event.get("groups") or []
        c.print(f"[dim]route: {mode}"
                + (f" · {','.join(groups)}" if groups else "")
                + f" ({event.get('elapsed', 0)}s)[/dim]")
    elif t == "route_retry":
        c.print(f"[yellow]retrying with all tools: {event.get('reason')}[/yellow]")
    elif t == "think_end":
        c.print(f"[dim]thought for {event.get('elapsed', 0):.1f}s[/dim]")
    elif t == "done":
        c.print()
    elif t == "error":
        c.print(f"[red]error: {event.get('error')}[/red]")


# ============================================================
# attachments
# ============================================================

def _format_attachments(attachments: list[dict]) -> str:
    if not attachments:
        return ""
    lines = ["Attached files (use the appropriate tool to read them):"]
    for a in attachments:
        name = a.get("name") or "file"
        path = a.get("path") or ""
        typ = a.get("type") or "file"
        size = a.get("size")
        size_str = f", {size} bytes" if size else ""
        lines.append(f"- {name} ({typ}{size_str})")
        lines.append(f"  path: {path}")
    lines.append("")
    return "\n".join(lines)


def _build_user_content(user_input: str, attachments: list[dict] | None) -> str:
    if not attachments:
        return user_input
    return f"{_format_attachments(attachments)}\nUser said: {user_input}"


# ============================================================
# planning
# ============================================================


# ============================================================
# auto-title
# ============================================================

def _auto_title(chat_id: str, user_input: str, assistant_reply: str,
                emit: Callable[[dict], None]) -> None:
    if not AUTO_TITLE:
        return
    try:
        if not should_auto_title(chat_id):
            return
    except Exception:
        return

    snippet = f"User: {user_input[:300]}\nAssistant: {assistant_reply[:300]}"
    title_messages = [
        {"role": "system", "content": TITLE_PROMPT},
        {"role": "user", "content": snippet},
    ]
    buf = []
    try:
        for ev in chat_stream(title_messages, tools=None, model=MODEL):
            if ev["type"] == "text":
                buf.append(ev["text"])
            elif ev["type"] == "done":
                break
    except Exception:
        return

    title = "".join(buf).strip().strip('"').strip("'")
    title = title.splitlines()[0][:60]
    if not title:
        return
    try:
        rename_chat(chat_id, title)
        emit({"type": "title", "chat_id": chat_id, "title": title})
    except Exception:
        pass


# ============================================================
# history sanitiser
# ============================================================

def _strip_tool_calls(history: list[dict]) -> list[dict]:
    out = []
    for m in history:
        role = m.get("role")
        if role == "tool":
            continue
        if role == "assistant" and m.get("tool_calls"):
            m = {"role": "assistant", "content": m.get("content", "")}
        out.append(m)
    return out


# ============================================================
# main turn
# ============================================================

def run_turn(
    user_input: str,
    on_event: Callable[[dict], None] | None = None,
    attachments: list[dict] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    chat_id: str | None = None,
    mode: str = "general",
) -> None:
    emit = on_event or _cli_emit
    chat_id = chat_id or current_chat_id()
    with _chat_lock(chat_id):
        _run_turn_inner(user_input, emit, attachments, cancel_check, chat_id, mode)


def _run_turn_inner(
    user_input: str,
    emit: Callable[[dict], None],
    attachments: list[dict] | None,
    cancel_check: Callable[[], bool] | None,
    chat_id: str,
    mode: str = "general",
) -> None:

    # ---- run capture ----
    run = None
    if CAPTURE_RUNS:
        try:
            from runstore import RunRecorder
            run = RunRecorder(chat_id=chat_id, user_input=user_input)
        except Exception:
            run = None

    def rec(kind: str, data: dict | None = None):
        if run is not None:
            try:
                run.event(kind, data or {})
            except Exception:
                pass

    from modes import profile, normalize_mode
    # The client may request a mode only for a brand-new chat. Once the first
    # user message is accepted, the server-owned chat mode is immutable.
    stored_mode = None
    try:
        stored_mode = memory.chat_mode(chat_id)
        mode = normalize_mode(memory.effective_chat_mode(chat_id, normalize_mode(mode)))
    except Exception:
        mode = normalize_mode(mode)
    mode_profile = profile(mode)
    user_content = _build_user_content(user_input, attachments)

    # User-facing work tracker. These are operational milestones, not private
    # chain-of-thought. The checklist is mode-aware and lets the UI keep the
    # user informed while deeper work is happening.
    _WORK_PHASES = {
        "general": [
            ("understand", "Understanding the request"),
            ("memory", "Checking relevant memory"),
            ("context", "Looking at the project context"),
            ("work", "Working through the task"),
            ("verify", "Verifying the result"),
            ("finalize", "Preparing the response"),
        ],
        "conversation": [
            ("understand", "Understanding the request"),
            ("memory", "Checking relevant conversation context"),
            ("work", "Responding"),
            ("verify", "Checking the response"),
            ("finalize", "Preparing the response"),
        ],
        "planning": [
            ("understand", "Understanding the request"),
            ("memory", "Checking relevant memory"),
            ("context", "Looking at the project context"),
            ("plan", "Building the work plan"),
            ("work", "Working through the plan"),
            ("verify", "Verifying the result"),
            ("finalize", "Preparing the response"),
        ],
        "coding": [
            ("understand", "Understanding the request"),
            ("memory", "Checking relevant memory"),
            ("context", "Inspecting the project"),
            ("plan", "Planning the code changes"),
            ("work", "Implementing the changes"),
            ("verify", "Running tests and verifying the result"),
            ("finalize", "Preparing the response"),
        ],
        "lessons": [
            ("understand", "Understanding the learning goal"),
            ("memory", "Checking relevant memory"),
            ("context", "Checking lesson context and constraints"),
            ("work", "Building the lesson"),
            ("verify", "Checking clarity and quality"),
            ("finalize", "Preparing the lesson"),
        ],
        "data_generation": [
            ("understand", "Understanding the generation request"),
            ("context", "Checking the template and schema"),
            ("work", "Generating the item"),
            ("verify", "Auditing and verifying the item"),
            ("finalize", "Saving the verified result"),
        ],
        "image": [
            ("understand", "Understanding the visual request"),
            ("memory", "Checking relevant memory"),
            ("context", "Inspecting visual inputs"),
            ("research", "Researching references and assets"),
            ("blueprint", "Building the design blueprint"),
            ("work", "Creating or editing the visual"),
            ("verify", "Critiquing and verifying the artifact"),
            ("finalize", "Preparing the final artifact"),
        ],
    }
    phases = _WORK_PHASES.get(mode, _WORK_PHASES["general"])
    emit({"type": "work_start", "mode": mode,
          "phases": [{"id": k, "label": v, "state": "pending"} for k, v in phases]})
    rec("work_start", {"mode": mode, "phases": [k for k, _ in phases]})

    def progress(phase: str, state: str = "active", detail: str = ""):
        emit({"type": "progress", "phase": phase, "state": state, "detail": detail})
        rec("progress", {"phase": phase, "state": state, "detail": detail})

    progress("understand", "active")

    append({
        "role": "user",
        "content": user_input,
        "attachments": attachments or None,
        "ts": time.time(),
    }, chat_id)

    # First message establishes the chat contract. If no mode was selected,
    # General is the deterministic default. It can never change mid-chat.
    try:
        memory.lock_chat_mode(chat_id, mode)
    except Exception:
        pass

    # Data Generation mode is intentionally intercepted before the generic
    # model/tool loop. This prevents the 1.5B chat model from free-generating a
    # bulk dataset. The subsystem queues work and calls the model once per item.
    if mode == "data_generation":
        try:
            from data_generation import process_chat
            dg = process_chat(user_input)
            if dg is not None:
                kind = dg.get("kind")
                if kind == "template":
                    message = "Active Data Generation template:\n" + json.dumps(dg.get("template", {}), indent=2, ensure_ascii=False)
                elif kind == "evaluation":
                    message = "Template evaluation:\n" + json.dumps(dg.get("evaluation", dg), indent=2, ensure_ascii=False)
                elif kind == "template_update":
                    message = ("Template updated successfully.\n" + json.dumps(dg.get("template", {}), indent=2, ensure_ascii=False)) if dg.get("ok") else "I could not update the template safely: " + str(dg.get("error") or dg.get("errors"))
                elif kind == "job_created":
                    job = dg.get("job", {})
                    message = (f"Queued data-generation job {job.get('id')} for {job.get('total', 0)} item(s). "
                               "Nothing was bulk-pumped into the model; items will be generated one at a time and audited before acceptance.")
                elif kind == "generate":
                    message = json.dumps(dg, indent=2, ensure_ascii=False)
                elif kind == "status":
                    message = json.dumps(dg, indent=2, ensure_ascii=False)
                else:
                    message = str(dg.get("message") or "Data Generation needs a template and topic.")
                append({"role": "assistant", "content": message, "ts": time.time()}, chat_id)
                emit({"type": "token", "text": message})
                emit({"type": "done"})
                rec("data_generation", {"kind": kind})
                rec("done")
                if run is not None:
                    run.finish("completed" if dg.get("ok", True) else "failed")
                return
        except Exception as e:
            message = f"Data Generation failed safely: {type(e).__name__}: {e}"
            append({"role": "assistant", "content": message, "ts": time.time()}, chat_id)
            emit({"type": "error", "error": message})
            emit({"type": "done"})
            rec("data_generation_error", {"error": str(e)})
            rec("done")
            if run is not None:
                run.finish("failed")
            return

    # Explicit confirmation completes exactly one previously gated action.
    # It never re-routes the confirmation text through the model, preventing
    # ambiguity about which side effect the user approved.
    from pending_actions import get as get_pending, clear as clear_pending, is_confirmation
    pending = get_pending(chat_id)
    if pending and is_confirmation(user_input):
        tool = pending.get("tool")
        args = pending.get("args") or {}
        risk = None
        try:
            from risk_policy import classify_tool
            risk = classify_tool(tool, registry.schema(tool))
            check = registry.validate_args(tool, args)
            if not check.get("ok"):
                raise ValueError(check.get("error", "pending action arguments are no longer valid"))
            result = registry.call(tool, args)
            clear_pending(chat_id)
            result_text = _truncate(json.dumps(result, default=str), MAX_TOOL_RESULT)
            message = f"Confirmed and executed {tool}.\n\n{result_text}"
            append({"role": "assistant", "content": message, "ts": time.time()}, chat_id)
            emit({"type": "risk", "tool": tool, "level": risk.level if risk else "unknown", "action": "confirmed", "reason": "Explicit user confirmation"})
            emit({"type": "tool_result", "name": tool, "summary": result_text[:400], "raw": result_text})
            emit({"type": "token", "text": message})
            emit({"type": "think_end", "elapsed": 0.01})
            emit({"type": "done"})
            rec("confirmed_action", {"tool": tool, "ok": bool(isinstance(result, dict) and result.get("ok"))})
            rec("done")
            if run is not None:
                run.finish("completed" if result.get("ok", True) else "failed")
            return
        except Exception as e:
            clear_pending(chat_id)
            message = f"I could not execute the confirmed action safely: {type(e).__name__}: {e}"
            append({"role": "assistant", "content": message, "ts": time.time()}, chat_id)
            emit({"type": "error", "error": message})
            emit({"type": "done"})
            rec("confirmed_action_error", {"tool": tool, "error": str(e)})
            if run is not None:
                run.finish("failed")
            return

    # Adaptive effort is deterministic and cheap. It controls retrieval depth and
    # verification intensity; it never lowers quality just to save milliseconds.
    progress("understand", "done")
    if mode != "data_generation":
        progress("memory", "active")

    effort = None
    if getattr(__import__("config"), "ADAPTIVE_EFFORT", True):
        from effort import choose as choose_effort
        effort = choose_effort(user_input, mode=mode, has_attachments=bool(attachments), memory_signal=True)
        emit({"type": "effort", "level": effort["level"], "reasons": effort["reasons"]})
        rec("effort", effort)

    recalled = recall(user_input, current_chat_id=chat_id, emit=emit)
    if mode != "data_generation":
        progress("memory", "done")
    if "context" in {k for k, _ in phases}:
        progress("context", "active")

    # ---- central cognitive decision ----
    from decision_engine import decide_request
    decision = decide_request(user_input, attachments, mode)
    emit({"type": "decision", "decision": decision.decision, "confidence": decision.confidence, "reasons": list(decision.reasons)})
    rec("decision", {"decision": decision.decision, "confidence": decision.confidence, "reasons": list(decision.reasons)})
    if "context" in {k for k, _ in phases}:
        progress("context", "done")

    # ---- structured mission planning for substantial work ----
    # The planner owns the sequence; only the current step gets a tool.
    try:
        from plan_engine import run_structured_plan
        planning_input = user_content
        if mode_profile["allow_planning"] and decision.decision == "plan":
            progress("plan", "active")
            emit({"type": "status", "status": "Planning"})
            context_messages = as_messages(load_recent(chat_id=chat_id))[-8:]
            context_text = "\n".join(
                f"{m.get('role','')}: {str(m.get('content',''))[:1200]}"
                for m in context_messages
            )
            ok, final_text, structured_plan = run_structured_plan(
                planning_input, emit, registry, conversation_context=context_text, attachments=attachments,
                rec=rec, cancel_check=cancel_check,
            )
            if structured_plan is not None:
                progress("plan", "done")
                progress("work", "active")
                # A created plan owns the turn. Do not silently fall back to the
                # free-form agent loop after cancellation or incomplete execution;
                # that could perform actions outside the reviewed plan.
                answer = final_text or ("Task completed." if ok else "The task was not completed safely.")
                append({"role": "assistant", "content": answer, "ts": time.time()}, chat_id)
                emit({"type": "token", "text": answer}) if not ok else None
                emit({"type": "think_end", "elapsed": 0.01})
                emit({"type": "done"})
                rec("structured_plan_end", {"plan_id": structured_plan.get("id"), "status": structured_plan.get("status"), "ok": ok})
                if run is not None:
                    run.finish("completed" if ok else structured_plan.get("status", "incomplete"))
                return
    except Exception as e:
        emit({"type": "status", "status": "Returning to normal agent loop"})
        rec("plan_engine_error", {"error": str(e)})

    # ---- build messages FIRST so it's always defined ----
    system_text = build_system_prompt() + "\n\nCHAT MODE (LOCKED): " + mode_profile["label"] + "\n" + mode_profile["prompt"]
    if recalled:
        system_text += "\n\nRELEVANT MEMORY FROM OTHER CHATS (use only when relevant; do not invent):\n" + recalled
    messages: list[dict] = [
        {"role": "system", "content": system_text},
    ]

    history = as_messages(load_recent(chat_id=chat_id))
    if history and history[-1].get("role") == "user":
        history[-1]["content"] = user_content

    # ---- routing ----
    configure_available_tools(registry.names())
    if mode_profile["forced_groups"] is not None:
        if not mode_profile["allow_tools"]:
            routing = {"mode": "chat", "groups": set(), "tools": [], "source": "mode", "elapsed": 0.0}
        else:
            from router import finish_for_mode
            routing = finish_for_mode(set(mode_profile["forced_groups"]), user_input, source="mode:" + mode)
    else:
        routing = route(user_input, history=history, attachments=attachments)
    if decision.decision == "chat":
        routing = {"mode": "chat", "groups": set(), "tools": [], "source": "decision:chat", "elapsed": routing.get("elapsed", 0.0)}

    # General is a per-message router: the workspace mode remains General, but
    # the model is selected from the current request after routing. Specialist
    # modes still constrain capabilities while sharing the same model pool.
    from model_policy import choose_model
    selected_model, model_reason = choose_model(mode=mode, routing=routing, decision=decision)
    emit({"type": "model", "model": selected_model, "reason": model_reason})
    rec("model", {"model": selected_model, "reason": model_reason})
    log_route(user_input, routing)

    emit({
        "type": "route",
        "mode": routing["mode"],
        "groups": sorted(routing["groups"]),
        "source": routing["source"],
        "elapsed": routing["elapsed"],
    })
    rec("route", {
        "mode": routing["mode"],
        "groups": sorted(routing["groups"]),
        "source": routing["source"],
        "elapsed": routing["elapsed"],
    })

    # ---- deterministic modes (no LLM, no tools) ----
    if routing["mode"] in ("canned", "identity"):
        try:
            from capabilities import CAPABILITIES_ANSWER
        except Exception:
            CAPABILITIES_ANSWER = "I can do a lot. Ask me anything specific."

        if routing["mode"] == "canned":
            answer = CAPABILITIES_ANSWER
        else:
            answer = _identity_answer(user_input)

        for chunk in _chunk_text(answer, 40):
            emit({"type": "token", "text": chunk})

        append({"role": "assistant", "content": answer,
                "ts": time.time()}, chat_id)
        progress("work", "done")
        if "verify" in {k for k, _ in phases}: progress("verify", "done")
        progress("finalize", "active")
        progress("finalize", "done")
        emit({"type": "work_end", "status": "completed"})
        emit({"type": "think_end", "elapsed": 0.01})
        emit({"type": "done"})
        rec("deterministic", {"mode": routing["mode"]})
        rec("done")
        if run is not None:
            run.finish("completed")
        return

    # ---- tools by mode ----
    if routing["mode"] == "chat":
        history = _strip_tool_calls(history)
        ollama_tools = None
    elif routing["mode"] == "all":
        ollama_tools = wrap_tool_schemas(registry.schemas)
    else:
        names = set(routing["tools"] or [])
        selected = [s for s in registry.schemas if s["name"] in names]
        ollama_tools = wrap_tool_schemas(selected)

    # ---- recall ----
    if recalled:
        emit({"type": "recall", "text": recalled[:400]})
        rec("recall", {"text": recalled[:400]})
        messages.append({
            "role": "system",
            "content": f"Relevant context from earlier conversations:\n{recalled}",
        })

    # Structured planning is the single planning path. The legacy textual planner
    # is intentionally not injected here because it created two competing plans.

    messages.extend(history)

    think_start = time.time()
    emit({"type": "think_start"})
    rec("think_start")

    assistant_text_total = ""
    retry_done = False
    step = 0

    while step < MAX_TOOL_STEPS:
        if cancel_check and cancel_check():
            progress("work", "done")
            progress("finalize", "active")
            progress("finalize", "done")
            emit({"type": "work_end", "status": "cancelled"})
            emit({"type": "cancelled"})
            emit({"type": "done"})
            rec("cancelled"); rec("done")
            if run is not None:
                run.finish("cancelled")
            return

        text_buf: list[str] = []
        tool_calls: list[dict] = []
        final_message: dict | None = None

        try:
            for event in chat_stream(messages, tools=ollama_tools, model=selected_model):
                if cancel_check and cancel_check():
                    break
                if event["type"] == "text":
                    text_buf.append(event["text"])
                    emit({"type": "token", "text": event["text"]})
                elif event["type"] == "tool":
                    tool_calls.append({"name": event["name"], "args": event["args"]})
                    emit({"type": "tool_call",
                          "name": event["name"], "args": event["args"]})
                elif event["type"] == "done":
                    final_message = event["message"]
        except Exception as e:
            emit({"type": "error",
                  "error": f"model call failed: {type(e).__name__}: {e}"})
            emit({"type": "think_end", "elapsed": round(time.time() - think_start, 2)})
            emit({"type": "done"})
            rec("error", {"error": str(e)}); rec("done")
            if run is not None:
                run.finish("failed")
            return

        text = "".join(text_buf)
        assistant_text_total += text

        assistant_turn: dict = {"role": "assistant", "content": text}
        if tool_calls:
            assistant_turn["tool_calls"] = tool_calls
        assistant_turn["ts"] = time.time()
        append(assistant_turn, chat_id)

        if not tool_calls:
            # under-route retry (once)
            if (ROUTER_UNDER_ROUTE_RETRY
                    and not retry_done
                    and routing["mode"] == "agent"
                    and looks_under_routed(text)):
                retry_done = True
                routing = expand_route(routing, user_input)
                emit({"type": "route_retry",
                      "reason": "under-routed, expanding only the routed capability groups"})
                rec("route_retry", {"reason": "under-routed", "groups": sorted(routing.get("groups") or [])})
                names = set(routing.get("tools") or [])
                selected = [s for s in registry.schemas if s["name"] in names]
                ollama_tools = wrap_tool_schemas(selected)

                if messages and messages[-1].get("role") == "assistant":
                    messages.pop()
                try:
                    from memory import load_all, chat_path
                    turns = load_all(chat_id)
                    if turns and turns[-1].get("role") == "assistant":
                        turns = turns[:-1]
                        with chat_path(chat_id).open("w", encoding="utf-8") as f:
                            for t in turns:
                                f.write(json.dumps(t, ensure_ascii=False) + "\n")
                except Exception:
                    pass

                assistant_text_total = ""
                step = 0
                continue

            elapsed = round(time.time() - think_start, 2)
            emit({"type": "think_end", "elapsed": elapsed})
            emit({"type": "done"})
            rec("think_end", {"elapsed": elapsed}); rec("done")

            if assistant_text_total.strip():
                try:
                    _auto_title(chat_id, user_input, assistant_text_total, emit)
                except Exception:
                    pass

            if run is not None:
                run.finish("completed")
            return

        if final_message is None:
            final_message = {"role": "assistant", "content": text}
            final_message["tool_calls"] = [
                {"function": {"name": t["name"], "arguments": t["args"]}}
                for t in tool_calls
            ]
        messages.append(final_message)

        for tc in tool_calls:
            if cancel_check and cancel_check():
                emit({"type": "cancelled"})
                emit({"type": "think_end",
                      "elapsed": round(time.time() - think_start, 2)})
                emit({"type": "done"})
                rec("cancelled"); rec("done")
                if run is not None:
                    run.finish("cancelled")
                return

            name, args = tc["name"], tc["args"]
            if mode == "image":
                if name in {"image_search", "image_asset_fetch"}:
                    progress("research", "active", name.replace("_", " "))
                elif name == "image_design_blueprint":
                    progress("blueprint", "active", "structuring composition and hierarchy")
                elif name in {"image_project_critique", "image_checkpoint", "image_validate", "image_compare"}:
                    progress("verify", "active", name.replace("_", " "))
                elif name in {"visual_piece_create", "image_project_revision", "image_layer_add", "image_layer_update", "image_compose", "image_compose_from_json", "svg_create", "svg_render"}:
                    progress("work", "active", name.replace("_", " "))
            from risk_policy import classify_tool
            risk = classify_tool(name, registry.schema(name))
            rec("risk_decision", {"tool": name, "level": risk.level, "action": risk.action, "reason": risk.reason})
            emit({"type": "risk", "tool": name, "level": risk.level, "action": risk.action, "reason": risk.reason})
            if risk.requires_confirmation:
                from pending_actions import put
                pending = put(chat_id, name, args, risk.reason, risk.level)
                message = f"This action needs your confirmation before I execute it: {name}. Reason: {risk.reason} Reply 'confirm' to proceed."
                append({"role": "assistant", "content": message, "ts": time.time()}, chat_id)
                emit({"type": "token", "text": message})
                emit({"type": "think_end", "elapsed": round(time.time() - think_start, 2)})
                emit({"type": "done"})
                rec("confirmation_required", {"pending_id": pending["id"], "tool": name, "risk": risk.level})
                rec("done")
                if run is not None:
                    run.finish("needs_confirmation")
                return
            t_tool = time.time()
            result = registry.call(name, args)
            tool_elapsed = round(time.time() - t_tool, 2)
            # SVG creation has an internal JSON spec but the useful user-facing
            # artifact is the generated SVG source. Give the model the source
            # directly so it can return a real ```svg``` block instead of echoing
            # the construction JSON.
            if name == "svg_create" and isinstance(result, dict) and result.get("ok") and result.get("svg"):
                result_str = (
                    "SVG created successfully.\n"
                    f"Path: {result.get('path', '')}\n"
                    "Generated SVG source:\n```svg\n"
                    f"{result['svg']}\n```"
                )
            else:
                result_str = _truncate(json.dumps(result, default=str), MAX_TOOL_RESULT)

            emit({
                "type": "tool_result",
                "name": name,
                "summary": result_str[:400],
                "raw": result_str,
            })
            rec("tool_result", {
                "name": name,
                "ok": bool(isinstance(result, dict) and result.get("ok")),
                "summary": result_str[:400],
                "elapsed": tool_elapsed,
            })

            # ---- artifacts ----
            try:
                from config import TRACK_ARTIFACTS
                if TRACK_ARTIFACTS and isinstance(result, dict):
                    from artifacts import register as _register_artifact
                    _register_artifact(name, result,
                                       run_id=getattr(run, "run_id", None))
            except Exception:
                pass

            # ---- research ----
            try:
                from config import TRACK_RESEARCH
                if TRACK_RESEARCH and isinstance(result, dict):
                    from research import capture as _capture_research
                    _capture_research(name, result,
                                      chat_id=chat_id,
                                      run_id=getattr(run, "run_id", None))
            except Exception:
                pass

            append({"role": "tool", "name": name, "content": result_str,
                    "ts": time.time()}, chat_id)
            messages.append({"role": "tool", "name": name, "content": result_str})

            # Deterministic presentation for SVG creation. Small local models can
            # still echo the tool's internal JSON arguments even when the tool
            # result contains the generated SVG. Never expose that construction
            # payload when the user asked for the SVG itself.
            if name == "svg_create" and isinstance(result, dict) and result.get("ok") and result.get("svg"):
                svg_source = str(result["svg"]).strip()
                presentation = f"```svg\n{svg_source}\n```"
                emit({"type": "token", "text": presentation})
                append({"role": "assistant", "content": presentation,
                        "ts": time.time()}, chat_id)
                assistant_text_total += presentation
                progress("work", "done")
                if "verify" in {k for k, _ in phases}: progress("verify", "done")
                progress("finalize", "active")
                progress("finalize", "done")
                emit({"type": "work_end", "status": "completed"})
                elapsed = round(time.time() - think_start, 2)
                emit({"type": "think_end", "elapsed": elapsed})
                emit({"type": "done"})
                rec("artifact_presentation", {"kind": "svg", "path": result.get("path", "")})
                rec("think_end", {"elapsed": elapsed}); rec("done")
                if run is not None:
                    run.finish("completed")
                return

        step += 1

    progress("work", "done")
    if "verify" in {k for k, _ in phases}: progress("verify", "active", "maximum tool steps reached")
    progress("finalize", "active")
    progress("finalize", "done")
    emit({"type": "work_end", "status": "incomplete"})
    emit({"type": "error", "error": "max tool steps reached"})
    emit({"type": "think_end", "elapsed": round(time.time() - think_start, 2)})
    emit({"type": "done"})
    rec("error", {"error": "max steps"}); rec("done")
    if run is not None:
        run.finish("failed")


# ============================================================
# CLI
# ============================================================

def run_cli() -> None:
    from rich.console import Console
    from rich.panel import Panel
    console = Console()
    console.print(Panel.fit(
        f"[bold]{AGENT_NAME}[/bold] — model: {MODEL}\n"
        f"tools: {', '.join(registry.names())}\n"
        f"[dim]type /exit to quit[/dim]",
        border_style="blue",
    ))
    while True:
        try:
            user_input = console.input("\n[bold green]you>[/bold green] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[dim]bye[/dim]")
            return
        if not user_input:
            continue
        if user_input in ("/exit", "/quit"):
            return
        try:
            run_turn(user_input)
        except Exception as e:
            console.print(f"[red]error: {type(e).__name__}: {e}[/red]")


run = run_cli