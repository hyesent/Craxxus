"""Fast local memory index.

Uses SQLite FTS5 when available, with ordinary SQLite indexes as a fallback.
The JSONL catalog remains the durable/exportable source; SQLite is a derived
search accelerator and can always be rebuilt.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import OrderedDict
from pathlib import Path

from config import MEMORY_DIR

DB_PATH = MEMORY_DIR / "search.sqlite3"
SCHEMA_VERSION = 2
_CACHE = OrderedDict()
_CACHE_TTL = 20.0
_CACHE_MAX = 128

_STOP = {
    "what","when","where","which","that","this","with","from","about",
    "have","does","did","you","your","and","the","for","are","was",
    "were","into","then","than","just","like","tell","remember","recall",
    "can","could","would","should","how","why","who","my","me","i",
}


def _connect() -> sqlite3.Connection:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=2.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("PRAGMA temp_store=MEMORY")
    c.execute("PRAGMA cache_size=-8000")
    _ensure(c)
    return c


def _ensure(c: sqlite3.Connection) -> None:
    c.execute("""CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS memories (
        id INTEGER PRIMARY KEY,
        ts REAL NOT NULL,
        chat_id TEXT,
        chat_title TEXT,
        mode TEXT,
        role TEXT,
        categories TEXT,
        text TEXT NOT NULL,
        text_norm TEXT NOT NULL,
        source_hash TEXT UNIQUE
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_mem_ts ON memories(ts DESC)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_mem_chat ON memories(chat_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_mem_mode ON memories(mode)")
    try:
        c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(text, categories, chat_title, content='memories', content_rowid='id', tokenize='unicode61 remove_diacritics 2')")
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('fts','1')")
    except sqlite3.OperationalError:
        c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('fts','0')")
    c.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('schema',?)", (str(SCHEMA_VERSION),))
    c.commit()


def _hash_entry(entry: dict) -> str:
    import hashlib
    raw = "|".join(str(entry.get(k, "")) for k in ("chat_id","ts","role","text"))
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()


def add(entry: dict) -> None:
    text = str(entry.get("text") or "").strip()
    if not text:
        return
    row = (
        float(entry.get("ts") or time.time()), entry.get("chat_id"),
        entry.get("chat_title", "Chat"), entry.get("mode", "general"),
        entry.get("role", "user"), json.dumps(entry.get("categories") or ["conversation"]),
        text, text.lower(), _hash_entry(entry),
    )
    c = _connect()
    try:
        cur = c.execute("""INSERT OR IGNORE INTO memories
            (ts,chat_id,chat_title,mode,role,categories,text,text_norm,source_hash)
            VALUES (?,?,?,?,?,?,?,?,?)""", row)
        if cur.rowcount and _fts_enabled(c):
            rid = c.execute("SELECT id FROM memories WHERE source_hash=?", (row[-1],)).fetchone()[0]
            c.execute("INSERT INTO memories_fts(rowid,text,categories,chat_title) VALUES(?,?,?,?)",
                      (rid, text, row[5], row[2]))
        c.commit()
        _CACHE.clear()
    finally:
        c.close()


def _fts_enabled(c) -> bool:
    return c.execute("SELECT value FROM meta WHERE key='fts'").fetchone()[0] == "1"


def _terms(q: str) -> list[str]:
    return [t for t in re.findall(r"[\w'-]{2,}", q.lower()) if t not in _STOP]


def _fts_query(q: str) -> str:
    terms = _terms(q)
    # AND is too brittle for natural language. OR gives candidates; reranking
    # below rewards documents containing more of the query terms.
    return " OR ".join('"' + t.replace('"', '""') + '"' for t in terms[:12])


def _rows(c, sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


def _cache_get(key):
    item = _CACHE.get(key)
    if not item: return None
    ts, value = item
    if time.time() - ts > _CACHE_TTL:
        _CACHE.pop(key, None); return None
    _CACHE.move_to_end(key)
    return value

def _cache_put(key, value):
    _CACHE[key] = (time.time(), value)
    _CACHE.move_to_end(key)
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)


def _query_variants(q: str) -> list[str]:
    """Small deterministic expansion; no model call and bounded fan-out."""
    q = q.strip()
    variants = [q]
    terms = _terms(q)
    if len(terms) >= 2:
        variants.append(" ".join(terms[:8]))
    # Remove common conversational wrappers while retaining the user's nouns.
    cleaned = re.sub(r"\b(what did i|did i|do you|can you|please|tell me|remember|recall)\b", " ", q, flags=re.I)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned and cleaned.lower() != q.lower():
        variants.append(cleaned)
    out=[]
    seen=set()
    for v in variants:
        k=v.lower()
        if k and k not in seen:
            seen.add(k); out.append(v)
    return out[:3]


def _category_set(row) -> set[str]:
    try:
        return set(json.loads(row.get("categories") or "[]"))
    except Exception:
        return set()


def search(query: str, *, limit: int = 12, current_chat_id: str | None = None,
           categories: set[str] | None = None, deep: bool = True) -> dict:
    """Adaptive multi-pass memory retrieval.

    Cheap passes run first. Strong exact/lexical evidence short-circuits deeper
    work. Ambiguous requests widen through bounded query variants and category
    retrieval. Results are reranked once, then only the requested slice is
    fetched. No embedding model is needed for this path.
    """
    q = (query or "").strip()
    if not q:
        return {"ok": True, "results": [], "passes": [], "confidence": 0.0}
    limit = max(1, min(int(limit), 40))
    cache_key = (q.lower(), limit, current_chat_id, tuple(sorted(categories or ())), bool(deep))
    cached = _cache_get(cache_key)
    if cached is not None:
        return dict(cached, cached=True)
    c = _connect()
    try:
        passes=[]; candidates={}; variants=_query_variants(q)
        base=" WHERE 1=1 "; args=[]
        if current_chat_id:
            base += " AND chat_id != ? "; args.append(current_chat_id)

        # Pass 1: exact phrase. This is the highest precision and cheapest path.
        phrase=q.lower().replace("%","\\%").replace("_","\\_")
        rows=_rows(c, "SELECT * FROM memories"+base+" AND text_norm LIKE ? ESCAPE '\\' ORDER BY ts DESC LIMIT ?", args+[f"%{phrase}%", max(limit, 4)])
        for r in rows: candidates[r["id"]]=r
        if rows: passes.append("exact")

        def strong_enough():
            if not candidates: return False
            top=sorted(candidates.values(), key=lambda r: (phrase in r["text_norm"], r["ts"]), reverse=True)[0]
            return phrase in top["text_norm"] and len(_terms(q)) <= 7

        # Pass 2: lexical FTS. Usually this supplies recall without semantic cost.
        fq=_fts_query(q)
        if fq and _fts_enabled(c) and (deep or not strong_enough()):
            sql="""SELECT m.*, bm25(memories_fts) AS bm25
                     FROM memories_fts JOIN memories m ON m.id=memories_fts.rowid
                     WHERE memories_fts MATCH ?"""
            fargs=[fq]
            if current_chat_id: sql += " AND m.chat_id != ?"; fargs.append(current_chat_id)
            sql += " ORDER BY bm25(memories_fts) LIMIT ?"; fargs.append(min(96,max(12,limit*8)))
            for r in _rows(c,sql,fargs): candidates[r["id"]]=r
            passes.append("fts")
        elif fq and not _fts_enabled(c):
            for t in _terms(q)[:8]:
                for r in _rows(c,"SELECT * FROM memories"+base+" AND text_norm LIKE ? LIMIT ?",args+[f"%{t}%",min(48,limit*5)]): candidates[r["id"]]=r
            if _terms(q): passes.append("token")

        # Pass 3: bounded query expansion. Useful when wording differs from memory.
        if deep and len(candidates) < max(2,limit):
            for v in variants[1:]:
                vf=_fts_query(v)
                if not vf or not _fts_enabled(c): continue
                sql="""SELECT m.*, bm25(memories_fts) AS bm25
                         FROM memories_fts JOIN memories m ON m.id=memories_fts.rowid
                         WHERE memories_fts MATCH ?"""
                va=[vf]
                if current_chat_id: sql += " AND m.chat_id != ?"; va.append(current_chat_id)
                sql += " ORDER BY bm25(memories_fts) LIMIT ?"; va.append(min(48,limit*4))
                for r in _rows(c,sql,va): candidates[r["id"]]=r
            if len(variants)>1: passes.append("query_expand")

        # Pass 4: structured/category retrieval. This is a recall booster, not
        # a replacement for lexical relevance.
        if deep and categories:
            clauses=[]; ca=list(args)
            for cat in categories:
                clauses.append("categories LIKE ?"); ca.append('%"'+cat.replace('"','')+'"%')
            sql="SELECT * FROM memories"+base+" AND ("+" OR ".join(clauses)+") ORDER BY ts DESC LIMIT ?"
            for r in _rows(c,sql,ca+[min(96,limit*8)]): candidates[r["id"]]=r
            passes.append("category")

        terms=_terms(q); now=time.time(); cats=set(categories or ())
        def score(r):
            text=r["text_norm"]
            coverage=sum(1 for t in terms if t in text)/max(1,len(terms))
            exact=0.42 if phrase in text else 0.0
            cat=0.14 if cats.intersection(_category_set(r)) else 0.0
            age_days=max(0.0,(now-float(r["ts"] or now))/86400.0)
            recency=0.12*(0.5**(age_days/60.0))
            lexical=0.0
            if r.get("bm25") is not None:
                lexical=max(0.0,min(0.32,0.32/(1.0+max(0.0,float(r["bm25"])))) )
            return coverage*0.52+exact+cat+recency+lexical

        ranked=sorted(candidates.values(),key=score,reverse=True)
        results=[]
        for r in ranked[:limit]:
            results.append({"id":r["id"],"score":round(score(r),4),"chat_id":r["chat_id"],
                "chat_title":r["chat_title"],"mode":r["mode"],"role":r["role"],
                "categories":list(_category_set(r)),"ts":r["ts"],"text":r["text"]})

        top=results[0]["score"] if results else 0.0
        second=results[1]["score"] if len(results)>1 else 0.0
        confidence=max(0.0,min(1.0, top*0.9 + max(0.0,top-second)*0.35))
        ambiguous=bool(results) and confidence < 0.58
        result={"ok":True,"results":results,"count":len(results),"passes":passes,
                "confidence":round(confidence,4),"ambiguous":ambiguous,
                "candidate_count":len(candidates),"variants":variants}
        _cache_put(cache_key,result)
        return result
    finally:
        c.close()

def rebuild_from_catalog(catalog_path: Path) -> dict:
    # Use one connection/transaction so rebuilding is fast and cannot deadlock
    # against add().
    c = _connect()
    try:
        c.execute("DELETE FROM memories")
        if _fts_enabled(c):
            c.execute("DELETE FROM memories_fts")
        count=0
        if catalog_path.exists():
            with catalog_path.open(encoding="utf-8") as f:
                for line in f:
                    try: e=json.loads(line)
                    except Exception: continue
                    text=str(e.get("text") or "").strip()
                    if not text: continue
                    row=(float(e.get("ts") or time.time()), e.get("chat_id"),
                         e.get("chat_title","Chat"), e.get("mode","general"),
                         e.get("role","user"), json.dumps(e.get("categories") or ["conversation"]),
                         text, text.lower(), _hash_entry(e))
                    cur=c.execute("""INSERT OR IGNORE INTO memories
                        (ts,chat_id,chat_title,mode,role,categories,text,text_norm,source_hash)
                        VALUES (?,?,?,?,?,?,?,?,?)""", row)
                    if cur.rowcount and _fts_enabled(c):
                        rid=cur.lastrowid
                        c.execute("INSERT INTO memories_fts(rowid,text,categories,chat_title) VALUES(?,?,?,?)",
                                  (rid,text,row[5],row[2]))
                    count += 1
        c.commit()
        _CACHE.clear()
        return {"ok": True, "count": count, "path": str(DB_PATH)}
    finally:
        c.close()


def stats() -> dict:
    c=_connect()
    try:
        n=c.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        fts=_fts_enabled(c)
        return {"ok":True,"count":n,"fts":fts,"path":str(DB_PATH),"schema":SCHEMA_VERSION}
    finally: c.close()
