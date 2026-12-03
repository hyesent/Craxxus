"""Agent-facing wrapper around WebCrawler."""

import concurrent.futures
import hashlib
import time
from pathlib import Path

from config import CACHE_DIR

from .core import CrawlerConfig, WebCrawler
from .summarizer import summarize


CRAWL_CACHE = CACHE_DIR / "crawls"
CRAWL_CACHE.mkdir(parents=True, exist_ok=True)

MAX_PAGES_LIMIT = 20
MAX_DEPTH_LIMIT = 3
DEFAULT_TIMEOUT = 60
MAX_PREVIEW_CHARS = 1500


def web_crawl(
    url: str,
    max_pages: int = 5,
    depth: int = 1,
    same_domain: bool = True,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict:
    """
    Crawl a site starting at `url` and save pages locally.

    Use when you need MULTIPLE pages from the same site.
    For a SINGLE page, use web_fetch instead (much faster).
    """
    # --- validate url first ---
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "url must start with http:// or https://"}

    # --- clamp everything ---
    try:
        max_pages = int(max_pages)
        depth = int(depth)
        timeout = int(timeout)
    except (TypeError, ValueError) as e:
        return {"ok": False, "error": f"bad numeric arg: {e}"}

    max_pages = max(1, min(max_pages, MAX_PAGES_LIMIT))
    depth = max(0, min(depth, MAX_DEPTH_LIMIT))
    timeout = max(5, min(timeout, 120))

    slug = hashlib.md5(url.encode()).hexdigest()[:10]
    out_dir = CRAWL_CACHE / f"{slug}_{int(time.time())}"
    out_dir.mkdir(parents=True, exist_ok=True)

    def _run():
        cfg = CrawlerConfig(
            start_urls=[url],
            output_dir=str(out_dir),
            max_pages=max_pages,
            max_depth=depth,
            same_domain_only=same_domain,
            delay=0.5,
            timeout=15,
            respect_robots=True,
            save_html=False,
            save_text=True,
            save_metadata=True,
            state_file=f"state_{slug}.json",
        )
        WebCrawler(cfg).crawl()

    t0 = time.time()
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
            fut = ex.submit(_run)
            fut.result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        return {
            "ok": False,
            "error": f"crawl timed out after {timeout}s",
            "partial_dir": str(out_dir),
        }
    except Exception as e:
        return {
            "ok": False,
            "error": f"crawl failed: {type(e).__name__}: {e}",
            "partial_dir": str(out_dir),
        }

    elapsed = round(time.time() - t0, 1)
    pages = summarize(out_dir)

    if not pages:
        return {
            "ok": True,
            "count": 0,
            "note": "crawl finished but produced no pages",
            "dir": str(out_dir),
            "elapsed": elapsed,
        }

    preview = pages[0].get("preview", "")[:MAX_PREVIEW_CHARS]

    return {
        "ok": True,
        "count": len(pages),
        "elapsed": elapsed,
        "dir": str(out_dir),
        "pages": [
            {"url": p["url"], "title": p["title"], "text_path": p["text_path"]}
            for p in pages
        ],
        "preview": preview,
        "hint": "Use fs_read(text_path) for full text of any page.",
    }


TOOLS = {
    "web_crawl": {
        "fn": web_crawl,
        "schema": {
            "name": "web_crawl",
            "description": (
                "Crawl a website starting from a URL and save its pages. "
                "Returns a summary (page list, titles, paths) plus a preview. "
                "Use ONLY when you need MULTIPLE pages from the same site. "
                "For a SINGLE page, use web_fetch instead — it is much faster."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Starting URL (must start with http:// or https://).",
                    },
                    "max_pages": {
                        "type": "integer",
                        "description": "How many pages to crawl, 1-20. Default 5.",
                    },
                    "depth": {
                        "type": "integer",
                        "description": "Link depth to follow, 0-3. Default 1.",
                    },
                    "same_domain": {
                        "type": "boolean",
                        "description": "Stay on the same domain. Default true.",
                    },
                },
                "required": ["url"],
            },
        },
    },
}