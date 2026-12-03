"""Deterministic model-selection policy for Craxxus.

The chat mode describes the workspace; this module decides which of the three
installed models should handle the current message. General is deliberately
message-routed instead of being tied to one model.
"""

from config import MODEL, AGENT_MODEL, CODER_MODEL


def choose_model(*, mode: str, routing: dict, decision: object | None = None) -> tuple[str, str]:
    """Return (model_name, reason) without downloading or probing models."""
    route_mode = routing.get("mode")
    groups = set(routing.get("groups") or ())
    tools = set(routing.get("tools") or ())

    # Conversation and constrained generation modes intentionally stay on the
    # small chat model unless their own subsystem explicitly owns the work.
    if mode in {"conversation", "lessons", "data_generation"}:
        return MODEL, f"mode:{mode}"

    if route_mode in {"canned", "identity", "chat"} and not tools:
        return MODEL, "simple-response"

    # Multi-step planning/tool orchestration belongs to the 3B agent model.
    if route_mode == "agent" or tools or getattr(decision, "decision", None) == "plan":
        return AGENT_MODEL, "agent-orchestration"

    # Kept as an explicit policy hook for future direct coder-only paths. In the
    # current architecture the 3B agent invokes the coder through delegate_code,
    # which is safer because it preserves orchestration and verification.
    if "code" in groups and not tools:
        return CODER_MODEL, "direct-code-specialist"

    return MODEL, "default-chat"
