import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import memory


def _setup(tmp_path, monkeypatch):
    chats = tmp_path / "chats"
    chats.mkdir()
    idx = chats / "index.json"
    cur = tmp_path / "current_chat.txt"
    monkeypatch.setattr(memory, "CHATS_DIR", chats)
    monkeypatch.setattr(memory, "CHATS_INDEX", idx)
    monkeypatch.setattr(memory, "CURRENT_CHAT_FILE", cur)
    return chats


def test_mode_is_chat_scoped_and_locks_after_first_message(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    cid = memory.new_chat()
    assert memory.chat_mode(cid) is None
    assert memory.set_chat_mode(cid, "coding")["ok"]
    assert memory.chat_mode(cid) == "coding"
    memory.append({"role":"user", "content":"hello", "ts":time.time()}, cid)
    assert memory.lock_chat_mode(cid, "coding")["ok"]
    locked = memory.set_chat_mode(cid, "lessons")
    assert not locked["ok"]
    assert memory.chat_mode(cid) == "coding"


def test_first_message_can_lock_general(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    cid = memory.new_chat()
    result = memory.lock_chat_mode(cid, "general")
    assert result["ok"] and result["locked"]
    assert memory.chat_mode(cid) == "general"


def test_legacy_chat_migrates_to_general(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    cid = memory.new_chat()
    memory.append({"role":"user", "content":"old conversation", "ts":time.time()}, cid)
    assert memory.effective_chat_mode(cid, "coding") == "general"


def test_lexical_cross_chat_recall_is_small_and_local(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(memory, "AUTO_RECALL", True)
    a = memory.new_chat("Project chat")
    memory.append({"role":"user", "content":"Craxxus data generation SVG lesson pipeline", "ts":time.time()}, a)
    b = memory.new_chat("Other chat")
    hit = memory.recall("SVG lesson pipeline", current_chat_id=b)
    assert hit and "Project chat" in hit
    assert len(hit) < 1200


def test_memory_categories_cross_mode(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    memory.MEMORY_INDEX = tmp_path / "memory" / "catalog.jsonl"
    memory.MEMORY_INDEX.parent.mkdir()
    a = memory.new_chat("Coding project")
    memory.set_chat_mode(a, "coding")
    memory.append({"role":"user", "content":"Our coding project uses SVG embedded in lesson JSON", "ts":time.time()}, a)
    b = memory.new_chat("Lessons")
    memory.set_chat_mode(b, "lessons")
    hit = memory.recall("SVG lesson JSON", current_chat_id=b)
    assert hit and "Coding project" in hit
