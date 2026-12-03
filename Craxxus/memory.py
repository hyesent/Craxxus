"""Per-chat JSONL memory + chat management + search + export/import."""

import base64
import io
import json
import time
import uuid
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

from config import (
    AGENT_NAME, AUTO_RECALL, AUTO_TITLE, BACKUP_EXCLUDE, BACKUPS_DIR,
    CHATS_DIR, CURRENT_CHAT_FILE, FILES_DIR, INDEX_DIR, INDEX_TURNS, MEMORY_DIR,
    MAX_HISTORY_TURNS, RECALL_K, RECALL_MIN_SCORE, ROOT, MEMORY_CATEGORIES,
    MEMORY_MAX_SNIPPET, MEMORY_MAX_INJECTION_CHARS, MEMORY_MAX_PER_CATEGORY,
    SEMANTIC_RECALL,
)


CHATS_INDEX = CHATS_DIR / "index.json"
MEMORY_INDEX = MEMORY_DIR / "catalog.jsonl"

MEMORY_CATEGORY_RULES = {
    "preferences": ("i prefer", "i like", "i want", "my favorite", "i always", "i never"),
    "identity": ("my name is", "call me", "who i am"),
    "projects": ("project", "app", "application", "codebase", "repository", "craxxus"),
    "technical": ("api", "json", "svg", "python", "javascript", "model", "tool", "database", "architecture"),
    "coding": ("code", "coding", "bug", "debug", "function", "class", "test", "patch", "repository"),
    "lessons": ("lesson", "teaching", "student", "biology", "physics", "chemistry", "education"),
    "data_generation": ("data generation", "template", "dataset", "bulk", "queue", "schema", "record"),
    "visual": ("image", "svg", "diagram", "visual", "graphic", "design", "render"),
    "workflows": ("workflow", "process", "pipeline", "step", "routine"),
    "constraints": ("must", "should", "do not", "don't", "never", "only", "without", "constraint"),
    "decisions": ("decided", "decision", "we will", "we're going", "use this", "keep this"),
    "memory": ("remember", "memory", "recall", "forget", "what did i tell you"),
}

def classify_memory(text: str, mode: str | None = None) -> list[str]:
    low = (text or "").lower()
    cats = [c for c, words in MEMORY_CATEGORY_RULES.items() if any(w in low for w in words)]
    if mode:
        mode_map = {"lessons":"lessons", "data_generation":"data_generation", "coding":"coding", "image":"visual"}
        mapped = mode_map.get(mode)
        if mapped and mapped not in cats:
            cats.append(mapped)
    return cats or ["conversation"]

def _append_memory_catalog(turn: dict, chat_id: str) -> None:
    if not MEMORY_CATEGORIES:
        return
    try:
        MEMORY_DIR.mkdir(parents=True, exist_ok=True)
        content = str(turn.get("content") or "").strip()
        if not content or turn.get("role") not in ("user", "assistant"):
            return
        chat = get_chat(chat_id) or {}
        cats = classify_memory(content, chat.get("mode"))
        entry = {
            "ts": turn.get("ts", time.time()), "chat_id": chat_id,
            "chat_title": chat.get("title", "Chat"), "mode": chat.get("mode") or "general",
            "role": turn.get("role"), "categories": cats,
            "text": content[:MEMORY_MAX_SNIPPET],
        }
        with MEMORY_INDEX.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass

def _memory_query_categories(query: str) -> set[str]:
    return set(classify_memory(query)) - {"conversation"}

