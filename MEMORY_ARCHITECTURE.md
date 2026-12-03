# Craxxus Memory + Adaptive Effort Architecture

## Goal

Optimize response time without trading away retrieval quality or verification.

## Retrieval pipeline

1. **Fast precision pass** — exact phrase and local FTS5.
2. **Confidence check** — score + separation from the next candidate.
3. **Deep local pass when needed** — bounded query expansion and category/metadata retrieval.
4. **Merge + rerank** — lexical coverage, exactness, category match, recency, and FTS quality.
5. **Diversity selection** — category limits prevent one memory type from crowding out useful context.
6. **Optional semantic fallback** — only when enabled and lexical retrieval remains insufficient.
7. **Bounded injection** — only a small selected slice enters the model context.

The JSONL catalog remains durable source-of-truth storage. SQLite/FTS5 is a rebuildable accelerator.

## Adaptive effort

Craxxus estimates request complexity using deterministic signals. It can spend more work on multi-step, verification-heavy, attachment-heavy, memory-dependent, or specialist-mode requests. Simple requests stay cheap.

Effort levels do **not** reduce quality gates. They control how much retrieval/planning/verification work is justified.

## User-facing progress

The UI may show safe progress states such as:

- routing
- effort level
- memory search: start / fast / deep / semantic / complete
- planning
- tool execution
- verification

These are operational status messages, not private chain-of-thought.

## Quality rule

Speed is achieved primarily through **early exits, indexing, bounded candidate sets, caching, and selective escalation** — not by lowering relevance thresholds blindly or removing verification.
