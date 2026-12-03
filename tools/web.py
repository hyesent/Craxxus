"""Web tools: single-page fetch + search. Complements web_crawl."""

import hashlib
import json
import time
from pathlib import Path

from config import CACHE_DIR


WEB_CACHE = CACHE_DIR / "web"
SEARCH_CACHE = CACHE_DIR / "search"
WEB_CACHE.mkdir(parents=True, exist_ok=True)
SEARCH_CACHE.mkdir(parents=True, exist_ok=True)

MAX_TEXT_CHARS = 8000
SEARCH_TTL_SECONDS = 3600          # 1 hour
FETCH_TTL_SECONDS = 86400          # 1 day


# ---------------------------------------------------------------- helpers

def _cache_path(directory: Path, key: str, ext: str = ".json") -> Path:
    h = hashlib.md5(key.encode()).hexdigest()
    return directory / f"{h}{ext}"


def _fresh(path: Path, ttl: int) -> bool:
    if not path.exists():
        return False
    try:
        return (time.time() - path.stat().st_mtime) < ttl
    except Exception:
        return False


# ---------------------------------------------------------------- fetch

def web_fetch(url: str, force: bool = False) -> dict:
    """Fetch a single URL and return extracted readable text."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "url must start with http:// or https://"}

    cache_file = _cache_path(WEB_CACHE, url)

    if not force and _fresh(cache_file, FETCH_TTL_SECONDS):
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            data["cached"] = True
            return data
        except Exception:
            pass

    try:
        import trafilatura
    except ImportError:
        return {"ok": False, "error": "trafilatura not installed: pip install trafilatura"}

    try:
        downloaded = trafilatura.fetch_url(url)
    except Exception as e:
        return {"ok": False, "error": f"fetch failed: {type(e).__name__}: {e}"}

    if not downloaded:
        return {"ok": False, "error": f"could not fetch {url} (empty response or blocked)"}

    try:
        text = trafilatura.extract(
            downloaded,
            include_comments=False,
            include_tables=True,
            favor_precision=True,
        )
    except Exception as e:
        return {"ok": False, "error": f"extract failed: {type(e).__name__}: {e}"}

    if not text:
        return {"ok": False, "error": f"no readable text found at {url}"}

    # also grab the title cheaply
    title = ""
    try:
        import re
        m = re.search(r"<title[^>]*>(.*?)</title>", downloaded, re.IGNORECASE | re.DOTALL)
        if m:
            title = m.group(1).strip()[:200]
    except Exception:
        pass

    truncated = len(text) > MAX_TEXT_CHARS
    result = {
        "ok": True,
        "url": url,
        "title": title,
        "size": len(text),
        "truncated": truncated,
        "content": text[:MAX_TEXT_CHARS],
    }

    try:
        cache_file.write_text(json.dumps(result), encoding="utf-8")
    except Exception:
        pass

    return result


# ---------------------------------------------------------------- search

def web_search(query: str, max_results: int = 5) -> dict:
    """Search the web via DuckDuckGo. Returns title/url/snippet list."""
    if not isinstance(query, str) or not query.strip():
        return {"ok": False, "error": "query must be a non-empty string"}

    try:
        max_results = int(max_results)
    except (TypeError, ValueError):
        max_results = 5
    max_results = max(1, min(max_results, 10))

    cache_key = f"{query}|{max_results}"
    cache_file = _cache_path(SEARCH_CACHE, cache_key)

    if _fresh(cache_file, SEARCH_TTL_SECONDS):
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            data["cached"] = True
            return data
        except Exception:
            pass

    try:
        from ddgs import DDGS
    except ImportError:
        return {"ok": False, "error": "ddgs not installed: pip install ddgs"}

    try:
        with DDGS() as ddgs:
            raw = list(ddgs.text(query, max_results=max_results))
    except Exception as e:
        return {"ok": False, "error": f"search failed: {type(e).__name__}: {e}"}

    if not raw:
        return {"ok": True, "query": query, "count": 0, "results": []}

    results = []
    for item in raw:
        results.append({
            "title": item.get("title", ""),
            "url": item.get("href") or item.get("url", ""),
            "snippet": item.get("body") or item.get("snippet", ""),
        })

    out = {"ok": True, "query": query, "count": len(results), "results": results}

    try:
        cache_file.write_text(json.dumps(out), encoding="utf-8")
    except Exception:
        pass

    return out


# ---------------------------------------------------------------- schemas

TOOLS = {
    "web_fetch": {
        "fn": web_fetch,
        "schema": {
            "name": "web_fetch",
            "description": (
                "Fetch a SINGLE web page and return its readable text. "
                "Use this whenever the user gives you one specific URL to look at, "
                "or when you have a URL from web_search and want its content. "
                "Fast. For multiple pages on the same site, use web_crawl instead."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Full URL starting with http:// or https://",
                    },
                },
                "required": ["url"],
            },
        },
    },
    "web_search": {
        "fn": web_search,
        "schema": {
            "name": "web_search",
            "description": (
                "Search the web and return a list of results (title, url, snippet). "
                "Use this when the user asks a question you don't know the answer to, "
                "or asks for current/latest information. "
                "After searching, use web_fetch on a promising URL to read the full page."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Search query.",
                    },
                    "max_results": {
                        "type": "integer",
                        "description": "1-10, default 5.",
                    },
                },
                "required": ["query"],
            },
        },
    },
}