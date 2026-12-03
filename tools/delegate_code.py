"""Delegate a coding task to a specialized coding model."""

from config import CODER_ENABLED, CODER_MODEL
from llm import chat_once


def delegate_code(task: str, context: str = "",
                  language: str = "python") -> dict:
    """Send a coding task to the specialized coder model."""
    if not CODER_ENABLED:
        return {
            "ok": False,
            "error": "coder model disabled. Set CODER_ENABLED=true in settings.",
        }
    if not task or not task.strip():
        return {"ok": False, "error": "task required"}

    prompt = f"Language: {language}\nTask: {task.strip()}\n"
    if context:
        prompt += f"\nContext:\n{context[:4000]}"

    messages = [
        {"role": "system",
         "content": ("You are a code generator. Output ONLY the requested code. "
                     "No explanations. No markdown fences. Just the code.")},
        {"role": "user", "content": prompt},
    ]

    try:
        result = chat_once(messages, tools=None, model=CODER_MODEL)
    except Exception as e:
        return {"ok": False,
                "error": f"coder failed: {type(e).__name__}: {e}"}

    code = (result.get("content") or "").strip()

    # strip markdown fences if the coder added them
    if code.startswith("```"):
        lines = code.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        code = "\n".join(lines)

    if not code:
        return {"ok": False, "error": "coder returned empty output"}

    return {
        "ok": True,
        "language": language,
        "task": task.strip()[:200],
        "code": code,
        "model": CODER_MODEL,
    }


TOOLS = {
    "delegate_code": {
        "fn": delegate_code,
        "schema": {
            "name": "delegate_code",
            "description": (
                "Delegate a code-writing task to a specialized coding model. "
                "Use this when you need to write, complete, debug, or refactor code. "
                "Provide a detailed task and any relevant context (existing code, signatures, constraints). "
                "Returns raw code — you decide what to do with it (save, run, review). "
                "Do NOT use this for simple one-liners; write those directly."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {"type": "string",
                             "description": "Detailed description of what code to write."},
                    "context": {"type": "string",
                                "description": "Relevant code or file contents. Optional."},
                    "language": {"type": "string", "description": "Default 'python'."},
                },
                "required": ["task"],
            },
        },
    },
}