def _compact_memory(entries: list[dict], current_chat_id: str | None, query: str = "") -> str | None:
    grouped: dict[str, list[dict]] = {}
    for e in entries:
        if e.get("chat_id") == current_chat_id:
            continue
        for cat in e.get("categories") or ["conversation"]:
            grouped.setdefault(cat, []).append(e)
    selected=[]
    wanted=list(_memory_query_categories(query))
    category_order=wanted + [c for c in grouped if c not in wanted]
    seen=set()
    for cat in category_order:
        for e in grouped.get(cat, [])[-MEMORY_MAX_PER_CATEGORY:]:
            key=(e.get("chat_id"), e.get("ts"), e.get("text"))
            if key in seen: continue
            seen.add(key); selected.append(e)
    if not selected: return None
    lines=[]; total=0
    for e in reversed(selected):
        line=f"- [{(e.get('categories') or ['memory'])[0]} · {e.get('chat_title','Chat')}] {e.get('text','').replace(chr(10),' ')}"
        if total + len(line) > MEMORY_MAX_INJECTION_CHARS: break
        lines.append(line); total += len(line)
    return "\n".join(lines) if lines else None


# ============================================================
# chat registry
# ============================================================

def _load_registry() -> dict:
    if CHATS_INDEX.exists():
        try:
            return json.loads(CHATS_INDEX.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"chats": [], "current": None}


