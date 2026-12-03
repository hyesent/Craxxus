import json
import time


def test_memory_index_mult_pass_and_cache(tmp_path, monkeypatch):
    import memory_index
    monkeypatch.setattr(memory_index, "MEMORY_DIR", tmp_path / "memory")
    monkeypatch.setattr(memory_index, "DB_PATH", tmp_path / "memory" / "search.sqlite3")
    memory_index._CACHE.clear()

    catalog = tmp_path / "catalog.jsonl"
    rows = [
        {"ts": time.time(), "chat_id": "a", "chat_title": "Coding", "mode": "coding", "role": "user", "categories": ["technical", "coding"], "text": "The verified SVG must be embedded in the lesson JSON field."},
        {"ts": time.time()-100, "chat_id": "b", "chat_title": "Planning", "mode": "planning", "role": "user", "categories": ["workflows"], "text": "The generation pipeline should validate calculations before saving."},
        {"ts": time.time()-200, "chat_id": "c", "chat_title": "Preferences", "mode": "general", "role": "user", "categories": ["preferences"], "text": "I prefer fast local search with bounded context."},
    ]
    catalog.parent.mkdir(parents=True, exist_ok=True)
    catalog.write_text("".join(json.dumps(x)+"\n" for x in rows), encoding="utf-8")
    assert memory_index.rebuild_from_catalog(catalog)["count"] == 3

    r = memory_index.search("verified SVG lesson JSON", limit=3)
    assert r["results"]
    assert "exact" in r["passes"] or "fts" in r["passes"]
    assert "verified SVG" in r["results"][0]["text"]

    r2 = memory_index.search("verified SVG lesson JSON", limit=3)
    assert r2.get("cached") is True


def test_current_chat_is_excluded(tmp_path, monkeypatch):
    import memory_index
    monkeypatch.setattr(memory_index, "MEMORY_DIR", tmp_path / "memory")
    monkeypatch.setattr(memory_index, "DB_PATH", tmp_path / "memory" / "search.sqlite3")
    memory_index._CACHE.clear()
    memory_index.add({"ts": time.time(), "chat_id": "current", "chat_title": "Current", "mode": "general", "role": "user", "categories": ["technical"], "text": "current chat secret architecture"})
    memory_index.add({"ts": time.time(), "chat_id": "old", "chat_title": "Old", "mode": "general", "role": "user", "categories": ["technical"], "text": "old chat architecture notes"})
    r = memory_index.search("architecture", current_chat_id="current")
    assert all(x["chat_id"] != "current" for x in r["results"])
