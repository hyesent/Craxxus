def test_effort_scales_with_complexity():
    from effort import choose
    simple = choose("hello", mode="general")
    complex_ = choose("research this, compare the options, verify the result, and then summarize it step by step", mode="planning", memory_signal=True)
    assert simple["level"] < complex_["level"]
    assert "multi_step" in complex_["reasons"]
    assert "verification" in complex_["reasons"]


def test_memory_search_emits_stages(tmp_path, monkeypatch):
    import json, time
    import memory_index
    monkeypatch.setattr(memory_index, "MEMORY_DIR", tmp_path / "memory")
    monkeypatch.setattr(memory_index, "DB_PATH", tmp_path / "memory" / "search.sqlite3")
    memory_index._CACHE.clear()
    memory_index.add({"ts": time.time(), "chat_id": "old", "chat_title": "Old", "mode": "general", "categories": ["projects"], "text": "Craxxus memory retrieval architecture"})
    import memory
    monkeypatch.setattr(memory, "MEMORY_INDEX", tmp_path / "catalog.jsonl")
    events=[]
    out=memory.recall("Craxxus memory retrieval", current_chat_id="new", emit=events.append)
    assert out and "retrieval" in out
    assert any(e.get("stage") == "start" for e in events)
    assert any(e.get("stage") == "complete" for e in events)
