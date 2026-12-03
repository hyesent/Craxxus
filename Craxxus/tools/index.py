"""Semantic memory: embed chunks, search by cosine similarity. No DB."""

import json
import time
from pathlib import Path

from config import FILES_DIR, INDEX_DIR


INDEX_DIR.mkdir(parents=True, exist_ok=True)
VECTORS_PATH = INDEX_DIR / "vectors.npy"
META_PATH = INDEX_DIR / "meta.jsonl"
INDEX_INFO = INDEX_DIR / "index.json"

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100


# ----------------------------------------------------------------- embedder

_embedder = None

def _get_embedder():
    global _embedder
    if _embedder is not None:
        return _embedder
    try:
        from fastembed import TextEmbedding
    except ImportError:
        raise RuntimeError("fastembed not installed: pip install fastembed")
    _embedder = TextEmbedding(model_name=EMBED_MODEL)
    return _embedder


def _embed(texts: list[str]):
    import numpy as np
    model = _get_embedder()
    vecs = list(model.embed(texts))
    return np.array(vecs, dtype="float32")


# ----------------------------------------------------------------- storage

def _load_index():
    import numpy as np
    if VECTORS_PATH.exists():
        vectors = np.load(VECTORS_PATH)
    else:
        vectors = np.zeros((0, 384), dtype="float32")

    metas = []
    if META_PATH.exists():
        for line in META_PATH.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    metas.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return vectors, metas


def _save_index(vectors, metas):
    import numpy as np
    np.save(VECTORS_PATH, vectors)
    with META_PATH.open("w", encoding="utf-8") as f:
        for m in metas:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    INDEX_INFO.write_text(json.dumps({
        "model": EMBED_MODEL,
        "dim": int(vectors.shape[1]) if len(vectors) else 0,
        "count": int(vectors.shape[0]),
        "built_at": time.time(),
    }, indent=2), encoding="utf-8")


# ----------------------------------------------------------------- chunking

def _chunk(text: str) -> list[str]:
    text = text.strip()
    if not text:
        return []
    chunks = []
    i = 0
    while i < len(text):
        chunks.append(text[i:i + CHUNK_SIZE])
        i += CHUNK_SIZE - CHUNK_OVERLAP
    return chunks


# ----------------------------------------------------------------- tools

def index_add(path: str) -> dict:
    """Add a text file (or all text files in a directory) to the index."""
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}

    files: list[Path] = []
    if p.is_file():
        files = [p]
    else:
        for ext in ("*.txt", "*.md", "*.py", "*.json", "*.csv", "*.log"):
            files.extend(p.rglob(ext))

    if not files:
        return {"ok": False, "error": "no indexable text files found"}

    try:
        import numpy as np
        vectors, metas = _load_index()
    except ImportError:
        return {"ok": False, "error": "numpy not installed"}

    new_metas = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, chunk in enumerate(_chunk(text)):
            new_metas.append({
                "source": str(f),
                "chunk_index": i,
                "text": chunk,
                "added_at": time.time(),
            })

    if not new_metas:
        return {"ok": False, "error": "no text extracted"}

    try:
        vecs = _embed([m["text"] for m in new_metas])
    except Exception as e:
        return {"ok": False, "error": f"embedding failed: {type(e).__name__}: {e}"}

    combined_v = np.vstack([vectors, vecs]) if len(vectors) else vecs
    combined_m = metas + new_metas

    _save_index(combined_v, combined_m)

    return {
        "ok": True,
        "files": len(files),
        "chunks_added": len(new_metas),
        "total_chunks": len(combined_m),
    }


