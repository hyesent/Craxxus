"""Facts — structured memories about the owner."""

from persona import (
    add_fact, list_facts, get_fact, delete_fact, delete_category,
)


TOOLS = {
    "fact_add": {
        "fn": add_fact,
        "schema": {
            "name": "fact_add",
            "description": (
                "Save a fact about the owner that will be remembered across all chats. "
                "Use when the owner says 'remember that...' or states something "
                "personal/durable (name, preference, project, relationship, goal). "
                "Categories: identity, preferences, projects, people, goals, tools, notes."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string",
                                 "description": "identity, preferences, projects, people, goals, tools, notes"},
                    "key": {"type": "string", "description": "Short key, e.g. 'editor' or 'sister_name'."},
                    "value": {"type": "string", "description": "The fact itself."},
                },
                "required": ["category", "key", "value"],
            },
        },
    },
    "fact_list": {
        "fn": list_facts,
        "schema": {
            "name": "fact_list",
            "description": "List everything you remember about the owner.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "fact_get": {
        "fn": get_fact,
        "schema": {
            "name": "fact_get",
            "description": "Look up a single fact by category and key.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string"},
                    "key": {"type": "string"},
                },
                "required": ["category", "key"],
            },
        },
    },
    "fact_delete": {
        "fn": delete_fact,
        "schema": {
            "name": "fact_delete",
            "description": "Forget a specific fact.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string"},
                    "key": {"type": "string"},
                },
                "required": ["category", "key"],
            },
        },
    },
    "fact_delete_category": {
        "fn": delete_category,
        "schema": {
            "name": "fact_delete_category",
            "description": "Forget everything in a category.",
            "parameters": {
                "type": "object",
                "properties": {"category": {"type": "string"}},
                "required": ["category"],
            },
        },
    },
}