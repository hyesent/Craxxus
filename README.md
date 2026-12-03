# STATUS : LIVE (STILL UNDER DEVELOPMENT)

# Craxxus

A personal, local-first AI agent. Free forever, no DB, no cloud.

Craxxus chats, reads and writes files, searches and crawls the web,
creates SVGs and images, runs Python, handles archives and documents,
remembers across sessions, and shows you everything it does in a
dashboard — all running on your machine, on a small open model.

Built for one person. Mine. But it works for anyone who wants the same.

---

## What it does

**Chat**
- Streaming replies with a native desktop window
- Markdown, syntax-highlighted code blocks, clickable links
- Collapsible thought box per reply: plan, tool calls, args, results
- Multiple chats with auto-generated titles
- Search across every message you've ever exchanged

**Tools (213)** — grouped by what they do, and only the relevant group
is loaded per turn (see Smart Routing below):

- Filesystem — read, write, list, move, delete
- Web — search, fetch, crawl
- SVG — create, render, preview
- Python — evaluate, run scripts that produce files
- Archives — zip, tar, create, extract, inspect
- Documents — pdf, docx, xlsx, csv
- Memory — index files, semantic search, remember
- OCR — extract text from images
- Images — metadata, screenshots
- System — clipboard, notifications, machine stats
- Macros — save and replay multi-step actions

**Dashboard**
- Overview: activity summary, recent runs, quick stats
- Runs: every turn Craxxus takes, with full timeline, tool calls,
  events, files touched, errors, and final output
- Projects: group chats and files by topic
- Research: every source the agent read, with snippets
- Artifacts: every file Craxxus generated, with preview and metadata
- Files: browse ~/.myai/files
- Memory: view and edit what Craxxus has indexed
- Tools: registry viewer with usage stats per tool
- Activity: chronological feed of everything Craxxus did
- Settings: model, routing, retention, feature toggles

**Smart Routing**
Every message goes through a two-pass router. Pass 1 is a tiny LLM
call that decides which tool groups are needed. Pass 2 loads only
those tools. "hi" takes ~3 seconds instead of ~60.

**Attachments**
Drag, paste, or click to attach images, PDFs, archives, anything up
to 100 MB. Craxxus sees the file path in the conversation and picks
the right tool (OCR, extract, summarize, unpack).

**Backup & Restore**
Full backup of ~/.myai as JSON (greppable, human-readable) or ZIP
(small, fast). Import accepts either. Chat export as JSON or Markdown.

---

## Install

