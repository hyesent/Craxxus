# Craxxus cognitive flow

```text
NEW CHAT
  ↓
MODE CARDS
  ↓
No selection → GENERAL
  ↓
CHAT MODE IS ESTABLISHED
  ↓
┌─────────────────────────────────────────────────────────┐
│ GENERAL                                                 │
│ Every message is independently classified and routed.   │
└─────────────────────────────────────────────────────────┘
  ↓
MESSAGE INTENT
  ↓
DECISION (chat / tool / plan)
  ↓
CAPABILITY GROUPS
  ↓
EXACT TOOL SELECTION
  ↓
MODEL POLICY
  ├── simple response → qwen2.5:1.5b
  ├── orchestration/tool/plan → refinedtoolcallv5-3b
  └── code generation → qwen2.5-coder:1.5b via coder delegation
  ↓
RISK POLICY
  ↓
EXECUTE
  ↓
VERIFY / OBSERVE
  ↓
FINAL RESPONSE
```

## Specialist workspaces

- **Conversation** — natural conversation; no agentic tool loop.
- **Planning** — deliberate multi-step execution.
- **Coding** — software engineering; 3B orchestration + coder specialist.
- **Lessons** — constrained educational generation.
- **Data Generation** — template-first queued one-item generation with deterministic audits, calculations, and SVG validation/embedding.
- **Image Studio** — visual workspace and artifact workflows.

A specialist mode can use the same global memory and can hand work to an appropriate capability/model without changing the chat's selected mode.

## Memory

```text
ALL CHATS / ALL MODES
        ↓
LOCAL MEMORY CATALOG
        ↓
categories + timestamps + source chat + source mode
        ↓
relevance / category filtering
        ↓
small bounded context slice
        ↓
current model
```

The archive remains local and can be large. Only a small relevant slice is injected into the model. No embedding model is downloaded merely because memory recall is enabled.

## Tool exposure invariant

The model never receives the entire tool registry as an under-route fallback. Routing proceeds:

`capability → group → exact tools`.

If a route needs recovery, only the selected capability groups are expanded.
