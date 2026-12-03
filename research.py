"""
Research sources.

Extracts {url, title, snippet, ts, chat_id, run_id, tool} from web tool
results and appends them to ~/.myai/research/sources.jsonl.

Never rewrites — append-only. Dedup is at read time by URL.
"""

import json
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from config import RESEARCH_DIR


SOURCES_FILE = RESEARCH_DIR / "sources.jsonl"

URL_RE = re.compile(r"https?://[^\s\"'<>)]+", re.IGNORECASE)


# ============================================================
# helpers
# ============================================================

def _append(entry: dict) -> None:
    try:
        with SOURCES_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _walk_urls(obj, out: set[str]) -> None:
    if not obj:
        return
    if isinstance(obj, str):
        for m in URL_RE.findall(obj):
            out.add(m.rstrip(".,;)"))
        return
    if isinstance(obj, list):
        for item in obj:
            _walk_urls(item, out)
        return
    if isinstance(obj, dict):
        for v in obj.values():
            _walk_urls(v, out)


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc
    except Exception:
        return ""


# ============================================================
# capture
# ============================================================

def capture(tool_name: str, result: dict,
            chat_id: str | None = None,
            run_id: str | None = None) -> dict:
    """Extract sources from a tool result and append to the log."""
    if tool_name not in ("web_search", "web_fetch", "web_crawl", "pdf_extract"):
        return {"ok": True, "captured": 0}
    if not isinstance(result, dict) or not result.get("ok"):
        return {"ok": True, "captured": 0}

    captured = 0

    # web_search returns {results: [{url, title, snippet}, ...]}
    if tool_name == "web_search":
        for r in result.get("results", []) or []:
            url = r.get("url", "")
            if not url:
                continue
            _append({
                "ts": time.time(),
                "tool": tool_name,
                "url": url,
                "title": r.get("title", ""),
                "snippet": r.get("snippet", "")[:500],
                "domain": _domain(url),
                "chat_id": chat_id,
                "run_id": run_id,
            })
            captured += 1
        return {"ok": True, "captured": captured}

    # web_fetch returns {url, title, content}
    if tool_name == "web_fetch":
        url = result.get("url", "")
        if url:
            _append({
                "ts": time.time(),
                "tool": tool_name,
                "url": url,
                "title": result.get("title", ""),
                "snippet": (result.get("content") or "")[:500],
                "domain": _domain(url),
                "chat_id": chat_id,
                "run_id": run_id,
            })
            captured += 1
        return {"ok": True, "captured": captured}

    # web_crawl returns {pages: [{url, title, text_path}], preview}
    if tool_name == "web_crawl":
        for p in result.get("pages", []) or []:
            url = p.get("url", "")
            if not url:
                continue
            _append({
                "ts": time.time(),
                "tool": tool_name,
                "url": url,
                "title": p.get("title", ""),
                "snippet": "",
                "domain": _domain(url),
                "chat_id": chat_id,
                "run_id": run_id,
            })
            captured += 1
        return {"ok": True, "captured": captured}

    # pdf_extract: record the file itself as a source
    if tool_name == "pdf_extract":
        path = result.get("path", "")
        if path:
            _append({
                "ts": time.time(),
                "tool": tool_name,
                "url": "",
                "title": Path(path).name,
                "snippet": (result.get("content") or "")[:500],
                "domain": "",
                "path": path,
                "chat_id": chat_id,
                "run_id": run_id,
            })
            captured += 1
        return {"ok": True, "captured": captured}

    return {"ok": True, "captured": 0}


# ============================================================
# read
# ============================================================

def list_sources(limit: int = 200, domain: str | None = None) -> list[dict]:
    if not SOURCES_FILE.exists():
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for line in reversed(SOURCES_FILE.read_text(encoding="utf-8").splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        url = e.get("url", "")
        key = url or e.get("path", "")
        if key in seen:
            continue
        seen.add(key)
        if domain and e.get("domain") != domain:
            continue
        out.append(e)
        if len(out) >= limit:
            break
    return out


def stats() -> dict:
    if not SOURCES_FILE.exists():
        return {"count": 0, "domains": {}}
    count = 0
    domains: dict[str, int] = {}
    seen: set[str] = set()
    for line in SOURCES_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        key = e.get("url") or e.get("path") or ""
        if key in seen:
            continue
        seen.add(key)
        count += 1
        d = e.get("domain", "")
        if d:
            domains[d] = domains.get(d, 0) + 1

    top = dict(sorted(domains.items(), key=lambda kv: -kv[1])[:10])
    return {"count": count, "domains": top}


def clear() -> dict:
    try:
        if SOURCES_FILE.exists():
            SOURCES_FILE.unlink()
    except Exception as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True}