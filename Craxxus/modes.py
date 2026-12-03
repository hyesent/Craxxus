"""Craxxus top-level chat modes.

Modes are UX-level operating profiles, not individual tools. Capabilities such as
web research and data work remain available inside the appropriate mode.
"""

MODE_PROFILES = {
    "general": {
        "label": "General",
        "description": "Everyday assistance; normal routing decides when tools are needed.",
        "model_key": "MODEL",
        "allow_tools": True,
        "allow_planning": True,
        "forced_groups": None,
        "risk_profile": "general",
        "prompt": "Be a capable everyday assistant. Adapt to the user's intent and use tools only when they materially help.",
    },
    "conversation": {
        "label": "Conversation",
        "description": "Natural, warm conversation with no agentic tool loop.",
        "model_key": "MODEL",
        "allow_tools": False,
        "allow_planning": False,
        "forced_groups": set(),
        "risk_profile": "conversation",
        "prompt": "Focus on natural, warm, context-aware conversation. Do not turn ordinary conversation into a plan or tool task. Adapt when the user changes direction.",
    },
    "planning": {
        "label": "Planning",
        "description": "Deliberate multi-step work, research, web, files, and execution.",
        "model_key": "AGENT_MODEL",
        "allow_tools": True,
        "allow_planning": True,
        "forced_groups": None,
        "risk_profile": "planning",
        "prompt": "Act as Craxxus's deliberate task planner. Break substantial work into concrete steps, execute only the current step, observe results, adapt the plan, and validate the outcome.",
    },
    "coding": {
        "label": "Coding",
        "description": "Software development, debugging, testing, and project work.",
        "model_key": "AGENT_MODEL",
        "allow_tools": True,
        "allow_planning": True,
        "forced_groups": {"code", "code_project", "code_quality", "git", "build", "files", "search", "python"},
        "risk_profile": "coding",
        "prompt": "Focus on software engineering. Inspect before changing code, use the coding specialist for code-level work when appropriate, test changes, and verify the result.",
    },
    "data_generation": {
        "label": "Data Generation",
        "description": "Template-driven, audited, one-item-at-a-time data generation with queued bulk jobs.",
        "model_key": "MODEL",
        "allow_tools": False,
        "allow_planning": False,
        "forced_groups": set(),
        "risk_profile": "data_generation",
        "prompt": "Data Generation mode is template-first. Never free-generate a bulk dataset in chat. Use the active template as a strict schema; generation happens as queued one-item jobs, followed by deterministic validation and bounded audit/repair. Ask for the template and topic when they are missing.",
    },
    "lessons": {
        "label": "Lessons",
        "description": "Generate structured educational lessons from a topic and saved template.",
        "model_key": "MODEL",
        "allow_tools": False,
        "allow_planning": False,
        "forced_groups": set(),
        "risk_profile": "lessons",
        "prompt": "Generate clear, age-appropriate educational material from the user's topic. Follow the active lesson template and keep the result structured, useful, and ready to teach.",
    },
    "image": {
        "label": "Image Studio",
        "description": "Image, SVG, visual design, and image-workspace workflows.",
        "model_key": "AGENT_MODEL",
        "allow_tools": True,
        "allow_planning": True,
        "forced_groups": {"image_workspace", "media", "vision", "ocr", "svg", "files", "python"},
        "risk_profile": "image",
        "prompt": "Act as a visual creative director with a strict grounding policy. First understand artifact, purpose, style, content, and constraints. Separate OBSERVED/SOURCED facts from INFERENCES and CREATIVE DECISIONS. Never invent what an image contains, what a reference says, who owns an asset, source details, dimensions, text, brand facts, or visual properties that were not inspected or explicitly provided. For substantial work, create a design blueprint. Use web/image search for useful references or assets when appropriate, record provenance, and distinguish references from reusable assets and user-provided material. When visual facts matter, create an evidence packet, check for conflicts, and run a grounding audit before final claims. If evidence is missing or conflicting, inspect the source or say unknown rather than guessing. Create small missing visual pieces procedurally when useful, compose with persistent layers, and preserve layer identity. Inspect and critique the result, fix structural problems, then export. When the user says tweak/change this, make a targeted revision to the existing layer/component instead of regenerating the whole design. Keep existing tools available and prefer deterministic tools for precise operations.",
    },
}

DEFAULT_MODE = "general"


def normalize_mode(mode: str | None) -> str:
    m = (mode or DEFAULT_MODE).strip().lower().replace(" ", "_")
    aliases = {"images": "image", "image_studio": "image", "lesson": "lessons", "data": "data_generation", "data_gen": "data_generation", "generation": "data_generation", "chat": "conversation"}
    m = aliases.get(m, m)
    return m if m in MODE_PROFILES else DEFAULT_MODE


def profile(mode: str | None) -> dict:
    return MODE_PROFILES[normalize_mode(mode)]


def public_modes() -> list[dict]:
    return [
        {"id": k, "label": v["label"], "description": v["description"]}
        for k, v in MODE_PROFILES.items()
    ]
