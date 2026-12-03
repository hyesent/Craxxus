"""
Simple web crawler that saves pages to local storage.
Standalone — no dependency on the rest of Craxxus.
"""

import hashlib
import json
import logging
import os
import re
import time
from urllib.parse import urljoin, urlparse, urldefrag
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup


# ---------------- Config ----------------
class CrawlerConfig:
    def __init__(
        self,
        start_urls,
        output_dir="./crawl_output",
        max_pages=100,
        max_depth=3,
        same_domain_only=True,
        delay=1.0,
        timeout=15,
        user_agent="CraxxusCrawler/1.0",
        respect_robots=True,
        save_html=False,
        save_text=True,
        save_metadata=True,
        state_file="crawl_state.json",
        allowed_extensions=None,
    ):
        self.start_urls = start_urls
        self.output_dir = output_dir
        self.max_pages = max_pages
        self.max_depth = max_depth
        self.same_domain_only = same_domain_only
        self.delay = delay
        self.timeout = timeout
        self.user_agent = user_agent
        self.respect_robots = respect_robots
        self.save_html = save_html
        self.save_text = save_text
        self.save_metadata = save_metadata
        self.state_file = state_file
        self.allowed_extensions = allowed_extensions


# ---------------- Crawler ----------------
class WebCrawler:
    def __init__(self, config: CrawlerConfig):
        self.cfg = config
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": config.user_agent})

        self.visited = set()
        self.queue = []            # list of (url, depth)
        self.robots_cache = {}
        self.pages_saved = 0
        self.stats = {"fetched": 0, "failed": 0, "robots_blocked": 0}
        self.log = self._setup_logger()

        os.makedirs(config.output_dir, exist_ok=True)
        self._load_state()

    # ---------- setup ----------
    def _setup_logger(self):
        logger = logging.getLogger(f"crawler.{id(self)}")
        if not logger.handlers:
            logger.setLevel(logging.WARNING)   # quiet by default
        return logger

    def _load_state(self):
        path = os.path.join(self.cfg.output_dir, self.cfg.state_file)
        if os.path.exists(path):
            try:
                with open(path) as f:
                    state = json.load(f)
                self.visited = set(state.get("visited", []))
                self.queue = [tuple(x) for x in state.get("queue", [])]
                self.pages_saved = state.get("pages_saved", 0)
            except Exception:
                pass

    def _save_state(self):
        path = os.path.join(self.cfg.output_dir, self.cfg.state_file)
        try:
            with open(path, "w") as f:
                json.dump({
                    "visited": list(self.visited),
                    "queue": self.queue,
                    "pages_saved": self.pages_saved,
                }, f)
        except Exception:
            pass

    # ---------- robots ----------
    def _can_fetch(self, url):
        if not self.cfg.respect_robots:
            return True
        parsed = urlparse(url)
        domain = f"{parsed.scheme}://{parsed.netloc}"

        if domain not in self.robots_cache:
            rp = RobotFileParser()
            robots_url = urljoin(domain, "/robots.txt")
            try:
                r = self.session.get(robots_url, timeout=self.cfg.timeout)
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                else:
                    rp.allow_all = True
            except Exception:
                rp.allow_all = True
            self.robots_cache[domain] = rp

        try:
            return self.robots_cache[domain].can_fetch(self.cfg.user_agent, url)
        except Exception:
            return True

    # ---------- url helpers ----------
    def _normalize(self, url):
        url, _ = urldefrag(url)
        return url.rstrip("/") or url

    def _is_valid(self, url):
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False
        if self.cfg.same_domain_only:
            start_domains = {urlparse(u).netloc for u in self.cfg.start_urls}
            if parsed.netloc not in start_domains:
                return False
        if self.cfg.allowed_extensions:
            ext = os.path.splitext(parsed.path)[1].lower()
            if ext and ext not in self.cfg.allowed_extensions:
                return False
        return True

    # ---------- storage ----------
    def _url_to_path(self, url):
        parsed = urlparse(url)
        domain = parsed.netloc.replace(":", "_")
        path = parsed.path.strip("/") or "index"
        path = re.sub(r"[^a-zA-Z0-9._/-]", "_", path)
        if parsed.query:
            h = hashlib.md5(parsed.query.encode()).hexdigest()[:8]
            path = f"{path}__{h}"
        return os.path.join(self.cfg.output_dir, "pages", domain, path)

    def _save_page(self, url, html, soup):
        base = self._url_to_path(url)
        os.makedirs(os.path.dirname(base), exist_ok=True)

        if self.cfg.save_html:
            try:
                with open(base + ".html", "w", encoding="utf-8") as f:
                    f.write(html)
            except Exception:
                pass

        if self.cfg.save_text:
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            text = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))
            try:
                with open(base + ".txt", "w", encoding="utf-8") as f:
                    f.write(text)
            except Exception:
                pass

        if self.cfg.save_metadata:
            meta = {
                "url": url,
                "title": (soup.title.string.strip()
                          if soup.title and soup.title.string else ""),
                "fetched_at": time.time(),
                "links_found": len(soup.find_all("a", href=True)),
            }
            try:
                with open(base + ".json", "w", encoding="utf-8") as f:
                    json.dump(meta, f, indent=2)
            except Exception:
                pass

    # ---------- core ----------
    def _extract_links(self, base_url, soup):
        links = set()
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            if href.startswith(("mailto:", "javascript:", "tel:", "#")):
                continue
            absolute = urljoin(base_url, href)
            if self._is_valid(absolute):
                links.add(self._normalize(absolute))
        return links

    def _fetch(self, url):
        try:
            r = self.session.get(url, timeout=self.cfg.timeout, allow_redirects=True)
            ctype = r.headers.get("Content-Type", "")
            if "html" not in ctype.lower():
                return None, None
            return r.text, r.url
        except Exception:
            self.stats["failed"] += 1
            return None, None

    def crawl(self):
        for u in self.cfg.start_urls:
            self.queue.append((self._normalize(u), 0))

        while self.queue and self.pages_saved < self.cfg.max_pages:
            url, depth = self.queue.pop(0)

            if url in self.visited or depth > self.cfg.max_depth:
                continue
            if not self._can_fetch(url):
                self.stats["robots_blocked"] += 1
                self.visited.add(url)
                continue

            html, final_url = self._fetch(url)
            self.visited.add(url)

            if html is None:
                continue

            self.stats["fetched"] += 1
            try:
                soup = BeautifulSoup(html, "html.parser")
            except Exception:
                continue

            self._save_page(final_url, html, soup)
            self.pages_saved += 1

            if depth < self.cfg.max_depth:
                for link in self._extract_links(final_url, soup):
                    if link not in self.visited:
                        self.queue.append((link, depth + 1))

            if self.pages_saved % 10 == 0:
                self._save_state()

            time.sleep(self.cfg.delay)

        self._save_state()