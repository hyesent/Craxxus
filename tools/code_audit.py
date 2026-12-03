"""Registered code-audit tool backed by Craxxus's audit engine."""
from audit import audit_code

TOOLS = {
    "audit_code": {
        "fn": audit_code,
        "schema": {
            "name": "audit_code",
            "description": "Audit code against a stated task and return pass, fail, or unknown findings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {"type": "string"},
                    "code": {"type": "string"},
                    "model": {"type": "string"},
                },
                "required": ["task", "code"],
            },
        },
    }
}