def _save_registry(reg: dict) -> None:
    CHATS_INDEX.write_text(
        json.dumps(reg, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def new_chat(title: str = "New chat", mode: str | None = None) -> str:
    reg = _load_registry()
    chat_id = f"{date.today().isoformat()}_{uuid.uuid4().hex[:6]}"
    path = CHATS_DIR / f"chat_{chat_id}.jsonl"
    path.touch()
    reg["chats"].append({
        "id": chat_id,
        "mode": mode,
        "mode_locked": False,
        "title": title[:80],
        "created_at": time.time(),
        "updated_at": time.time(),
        "path": str(path),
    })
    reg["current"] = chat_id
    _save_registry(reg)
    CURRENT_CHAT_FILE.write_text(chat_id, encoding="utf-8")
    return chat_id


def list_chats() -> list[dict]:
    reg = _load_registry()
    return list(reversed(reg.get("chats", [])))


def current_chat_id() -> str:
    if CURRENT_CHAT_FILE.exists():
        cid = CURRENT_CHAT_FILE.read_text(encoding="utf-8").strip()
        if cid and (CHATS_DIR / f"chat_{cid}.jsonl").exists():
            return cid
    reg = _load_registry()
    if reg.get("current"):
        cid = reg["current"]
        if (CHATS_DIR / f"chat_{cid}.jsonl").exists():
            return cid
    return new_chat()


def switch_chat(chat_id: str) -> bool:
    reg = _load_registry()
    for c in reg["chats"]:
        if c["id"] == chat_id:
            reg["current"] = chat_id
            _save_registry(reg)
            CURRENT_CHAT_FILE.write_text(chat_id, encoding="utf-8")
            return True
    return False


def chat_path(chat_id: str) -> Path:
    """Public — used by agent.py for editing history in-place."""
    return CHATS_DIR / f"chat_{chat_id}.jsonl"


# keep private alias for backwards compat with internal callers
_chat_path = chat_path


def get_chat(chat_id: str) -> dict | None:
    reg = _load_registry()
    for c in reg.get("chats", []):
        if c.get("id") == chat_id:
            return dict(c)
    return None


def chat_mode(chat_id: str) -> str | None:
    c = get_chat(chat_id)
    return c.get("mode") if c else None


def set_chat_mode(chat_id: str, mode: str, *, lock: bool = False) -> dict:
    reg = _load_registry()
    for c in reg.get("chats", []):
        if c.get("id") != chat_id:
            continue
        existing = c.get("mode")
        turns = load_all(chat_id)
        has_user_turn = any(t.get("role") == "user" for t in turns)
        if c.get("mode_locked"):
            return {"ok": False, "error": "chat mode is already locked", "mode": existing or "general"}
        if has_user_turn:
            # The first turn may finalize the mode selected on the empty chat,
            # but a different mode can never be introduced afterward.
            if existing != mode:
                return {"ok": False, "error": "chat mode is already locked", "mode": existing or "general"}
            if not lock:
                return {"ok": False, "error": "chat mode is already locked", "mode": existing or "general"}
        c["mode"] = mode
        c["mode_locked"] = bool(lock)
        c["updated_at"] = time.time()
        _save_registry(reg)
        return {"ok": True, "mode": mode, "locked": bool(lock)}
    return {"ok": False, "error": "chat not found"}


def lock_chat_mode(chat_id: str, mode: str) -> dict:
    return set_chat_mode(chat_id, mode, lock=True)


def effective_chat_mode(chat_id: str, requested: str = "general") -> str:
    """Return the authoritative mode, migrating legacy chats safely.

    A chat with existing user turns but no persisted mode is an old chat; it is
    permanently treated as General rather than accepting a new mode mid-history.
    A truly empty chat may use the requested mode and is locked by the first turn.
    """
    c = get_chat(chat_id)
    if c and c.get("mode"):
        return c["mode"]
    if c and any(t.get("role") == "user" for t in load_all(chat_id)):
        lock_chat_mode(chat_id, "general")
        return "general"
    return requested


def rename_chat(chat_id: str, title: str) -> bool:
    reg = _load_registry()
    for c in reg["chats"]:
        if c["id"] == chat_id:
            c["title"] = title[:80]
            c["updated_at"] = time.time()
            _save_registry(reg)
            return True
    return False


def delete_chat(chat_id: str) -> bool:
    reg = _load_registry()
    before = len(reg.get("chats", []))
    reg["chats"] = [c for c in reg.get("chats", []) if c["id"] != chat_id]

    path = chat_path(chat_id)
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass

    was_current = reg.get("current") == chat_id
    if was_current:
        reg["current"] = reg["chats"][-1]["id"] if reg["chats"] else None

    _save_registry(reg)

    if was_current:
        if reg["current"]:
            CURRENT_CHAT_FILE.write_text(reg["current"], encoding="utf-8")
        elif CURRENT_CHAT_FILE.exists():
            CURRENT_CHAT_FILE.unlink()

    return len(reg["chats"]) < before


# ============================================================
# turns
# ============================================================

def append(turn: dict, chat_id: str | None = None) -> None:
    cid = chat_id or current_chat_id()
    path = chat_path(cid)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(turn, ensure_ascii=False) + "\n")

    reg = _load_registry()
    for c in reg["chats"]:
        if c["id"] == cid:
            c["updated_at"] = time.time()
            break
    _save_registry(reg)
    _append_memory_catalog(turn, cid)
    # Incremental derived search index: no full JSONL scan during recall.
    try:
        from memory_index import add as memory_index_add
        chat = get_chat(cid) or {}
        content = str(turn.get("content") or "").strip()
        if content and turn.get("role") in ("user", "assistant"):
            memory_index_add({
                "ts": turn.get("ts", time.time()), "chat_id": cid,
                "chat_title": chat.get("title", "Chat"),
                "mode": chat.get("mode") or "general", "role": turn.get("role"),
                "categories": classify_memory(content, chat.get("mode")),
                "text": content[:MEMORY_MAX_SNIPPET],
            })
    except Exception:
        pass

    if INDEX_TURNS:
        try:
            from tools.index import index_add_turn
            index_add_turn(cid, turn)
        except Exception:
            pass


def load_recent(n: int = MAX_HISTORY_TURNS, chat_id: str | None = None) -> list[dict]:
    cid = chat_id or current_chat_id()
    path = chat_path(cid)
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    turns: list[dict] = []
    for line in lines[-n * 4:]:
        line = line.strip()
        if not line:
            continue
        try:
            turns.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return turns[-n:]


def load_all(chat_id: str | None = None) -> list[dict]:
    cid = chat_id or current_chat_id()
    path = chat_path(cid)
    if not path.exists():
        return []
    turns = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            turns.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return turns


def as_messages(turns: list[dict]) -> list[dict]:
    out = []
    for t in turns:
        role = t.get("role")
        if role == "user":
            out.append({"role": "user", "content": t.get("content", "")})
        elif role == "assistant":
            m = {"role": "assistant", "content": t.get("content", "")}
            if t.get("tool_calls"):
                m["tool_calls"] = t["tool_calls"]
            out.append(m)
        elif role == "tool":
            out.append({
                "role": "tool",
                "content": t.get("content", ""),
                "name": t.get("name", ""),
            })
    return out


# ============================================================
# delete / edit individual messages
# ============================================================

def delete_message(chat_id: str, idx: int) -> dict:
    turns = load_all(chat_id)
    if idx < 0 or idx >= len(turns):
        return {"ok": False, "error": f"index {idx} out of range (0..{len(turns)-1})"}

    removed = turns.pop(idx)
    path = chat_path(chat_id)
    try:
        with path.open("w", encoding="utf-8") as f:
            for t in turns:
                f.write(json.dumps(t, ensure_ascii=False) + "\n")
    except Exception as e:
        return {"ok": False, "error": f"write failed: {e}"}

    return {"ok": True, "removed_role": removed.get("role")}


def edit_message(chat_id: str, idx: int, new_content: str) -> dict:
    turns = load_all(chat_id)
    if idx < 0 or idx >= len(turns):
        return {"ok": False, "error": f"index {idx} out of range"}

    if turns[idx].get("role") != "user":
        return {"ok": False, "error": "only user messages can be edited"}

    turns[idx]["content"] = new_content
    turns[idx]["edited_at"] = time.time()

    turns = turns[: idx + 1]

    path = chat_path(chat_id)
    try:
        with path.open("w", encoding="utf-8") as f:
            for t in turns:
                f.write(json.dumps(t, ensure_ascii=False) + "\n")
    except Exception as e:
        return {"ok": False, "error": f"write failed: {e}"}

    return {"ok": True, "message": turns[idx]}


# ============================================================
# search across all chats
# ============================================================

def search_all(query: str, limit: int = 50) -> dict:
    if not query or not query.strip():
        return {"ok": False, "error": "query required"}

    q = query.strip().lower()
    reg = _load_registry()
    results: list[dict] = []

    for chat in reg.get("chats", []):
        chat_id = chat["id"]
        title = chat.get("title", "")
        path = chat_path(chat_id)
        if not path.exists():
            continue

        for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                turn = json.loads(line)
            except json.JSONDecodeError:
                continue

            content = (turn.get("content") or "")
            if q in content.lower():
                snippet_start = max(0, content.lower().find(q) - 40)
                snippet = content[snippet_start : snippet_start + 160]
                results.append({
                    "chat_id": chat_id,
                    "chat_title": title,
                    "message_index": idx,
                    "role": turn.get("role"),
                    "snippet": snippet,
                    "timestamp": turn.get("ts"),
                })
                if len(results) >= limit:
                    return {"ok": True, "count": len(results),
                            "results": results, "truncated": True}

    return {"ok": True, "count": len(results), "results": results, "truncated": False}


# ============================================================
# auto-title
# ============================================================

def should_auto_title(chat_id: str) -> bool:
    if not AUTO_TITLE:
        return False
    reg = _load_registry()
    for c in reg["chats"]:
        if c["id"] == chat_id:
            title = c.get("title", "")
            return title in ("", "New chat")
    return False


# ============================================================
# export / import
# ============================================================

BACKUP_VERSION = 1


def _collect_state() -> dict:
    state: dict[str, Any] = {
        "version": BACKUP_VERSION,
        "exported_at": time.time(),
        "agent": AGENT_NAME,
        "chats": [],
        "files": {},
        "macros": None,
        "index_meta": None,
        "memory_catalog": None,
        "config_snapshot": {},
    }

    for chat in list_chats():
        cid = chat["id"]
        state["chats"].append({
            "id": cid,
            "title": chat.get("title"),
            "created_at": chat.get("created_at"),
            "updated_at": chat.get("updated_at"),
            "mode": chat.get("mode"),
            "mode_locked": chat.get("mode_locked", False),
            "turns": load_all(cid),
        })

    files_root = FILES_DIR.resolve()
    for p in files_root.rglob("*"):
        if not p.is_file():
            continue
        rel = str(p.relative_to(files_root)).replace("\\", "/")
        try:
            data = p.read_bytes()
            state["files"][rel] = base64.b64encode(data).decode("ascii")
        except Exception:
            continue

    macros_path = ROOT / "macros.json"
    if macros_path.exists():
        try:
            state["macros"] = json.loads(macros_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    index_info_path = INDEX_DIR / "index.json"
    if index_info_path.exists():
        try:
            state["index_meta"] = json.loads(index_info_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    if MEMORY_INDEX.exists():
        try:
            state["memory_catalog"] = json.loads("[" + ",".join(MEMORY_INDEX.read_text(encoding="utf-8").splitlines()) + "]")
        except Exception:
            state["memory_catalog"] = None

    from config import MODEL, OLLAMA_HOST
    state["config_snapshot"] = {"model": MODEL, "ollama_host": OLLAMA_HOST}

    return state


def _write_json_export(state: dict) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    out = BACKUPS_DIR / f"craxxus_backup_{ts}.json"
    out.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def _write_zip_export(state: dict) -> Path:
    ts = time.strftime("%Y%m%d_%H%M%S")
    out = BACKUPS_DIR / f"craxxus_backup_{ts}.zip"

    manifest = {
        "version": state["version"],
        "exported_at": state["exported_at"],
        "agent": state["agent"],
        "chats": state["chats"],
        "macros": state["macros"],
        "index_meta": state["index_meta"],
        "memory_catalog": state.get("memory_catalog"),
        "config_snapshot": state["config_snapshot"],
        "files": list(state["files"].keys()),
    }

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for rel, b64 in state["files"].items():
            try:
                data = base64.b64decode(b64)
                z.writestr(f"files/{rel}", data)
            except Exception:
                continue

    return out


def export_backup(fmt: str = "json") -> dict:
    if fmt not in ("json", "zip"):
        return {"ok": False, "error": "format must be 'json' or 'zip'"}
    try:
        state = _collect_state()
    except Exception as e:
        return {"ok": False, "error": f"collect failed: {type(e).__name__}: {e}"}
    try:
        path = _write_json_export(state) if fmt == "json" else _write_zip_export(state)
    except Exception as e:
        return {"ok": False, "error": f"write failed: {type(e).__name__}: {e}"}
    return {"ok": True, "path": str(path), "size": path.stat().st_size, "format": fmt}


def export_chat(chat_id: str, fmt: str = "json") -> dict:
    turns = load_all(chat_id)
    reg = _load_registry()
    title = "chat"
    for c in reg["chats"]:
        if c["id"] == chat_id:
            title = c.get("title", "chat")
            break

    ts = time.strftime("%Y%m%d_%H%M%S")
    safe_title = "".join(ch for ch in title if ch.isalnum() or ch in "-_ ")[:40].strip() or "chat"

    if fmt == "json":
        out = BACKUPS_DIR / f"{safe_title}_{ts}.json"
        payload = {
            "id": chat_id,
            "title": title,
            "exported_at": time.time(),
            "turns": turns,
        }
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    elif fmt == "markdown":
        out = BACKUPS_DIR / f"{safe_title}_{ts}.md"
        lines = [f"# {title}", "", f"_Exported {time.strftime('%Y-%m-%d %H:%M')}_", ""]
        for t in turns:
            role = t.get("role", "")
            content = t.get("content", "")
            if role == "user":
                lines.append(f"## You\n\n{content}\n")
            elif role == "assistant":
                lines.append(f"## Craxxus\n\n{content}\n")
            elif role == "tool":
                lines.append(f"<!-- tool: {t.get('name','?')} -->\n")
        out.write_text("\n".join(lines), encoding="utf-8")
    else:
        return {"ok": False, "error": f"format must be 'json' or 'markdown'"}

    return {"ok": True, "path": str(out), "size": out.stat().st_size, "format": fmt}


def _restore_from_json(state: dict) -> dict:
    """Restore a backup only after validating the complete payload.

    Files are staged before current chats/files are replaced, preventing malformed
    backups from deleting the existing state. Paths are intentionally allowed to
    be arbitrary within Craxxus's files directory, but never outside it.
    """
    if state.get("version") != BACKUP_VERSION:
        return {"ok": False, "error": f"unsupported version: {state.get('version')}"}

    chats = state.get("chats", [])
    files = state.get("files", {})
    if not isinstance(chats, list) or not isinstance(files, dict):
        return {"ok": False, "error": "invalid backup structure"}

    files_root = FILES_DIR.resolve()
    decoded_files: dict[Path, bytes] = {}
    try:
        for rel, b64 in files.items():
            if not isinstance(rel, str) or not rel or Path(rel).is_absolute():
                return {"ok": False, "error": f"invalid backup file path: {rel!r}"}
            target = (FILES_DIR / rel).resolve()
            try:
                target.relative_to(files_root)
            except ValueError:
                return {"ok": False, "error": f"backup path escapes files directory: {rel}"}
            if not isinstance(b64, str):
                return {"ok": False, "error": f"invalid base64 for: {rel}"}
            decoded_files[target] = base64.b64decode(b64, validate=True)

        chat_payloads = []
        seen_ids = set()
        for chat in chats:
            if not isinstance(chat, dict) or not isinstance(chat.get("id"), str):
                return {"ok": False, "error": "invalid chat entry"}
            cid = chat["id"]
            if cid in seen_ids or not cid or Path(cid).name != cid or "/" in cid or "\\" in cid:
                return {"ok": False, "error": f"invalid or duplicate chat id: {cid!r}"}
            seen_ids.add(cid)
            turns = chat.get("turns", [])
            if not isinstance(turns, list):
                return {"ok": False, "error": f"invalid turns for chat: {cid}"}
            payload = "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in turns)
            chat_payloads.append((cid, payload, chat))
    except (ValueError, TypeError, UnicodeError) as e:
        return {"ok": False, "error": f"backup validation failed: {type(e).__name__}: {e}"}

    stage = ROOT / f".restore_stage_{uuid.uuid4().hex}"
    stage_chats = stage / "chats"
    stage_files = stage / "files"
    try:
        stage_chats.mkdir(parents=True)
        stage_files.mkdir(parents=True)
        for cid, payload, _chat in chat_payloads:
            (stage_chats / f"chat_{cid}.jsonl").write_text(payload, encoding="utf-8")
        for target, content in decoded_files.items():
            rel = target.relative_to(files_root)
            out = stage_files / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(content)
    except Exception as e:
        import shutil
        shutil.rmtree(stage, ignore_errors=True)
        return {"ok": False, "error": f"backup staging failed: {type(e).__name__}: {e}"}

    import shutil
    old_chats = ROOT / f".restore_old_chats_{uuid.uuid4().hex}"
    old_files = ROOT / f".restore_old_files_{uuid.uuid4().hex}"
    try:
        # Move current state aside first; staged state is already fully validated/written.
        if CHATS_DIR.exists():
            CHATS_DIR.rename(old_chats)
        if FILES_DIR.exists():
            FILES_DIR.rename(old_files)
        stage_chats.rename(CHATS_DIR)
        stage_files.rename(FILES_DIR)

        CHATS_DIR.mkdir(parents=True, exist_ok=True)
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        reg = {"chats": [], "current": None}
        for _cid, _payload, chat in chat_payloads:
            cid = chat["id"]
            path = CHATS_DIR / f"chat_{cid}.jsonl"
            reg["chats"].append({
                "id": cid,
                "title": chat.get("title", "New chat"),
                "created_at": chat.get("created_at", time.time()),
                "updated_at": chat.get("updated_at", time.time()),
                "mode": chat.get("mode"),
                "mode_locked": bool(chat.get("mode_locked", False)),
                "path": str(path),
            })
            reg["current"] = cid
        _save_registry(reg)
        if reg["current"]:
            CURRENT_CHAT_FILE.write_text(reg["current"], encoding="utf-8")
        elif CURRENT_CHAT_FILE.exists():
            CURRENT_CHAT_FILE.unlink()

        if state.get("macros") is not None:
            (ROOT / "macros.json").write_text(
                json.dumps(state["macros"], indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        shutil.rmtree(old_chats, ignore_errors=True)
        shutil.rmtree(old_files, ignore_errors=True)
        shutil.rmtree(stage, ignore_errors=True)
        return {"ok": True, "chats_restored": len(chat_payloads),
                "files_restored": len(decoded_files)}
    except Exception as e:
        # Best-effort rollback if replacement failed.
        try:
            if CHATS_DIR.exists() and old_chats.exists():
                shutil.rmtree(CHATS_DIR, ignore_errors=True)
            if FILES_DIR.exists() and old_files.exists():
                shutil.rmtree(FILES_DIR, ignore_errors=True)
            if old_chats.exists():
                old_chats.rename(CHATS_DIR)
            if old_files.exists():
                old_files.rename(FILES_DIR)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        return {"ok": False, "error": f"restore failed: {type(e).__name__}: {e}"}


def _restore_from_zip_bytes(data: bytes) -> dict:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            manifest = json.loads(z.read("manifest.json").decode("utf-8"))
            files_b64: dict[str, str] = {}
            for name in z.namelist():
                if name.startswith("files/") and not name.endswith("/"):
                    rel = name[len("files/"):]
                    files_b64[rel] = base64.b64encode(z.read(name)).decode("ascii")
            state = {**manifest, "files": files_b64}
    except Exception as e:
        return {"ok": False, "error": f"zip parse failed: {type(e).__name__}: {e}"}
    return _restore_from_json(state)


def import_backup(data: bytes, filename: str = "") -> dict:
    if len(data) >= 2 and data[:2] == b"PK":
        return _restore_from_zip_bytes(data)
    try:
        state = json.loads(data.decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": f"json parse failed: {type(e).__name__}: {e}"}
    return _restore_from_json(state)


def backup_stats() -> dict:
    """Return size of files/ so the UI can warn on huge exports."""
    total = 0
    count = 0
    for p in FILES_DIR.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
                count += 1
            except Exception:
                continue
    return {"files_count": count, "total_bytes": total}


# ============================================================
# recall
# ============================================================

def recall(query: str, current_chat_id: str | None = None,
           emit=None) -> str | None:
    """Adaptive cross-chat recall with bounded quality-first fan-out.

    The first pass is cheap. If confidence is low, a deeper local search is
    performed. Only then may the optional semantic index be consulted. The
    final context is compacted and diversity-limited before reaching a model.
    """
    if not AUTO_RECALL or not query or not query.strip():
        return None

    def progress(stage, detail="", elapsed=None):
        if emit:
            event={"type":"memory_search","stage":stage,"detail":detail}
            if elapsed is not None: event["elapsed"]=round(elapsed,4)
            try: emit(event)
            except Exception: pass

    t0=time.time(); cats=_memory_query_categories(query)
    try:
        from memory_index import search as memory_search
        progress("start", "searching relevant memory")
        # Pass 1: precision-oriented search. Keep candidate count larger than
        # injection count so reranking has room without enlarging model context.
        res=memory_search(query, limit=max(8, RECALL_K*4),
                          current_chat_id=current_chat_id, categories=cats, deep=False)
        progress("fast", ", ".join(res.get("passes") or []) or "index")

        # Pass 2: widen only when evidence is weak/ambiguous. This is the main
        # quality safeguard: speed comes from early exits, not lower standards.
        if bool(res.get("ambiguous")) or len(res.get("results") or []) < RECALL_K:
            res=memory_search(query, limit=max(10, RECALL_K*5),
                              current_chat_id=current_chat_id, categories=cats, deep=True)
            progress("deep", ", ".join(res.get("passes") or []) or "expanded search")

        hits=res.get("results") or []
        if hits:
            # Prefer high-confidence hits, but preserve a little diversity so a
            # single chat/category cannot crowd out a conflicting older decision.
            min_score=max(0.55, RECALL_MIN_SCORE)
            strong=[h for h in hits if float(h.get("score",0)) >= min_score]
            pool=strong or hits
            selected=[]; per_cat={}
            for h in pool:
                hcats=h.get("categories") or ["memory"]
                cat=hcats[0] if hcats else "memory"
                if per_cat.get(cat,0) >= MEMORY_MAX_PER_CATEGORY:
                    continue
                selected.append(h); per_cat[cat]=per_cat.get(cat,0)+1
                if len(selected)>=RECALL_K: break
            if not selected:
                selected=pool[:RECALL_K]

            lines=[]; total=0
            for h in selected:
                text=str(h.get("text") or "").replace("\n"," ").strip()[:MEMORY_MAX_SNIPPET]
                line=f"- [{(h.get('categories') or ['memory'])[0]} · {h.get('chat_title','Chat')}] {text}"
                if total+len(line)>MEMORY_MAX_INJECTION_CHARS: break
                lines.append(line); total+=len(line)
            if lines and (strong or len(hits)>=RECALL_K):
                progress("complete", f"{len(lines)} memories selected", time.time()-t0)
                return "\n".join(lines)

        # Optional semantic fallback only after local retrieval failed or was
        # ambiguous. It is never part of the default hot path.
        if SEMANTIC_RECALL and (INDEX_DIR/"vectors.npy").exists() and (INDEX_DIR/"meta.jsonl").exists():
            progress("semantic", "local lexical recall was ambiguous")
            from tools.index import index_search
            sres=index_search(query,k=max(RECALL_K*2,6))
            hits=[r for r in (sres.get("results") or []) if float(r.get("score",0))>=RECALL_MIN_SCORE]
            if hits:
                lines=[]; total=0
                for h in hits[:RECALL_K]:
                    text=str(h.get("text") or "").replace("\n"," ").strip()[:MEMORY_MAX_SNIPPET]
                    line=f"- [semantic · {Path(h.get('source','')).name}] {text}"
                    if total+len(line)>MEMORY_MAX_INJECTION_CHARS: break
                    lines.append(line); total+=len(line)
                if lines:
                    progress("complete", f"{len(lines)} semantic memories selected", time.time()-t0)
                    return "\n".join(lines)
    except Exception:
        pass

    # Compatibility fallback for old installations without the derived index.
    try:
        if MEMORY_INDEX.exists():
            import re
            stop={"what","when","where","which","that","this","with","from","about","have","does","did","you","your","and","the","for","are","was","were","into","then","than","just","like"}
            terms={t for t in re.findall(r"[a-z0-9_'-]{3,}",query.lower()) if t not in stop}
            entries=[]
            for line in MEMORY_INDEX.read_text(encoding="utf-8").splitlines()[-5000:]:
                try: e=json.loads(line)
                except Exception: continue
                if e.get("chat_id")==current_chat_id: continue
                text=str(e.get("text") or "").lower(); ecats=set(e.get("categories") or [])
                score=sum(1 for t in terms if t in text)+(2 if cats and cats&ecats else 0)
                if score: entries.append((score,e.get("ts",0),e))
            entries.sort(key=lambda x:(x[0],x[1]),reverse=True)
            compact=_compact_memory([e for _,_,e in entries[:max(RECALL_K*4,12)]], current_chat_id, query)
            if compact:
                progress("fallback","catalog scan",time.time()-t0)
                return compact
    except Exception:
        pass
    progress("complete","no sufficiently relevant memory",time.time()-t0)
    return None

