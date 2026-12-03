# Craxxus Change Log

## Current baseline

This build consolidates the recent agent-core work into one coherent execution system.
The project currently loads 213 tools and uses three model roles: the default conversation
model, the coding specialist, and the 3B agent/tool-calling model.

## Agent-core fixes

- Added a central request decision layer: `chat`, `tool`, or `plan`.
- Replaced the old plan-trigger-only heuristic with mode-aware task classification.
- Added a centralized action-risk policy covering read-only, reversible, external,
  destructive, irreversible, and unknown actions.
- Risk policy is enforced for both direct tool calls and structured-plan execution.
- Destructive/external/irreversible actions require explicit confirmation.
- Confirmation is persisted with the exact tool and arguments; the confirmation response
  executes only that stored action instead of being reinterpreted by the model.
- Unknown tools default to verification rather than silent trust.
- Reasoning-only plan steps remain valid and are not mistaken for blocked tool calls.
- Existing crash-safe execution intent, execution-uncertain state, bounded retries,
  adaptive replanning, immutable completed steps, and resume behavior are preserved.
- Mode behavior now feeds the decision layer rather than only changing tool groups.
- Conversation mode explicitly prevents agentic execution.
- Planning mode favors structured execution for actionable requests.
- Coding and Image Studio modes favor staged execution for substantial work.

## Testing

The current regression suite contains 29 passing tests covering:

- tool exceptions and malformed execution
- verification confidence
- execution-intent persistence
- interrupted-plan recovery
- confirmation and non-duplication behavior
- plan ID safety
- adaptive replanning and user updates
- direct-vs-plan decisions
- action-risk classification
- pending confirmation transactions
- router behavior

The project also passes Python compilation and loads all 213 registered tools.

## Documentation cleanup

Historical agent notes were consolidated into this file and `flow.md`. The old separate
`adaptive_judgment.md`, `audit_next.md`, `fixes_applied.md`, and `social_intelligence.md`
notes are intentionally removed from the distribution to keep the project documentation
small and current. `README.md` remains the main project overview.

## Data Generation mode

Added a dedicated `data_generation` mode. It is intentionally separate from Lessons and uses the normal 1.5B model only for bounded, single-item generation and template review.

- Template is persisted and versioned under `data_generation/template.json`.
- Bulk requests create a persistent queue of item specifications; they do not send the whole dataset to the model.
- The worker processes at most one item per scheduled interval.
- Each item follows: generate → parse → deterministic schema audit → one bounded repair → final audit → deterministic calculation verification (when declared) → visual validation/build (when declared) → persist.
- Unexpected fields, missing required fields, wrong types, and topic mismatch are rejected.
- Chat can show, evaluate, restructure/update, queue, and inspect generation status.
- UI exposes a hardcoded Data Generation hint asking for the template and topic.
- API endpoints expose queue creation and status without bypassing the same queue.
- Templates can declare deterministic arithmetic checks so numeric answers are verified outside the model.
- Templates can declare structured SVG visuals with required labels; Craxxus validates and builds the SVG artifact rather than trusting model-produced SVG source.
- Templates can declare an SVG `output_field` alongside the structured `spec_field`. Craxxus builds the verified SVG, embeds the exact SVG source into that schema-declared JSON field, and also preserves the standalone SVG artifact. The artifact manifest records the output field and SHA-256 so embedded content and artifact provenance can be checked.

## Validation

The current focused regression suite contains 41 passing tests, including the existing agent/risk/planning/router/social suites plus Data Generation coverage.

## Architecture pass — dynamic General + categorized global memory

- General is now a message-level router rather than a model-bound mode.
- Simple General messages stay on `qwen2.5:1.5b`; tool/planning requests escalate to `refinedneuro/refinedtoolcallv5-3b`.
- Coding remains a specialist workspace; the existing 3B orchestrator can delegate code-level generation to `qwen2.5-coder:1.5b`.
- Conversation, Lessons, and Data Generation retain their constrained 1.5B workflows.
- Image Studio and Planning retain deliberate 3B orchestration.
- Under-route recovery expands only the already-selected capability groups; it never exposes the entire registry.
- `SMART_ROUTING=false` also falls back to deterministic narrow routing rather than `all` tools.
- Memory is global across chats and modes, with deterministic categories for preferences, identity, projects, technical, coding, lessons, data generation, visual, workflows, constraints, decisions, memory, and conversation.
- Memory retrieval remains bounded before model injection; local storage can retain the full archive without dumping it into the 1.5B context.
- Memory catalog metadata is included in backups.


## Memory search optimization
- Added `memory_index.py`: derived SQLite/FTS5 accelerator for global memory.
- Recall now uses multiple bounded searches (exact phrase, lexical FTS, category/metadata) and reranking.
- Strong exact/lexical hits short-circuit extra work.
- Added a small TTL/LRU query cache for repeated retrievals.
- JSONL remains the durable source; SQLite is rebuildable.
- Semantic embedding recall is explicitly opt-in and off by default, preventing unexpected model downloads/warmups.
- Added regression tests and stress-tested 50,000 indexed memories.

## Image Studio Creative Intelligence — 2026-10-03

Added an additive visual-creation layer on top of the existing Image Studio workspace.

### New capabilities
- `image_search` — web image/reference search without automatically downloading assets.
- `image_asset_fetch` — import selected web images into a local asset library with source URL, content type, byte size, SHA-256, and fetch timestamp provenance.
- `image_design_blueprint` — deterministic structured blueprint for artifact type, style, hierarchy, grid, margins, typography, color strategy, and layer roles.
- `visual_piece_create` — deterministic small SVG components (circle, square, diamond, spark, divider, badge, dots), with PNG rendering when CairoSVG is available.
- `image_project_critique` — structural composition QA for bounds, text overlap, empty text, tiny text, and missing headline/brand roles.
- `image_project_revision` — targeted layer revision by exact/unique layer name or ID, preserving unrelated layers.

### Workflow
Image Studio now encourages:
`understand → research → blueprint → create/edit → critique → verify → export`

The existing image, SVG, vision, OCR, media, project, layer, typography, effects, checkpoint, and export tools remain available.

### Routing
Image-specific requests are still group-routed. The 3B agent is given only the relevant visual tools rather than the entire registry. Natural targeted-edit language such as “tweak the headline” routes to `image_project_revision`.