**Prerequisites**
- Python 3.10+
- Ollama installed and running (https://ollama.com)
- Edge WebView2 runtime (already on Windows 10/11)
- ~3 GB free disk (model + sandbox venv)

**Steps**

    # 1. install Python deps
    pip install -r requirements.txt

    # 2. pull a model
    ollama pull qwen2.5:1.5b

    # 3. one-time sandbox venv (for python_run)
    python -m venv $HOME/.myai/sandbox/venv
    & "$HOME/.myai/sandbox/venv/Scripts/pip.exe" install `
        drawsvg Pillow matplotlib numpy requests

    # 4. run
    python main.py ui       # desktop window
    python main.py chat     # terminal
    python main.py tools    # list tools

---

## Layout

    Craxxus/                code (this repo)
    ~/.myai/                runtime data — everything of mine

The repo is disposable; the state directory is not. Back it up.

    ~/.myai/
      chats/                 per-chat JSONL files + index.json
      files/                 everything the agent creates or you drop in
      cache/                 crawls, fetched pages, search results
      runs/                  per-turn event logs
      research/              sources extracted from web tools
      index/                 semantic memory (vectors + metadata)
      sandbox/venv/          isolated Python env for python_run
      projects.json          project groupings
      artifacts.json         tagged generated files
      activity.jsonl         chronological feed
      macros.json            saved routines
      settings.json          user overrides for config.py
      router_log.jsonl       every routing decision
      backups/               exported backups

---

## How it works

    user message
        │
        ▼
    decision layer
      chat / one tool / structured plan
        │
        ├──────── chat ────────► responder
        │
        ├──────── tool ────────► smart router → risk policy → tool
        │
        └──────── plan ────────► planner → one scoped tool per step
                                      │
                              execute → observe → verify
                                      │
                              recover / replan / confirm
                                      │
                              final success verification

Every meaningful execution is captured in the run trace. Persistent plans
survive interruption; uncertain or risky actions are gated rather than silently
repeated. See `flow.md` for the detailed execution contract and `change.md`
for the current architecture changes.

---

## Modes

- **General** — normal routing and adaptive execution.
- **Conversation** — natural conversation; no agentic tool loop.
- **Planning** — deliberate multi-step work and verification.
- **Coding** — software development, testing, and project workflows.
- **Lessons** — structured educational responses.
- **Data Generation** — template-first, queued, one-item-at-a-time data generation with per-item audit and bounded repair.
- **Image Studio** — visual design and image-workspace workflows.

Modes are behavior profiles, not separate models.

## Configuration

Everything has a sensible default in `config.py`. Anything you change
from the dashboard's Settings page is written to `~/.myai/settings.json`
and overrides the default at startup. Delete that file to reset.

Key settings:
- `MODEL` — Ollama model name
- `SMART_ROUTING` — True: route tools. False: always send all (slow)
- `AUTO_RECALL` — search past chats for context. Off by default for speed
- `INDEX_TURNS` — auto-index every message. Off by default
- `AUTO_TITLE` — generate chat titles with the model
- `RUN_RETENTION_DAYS` — 0 = keep forever; N = auto-prune
- `MAX_UPLOAD_BYTES` — 100 MB default

---

## Speed tips

- **Small model is the ceiling.** Qwen2.5-1.5B works. Qwen2.5-3B or
  Llama-3.2-3B is noticeably better at tool-calling if you have RAM
  and bandwidth.
- **First turn of a session is slow.** Ollama loads the model into RAM.
  Subsequent turns are fast.
- **If "hi" is slow,** check `~/.myai/router_log.jsonl`. If the mode
  is `agent`, the router over-classified. Edit `prompts.py` examples.
- **If tools misfire,** the model is too small. Switch to 3B.

---

## Data & privacy

- Nothing leaves your machine except what Craxxus fetches when you ask
  it to (search, fetch, crawl) and the Ollama model download.
- No telemetry, no accounts, no cloud.
- Everything under `~/.myai/` is yours. Open it, grep it, delete it.

---

## Recovery

If something breaks:
- Chat logs: `~/.myai/chats/chat_<id>.jsonl` — plain JSONL
- Run logs: `~/.myai/runs/<id>.jsonl` — every event in order
- Router decisions: `~/.myai/router_log.jsonl`
- Backup: dashboard → Settings → Backup, or `~/.myai/backups/`
- Full reset: delete `~/.myai/`, reinstall, re-pull model

---

## Known limitations

- Model quality is the bottleneck. A 1.5B model will occasionally
  route wrong, call the wrong tool, or ignore instructions. Retries
  and heuristics mitigate; switching to 3B solves.
- Tool call JSON shape varies slightly between Ollama model versions.
  Tested with Qwen2.5 and Llama 3.2.
- Web crawl respects robots.txt and rate-limits, but is not anonymous.
  Don't crawl sites you wouldn't visit yourself.
- Sandbox runs Python in an isolated directory with scrubbed env,
  but is not a security boundary. Don't run untrusted code.
- No voice input/output yet. No mobile app. No multi-user.

---

## Built for one person

This is not a product. It's my agent, on my machine, with my tools,
for my use. If you fork it, make it yours — the tools directory is
where everything interesting lives, and adding one is one file.

The registry picks up anything that exports a `TOOLS` dict with a
`fn` and a `schema`. Drop a file in, restart, it's live.

---

*Craxxus is named after the character. He works alone.*
## Fast multi-pass memory retrieval

Craxxus keeps the durable JSONL memory catalog, plus a derived local SQLite search index. On recall it uses several bounded passes: exact phrase, FTS lexical retrieval, category/metadata retrieval, deterministic reranking, and a small context fetch. Results are deduplicated and capped before reaching the model. Strong lexical matches short-circuit the remaining expensive work, and repeated queries are served from a small in-process cache.

Semantic embedding recall is **opt-in** (`SEMANTIC_RECALL=false` by default), so ordinary chats do not download or warm an embedding model. The SQLite index is disposable and can be rebuilt from `memory/catalog.jsonl`.

This makes memory search local, cross-chat, bounded, and fast without adding another model to the normal response path.

## Routing and memory architecture

General is the default message-level orchestrator. It can use the three installed models according to the current request instead of being tied to one model. Specialist modes remain constrained workspaces. All modes share global categorized memory; retrieval is bounded before context reaches the small models. Tool routing remains capability-first and never falls back to the entire tool registry.
### Image Studio creative intelligence

Image Studio includes persistent projects/layers plus a visual-director workflow: web image/reference search, provenance-aware asset import, deterministic design blueprints, small procedural SVG/PNG design pieces, structural visual critique, and targeted layer revisions. Existing image/SVG/vision/editing tools remain available.