def index_search(query: str, k: int = 5) -> dict:
    """Semantic search across indexed content."""
    if not isinstance(query, str) or not query.strip():
        return {"ok": False, "error": "query must be non-empty"}

    try:
        import numpy as np
    except ImportError:
        return {"ok": False, "error": "numpy not installed"}

    vectors, metas = _load_index()
    if len(metas) == 0:
        return {"ok": True, "query": query, "count": 0, "results": [],
                "note": "index is empty. Use index_add first."}

    try:
        k = max(1, min(int(k), 20))
    except (TypeError, ValueError):
        k = 5

    try:
        q_vec = _embed([query])[0]
    except Exception as e:
        return {"ok": False, "error": f"embed failed: {type(e).__name__}: {e}"}

    def norm(v):
        n = np.linalg.norm(v)
        return v / n if n > 0 else v

    q_n = norm(q_vec)
    v_n = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)
    sims = v_n @ q_n

    top_idx = np.argsort(-sims)[:k]
    results = []
    for i in top_idx:
        m = metas[int(i)]
        results.append({
            "score": float(sims[int(i)]),
            "source": m["source"],
            "chunk_index": m["chunk_index"],
            "text": m["text"][:500],
        })

    return {"ok": True, "query": query, "count": len(results), "results": results}


def index_rebuild() -> dict:
    """Delete the index. Next index_add rebuilds from scratch."""
    try:
        if VECTORS_PATH.exists():
            VECTORS_PATH.unlink()
        if META_PATH.exists():
            META_PATH.unlink()
        if INDEX_INFO.exists():
            INDEX_INFO.unlink()
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "note": "index cleared"}


def index_stats() -> dict:
    """Return index size and info."""
    if INDEX_INFO.exists():
        try:
            return {"ok": True, **json.loads(INDEX_INFO.read_text(encoding="utf-8"))}
        except Exception:
            pass
    return {"ok": True, "count": 0, "note": "index empty"}


# ----------------------------------------------------------------- auto-index turns

def index_add_turn(chat_id: str, turn: dict) -> dict:
    """Auto-index one chat turn into global semantic memory.

    Called by memory.append() when INDEX_TURNS is on.
    Skips short or non-message turns.
    """
    role = turn.get("role")
    if role not in ("user", "assistant"):
        return {"ok": True, "skipped": True}

    content = (turn.get("content") or "").strip()
    if len(content) < 20:
        return {"ok": True, "skipped": True}

    try:
        import numpy as np
    except ImportError:
        return {"ok": False, "error": "numpy not installed"}

    vectors, metas = _load_index()

    new_meta = {
        "source": f"chat:{chat_id}",
        "chunk_index": 0,
        "text": content[:1500],
        "added_at": time.time(),
        "role": role,
    }

    try:
        vecs = _embed([new_meta["text"]])
    except Exception as e:
        return {"ok": False, "error": f"embed failed: {type(e).__name__}: {e}"}

    combined_v = np.vstack([vectors, vecs]) if len(vectors) else vecs
    combined_m = metas + [new_meta]

    _save_index(combined_v, combined_m)
    return {"ok": True}


# ----------------------------------------------------------------- schemas

TOOLS = {
    "index_add": {
        "fn": index_add,
        "schema": {
            "name": "index_add",
            "description": (
                "Add a text file or directory of text files to semantic memory. "
                "Use when the user says 'remember this', 'index this folder', or "
                "wants you to be able to search a set of documents later. "
                "Supports .txt .md .py .json .csv .log."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File or directory to index."},
                },
                "required": ["path"],
            },
        },
    },
    "index_search": {
        "fn": index_search,
        "schema": {
            "name": "index_search",
            "description": (
                "Search your semantic memory for content matching a query. "
                "Use when the user asks about something they had you remember earlier, "
                "or to find relevant past content."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "k": {"type": "integer", "description": "Number of results. Default 5."},
                },
                "required": ["query"],
            },
        },
    },
    "index_rebuild": {
        "fn": index_rebuild,
        "schema": {
            "name": "index_rebuild",
            "description": "Clear the semantic index. Only use when the user asks to reset memory.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "index_stats": {
        "fn": index_stats,
        "schema": {
            "name": "index_stats",
            "description": "Report how many chunks are in semantic memory.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
}