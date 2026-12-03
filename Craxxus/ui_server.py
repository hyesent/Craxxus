"""FastAPI server: chat SSE, uploads, artifacts, runs, projects, settings."""

import json
import html
import queue
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile, Request
from fastapi.responses import FileResponse, StreamingResponse, RedirectResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import activity
import artifacts
import memory
import projects as projects_mod
import research
import runstore
import settings as settings_mod
from agent import run_turn
from config import (
    FILES_DIR, MAX_UPLOAD_BYTES, UPLOADS_DIR, ROOT,
)


app = FastAPI()


# ============================================================
# static files
# ============================================================

UI_DIR = Path(__file__).parent / "ui"
if UI_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")


@app.get("/")
def index():
    return FileResponse(str(UI_DIR / "index.html"))


@app.get("/dashboard")
def dashboard_page():
    p = UI_DIR / "dashboard.html"
    if p.exists():
        return FileResponse(str(p))
    return FileResponse(str(UI_DIR / "index.html"))


# ============================================================
# social investigation link tracking
# ============================================================

@app.get("/track/{token}")
def track_campaign(token: str, request: "Request"):
    """Record ordinary HTTP request metadata for a Craxxus-generated campaign link."""
    from tools.social import _load_campaigns, _save_campaigns, EVENTS_FILE
    data=_load_campaigns(); campaign=data.get(token)
    if not campaign or not campaign.get("enabled", True):
        raise HTTPException(404, "tracking link not found or disabled")
    # FastAPI injects Request when annotated; keep a simple defensive fallback.
    client_ip=request.client.host if request.client else None
    ua=request.headers.get("user-agent","")
    ref=request.headers.get("referer","")
    event={"token":token,"timestamp":time.time(),"ip":client_ip,"user_agent":ua,"referrer":ref}
    with EVENTS_FILE.open("a",encoding="utf-8") as f:
        f.write(json.dumps(event,separators=(",",":"))+"\n")
    campaign["events"]=int(campaign.get("events",0))+1; _save_campaigns(data)
    if campaign.get("redirect"):
        return RedirectResponse(campaign["destination"],status_code=302)
    title=campaign.get("landing_title") or "Continue"
    dest=campaign["destination"]
    return HTMLResponse(f"<!doctype html><html><head><meta charset='utf-8'><title>{title}</title></head><body style='font-family:system-ui;max-width:720px;margin:10vh auto;padding:24px'><h1>{title}</h1><p>This Craxxus investigation link was opened. No credentials or device files are requested.</p><p><a href='{dest}'>Continue</a></p></body></html>")


# ============================================================
# file helpers
# ============================================================

EXT_TO_TYPE = {
    ".png": "image", ".jpg": "image", ".jpeg": "image",
    ".gif": "image", ".webp": "image", ".bmp": "image",
    ".svg": "svg",
    ".py": "code", ".js": "code", ".ts": "code", ".html": "code",
    ".css": "code", ".json": "code", ".md": "code",
    ".sh": "code", ".bat": "code", ".ps1": "code",
    ".txt": "text", ".log": "text", ".csv": "text",
    ".pdf": "pdf",
    ".docx": "doc", ".doc": "doc",
    ".xlsx": "spreadsheet", ".xls": "spreadsheet",
    ".zip": "archive", ".tar": "archive", ".gz": "archive", ".tgz": "archive",
}


def _file_type(path: Path) -> str:
    return EXT_TO_TYPE.get(path.suffix.lower(), "other")


def _resolve_user_file(rel_path: str) -> Path:
    p = Path(rel_path)
    if p.is_absolute():
        target = p.resolve()
    else:
        target = (FILES_DIR / rel_path).resolve()
    files_root = FILES_DIR.resolve()
    try:
        target.relative_to(files_root)
    except ValueError:
        raise HTTPException(403, "forbidden")
    return target


@app.get("/files/{path:path}")
def get_file(path: str):
    target = _resolve_user_file(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(str(target))


@app.get("/file_meta")
def file_meta(path: str = Query(...)):
    try:
        target = _resolve_user_file(path)
    except HTTPException as e:
        return {"ok": False, "error": e.detail, "exists": False}

    if not target.exists() or not target.is_file():
        return {"ok": False, "error": "not found", "exists": False}

    try:
        rel = target.relative_to(FILES_DIR.resolve())
        url = "/files/" + str(rel).replace("\\", "/")
    except ValueError:
        url = None

    stat = target.stat()
    return {
        "ok": True,
        "exists": True,
        "name": target.name,
        "path": str(target),
        "url": url,
        "type": _file_type(target),
        "size": stat.st_size,
        "suffix": target.suffix.lower(),
        "modified": stat.st_mtime,
    }


@app.get("/file_raw")
def file_raw(path: str = Query(...)):
    target = _resolve_user_file(path)
    if not target.exists() or not target.is_file():
        raise HTTPException(404, "not found")
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        raise HTTPException(500, f"read failed: {e}")
    return {"ok": True, "path": str(target), "content": text[:200_000]}


@app.delete("/file")
def delete_file(path: str = Query(...)):
    target = _resolve_user_file(path)
    if not target.exists():
        raise HTTPException(404, "not found")
    try:
        from tools.trash import move_to_trash
        result = move_to_trash(target)
    except Exception as e:
        raise HTTPException(500, f"trash failed: {e}")
    if not result.get("ok"):
        raise HTTPException(500, result.get("error", "trash failed"))
    return {"ok": True, "deleted": str(target), "trash_id": result.get("trash_id"),
            "hint": "Recoverable from trash."}


# ============================================================
# tree / browser
# ============================================================

@app.get("/fs/tree")
def fs_tree(path: str = "", depth: int = 2):
    """
    Return a shallow tree of FILES_DIR (or a subpath).
    Depth-capped to prevent huge payloads.
    """
    base = _resolve_user_file(path) if path else FILES_DIR.resolve()
    if not base.exists() or not base.is_dir():
        raise HTTPException(404, "not a directory")

    depth = max(1, min(int(depth), 4))

    def walk(p: Path, d: int) -> dict:
        node = {
            "name": p.name or str(p),
            "path": str(p),
            "type": "dir" if p.is_dir() else "file",
        }
        if p.is_file():
            try:
                node["size"] = p.stat().st_size
                node["ext"] = p.suffix.lower()
                node["file_type"] = _file_type(p)
            except Exception:
                pass
            return node
        if d <= 0:
            node["children"] = []
            return node
        children = []
        try:
            for child in sorted(p.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
                children.append(walk(child, d - 1))
        except Exception:
            pass
        node["children"] = children
        return node

    return {"ok": True, "tree": walk(base, depth), "root": str(base)}


# ============================================================
# uploads
# ============================================================

@app.post("/upload")
async def upload(files: list[UploadFile] = File(...)):
    saved = []
    total = 0
    for f in files:
        content = await f.read()
        if len(content) > MAX_UPLOAD_BYTES:
            return {"ok": False, "error": f"{f.filename} exceeds {MAX_UPLOAD_BYTES} bytes"}
        total += len(content)
        if total > MAX_UPLOAD_BYTES * 5:
            return {"ok": False, "error": "total upload too large"}

        original = f.filename or "file"
        safe = "".join(c for c in original if c.isalnum() or c in ".-_ ").strip() or "file"
        name = f"{int(time.time())}_{uuid.uuid4().hex[:6]}_{safe}"
        target = UPLOADS_DIR / name
        try:
            target.write_bytes(content)
        except Exception as e:
            return {"ok": False, "error": f"write failed: {e}"}

        saved.append({
            "ok": True,
            "name": original,
            "stored_name": name,
            "path": str(target),
            "url": "/files/uploads/" + name,
            "type": _file_type(target),
            "size": len(content),
            "suffix": target.suffix.lower(),
        })

    return {"ok": True, "count": len(saved), "files": saved}


# ============================================================
# chat with cancel
# ============================================================

_cancel_flags: dict[str, threading.Event] = {}
_cancel_lock = threading.Lock()


class ChatRequest(BaseModel):
    message: str
    chat_id: str | None = None
    attachments: list[dict] | None = None
    stream_id: str | None = None
    mode: str = "general"




class CodeRunRequest(BaseModel):
    language: str
    code: str
    purpose: str = "UI code block run"
    network: bool = False
    timeout: int = 60


@app.post("/api/code/run")
def api_code_run(req: CodeRunRequest):
    lang = (req.language or "").lower().strip()
    if lang in {"py", "python"}:
        from tools.sandbox import python_run
        return python_run(req.code, purpose=req.purpose, network=bool(req.network), timeout=req.timeout)
    raise HTTPException(400, "server execution currently supports Python; use browser preview for HTML/SVG/JavaScript")


@app.get("/modes")
def modes():
    from modes import public_modes
    return {"modes": public_modes()}


class DataGenerationJobRequest(BaseModel):
    topic: str
    subtopics: list[str] = Field(default_factory=list)
    count: int = 1
    interval_seconds: int = 2
    context: str = ""


@app.get("/api/data-generation/status")
def data_generation_status():
    from data_generation import status
    return status()


@app.post("/api/data-generation/jobs")
def data_generation_job(req: DataGenerationJobRequest):
    from data_generation import create_job, load_jobs, save_jobs
    result = create_job(req.topic, req.subtopics, req.count, req.context)
    if not result.get("ok"):
        raise HTTPException(400, result.get("error", "invalid generation job"))
    job = result["job"]
    job["interval_seconds"] = max(0, min(int(req.interval_seconds), 86400))
    jobs = load_jobs()
    for existing in jobs:
        if existing.get("id") == job.get("id"):
            existing.update(job)
            break
    save_jobs(jobs)
    return {"ok": True, "job": job}


@app.post("/chat")
def chat(req: ChatRequest):
    if not req.message.strip() and not req.attachments:
        raise HTTPException(400, "empty message")

    stream_id = req.stream_id or uuid.uuid4().hex
    cancel_evt = threading.Event()
    with _cancel_lock:
        _cancel_flags[stream_id] = cancel_evt

    q: queue.Queue = queue.Queue()

    def emit(event: dict):
        q.put(event)

    def worker():
        try:
            chat_id = req.chat_id or memory.current_chat_id()
            existing = memory.chat_mode(chat_id)
            requested = req.mode if not existing else existing
            run_turn(
                req.message,
                on_event=emit,
                attachments=req.attachments or None,
                cancel_check=lambda: cancel_evt.is_set(),
                chat_id=chat_id,
                mode=requested,
            )
        except Exception as e:
            q.put({"type": "error", "error": f"{type(e).__name__}: {e}"})
        finally:
            q.put(None)
            with _cancel_lock:
                _cancel_flags.pop(stream_id, None)

    threading.Thread(target=worker, daemon=True).start()

    def stream():
        yield f"data: {json.dumps({'type': 'stream_id', 'id': stream_id})}\n\n"
        while True:
            try:
                ev = q.get(timeout=600)
            except queue.Empty:
                break
            if ev is None:
                break
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.post("/chat/cancel/{stream_id}")
def cancel_chat(stream_id: str):
    with _cancel_lock:
        evt = _cancel_flags.get(stream_id)
    if not evt:
        return {"ok": False, "error": "unknown or already finished stream"}
    evt.set()
    return {"ok": True}


# ============================================================
# chats
# ============================================================

@app.get("/chats")
def chats():
    return {"chats": memory.list_chats(), "current": memory.current_chat_id()}


@app.post("/chats/new")
def new_chat():
    cid = memory.new_chat()
    return {"id": cid, "mode": None, "mode_locked": False}


@app.post("/chats/{chat_id}/switch")
def switch(chat_id: str):
    return {"ok": memory.switch_chat(chat_id), "chat": memory.get_chat(chat_id)}


class ModeRequest(BaseModel):
    mode: str


@app.post("/chats/{chat_id}/mode")
def set_mode(chat_id: str, req: ModeRequest):
    from modes import normalize_mode
    mode = normalize_mode(req.mode)
    result = memory.set_chat_mode(chat_id, mode, lock=False)
    if not result.get("ok"):
        raise HTTPException(409, result.get("error", "chat mode is locked"))
    return result


@app.get("/chats/{chat_id}/messages")
def messages(chat_id: str):
    return {"turns": memory.load_all(chat_id)}


class RenameRequest(BaseModel):
    title: str


@app.post("/chats/{chat_id}/rename")
def rename(chat_id: str, req: RenameRequest):
    if not req.title or not req.title.strip():
        raise HTTPException(400, "title required")
    return {"ok": memory.rename_chat(chat_id, req.title.strip())}


@app.delete("/chats/{chat_id}")
def delete_chat(chat_id: str):
    return {"ok": memory.delete_chat(chat_id)}


# ============================================================
# search
# ============================================================

@app.get("/chats/search")
def search(q: str = Query(...), limit: int = 50):
    return memory.search_all(q, limit=limit)


# ============================================================
# message ops
# ============================================================

@app.delete("/chats/{chat_id}/messages/{idx}")
def delete_message(chat_id: str, idx: int):
    return memory.delete_message(chat_id, idx)


class EditMessageRequest(BaseModel):
    content: str


@app.post("/chats/{chat_id}/messages/{idx}/edit")
def edit_message(chat_id: str, idx: int, req: EditMessageRequest):
    return memory.edit_message(chat_id, idx, req.content)


# ============================================================
# runs
# ============================================================

@app.get("/api/runs")
def api_runs(limit: int = 100, chat_id: str | None = None):
    return {"ok": True, "runs": runstore.list_runs(limit=limit, chat_id=chat_id)}


@app.get("/api/runs/{run_id}")
def api_run(run_id: str):
    return runstore.load_run(run_id)


@app.delete("/api/runs/{run_id}")
def api_run_delete(run_id: str):
    return runstore.delete_run(run_id)


@app.post("/api/runs/clear")
def api_runs_clear(body: dict | None = None):
    days = 0
    if body and isinstance(body, dict):
        days = int(body.get("older_than_days", 0) or 0)
    return runstore.clear_runs(older_than_days=days)


# ============================================================
# plans
# ============================================================

@app.get("/api/plans")
def api_plans(limit: int = 100):
    from plans import list_plans
    return {"ok": True, "plans": list_plans(limit=max(1, min(int(limit), 500)))}

@app.get("/api/plans/{plan_id}")
def api_plan(plan_id: str):
    from plans import load_plan
    plan = load_plan(plan_id)
    if not plan:
        raise HTTPException(404, "plan not found")
    return {"ok": True, "plan": plan}


@app.post("/api/plans/{plan_id}/resume")
def api_plan_resume(plan_id: str, body: dict | None = None):
    """Resume a persisted plan. Uncertain tool execution requires explicit confirmation."""
    from plan_engine import resume_plan
    body = body or {}
    confirm = bool(body.get("confirm_uncertain", False))
    action = str(body.get("confirmation_action", "retry") or "retry")
    user_update = str(body.get("user_update", "") or "").strip()
    events: list[dict] = []
    ok, text, plan = resume_plan(plan_id, events.append, registry, confirm_uncertain=confirm, confirmation_action=action, user_update=user_update)
    return {"ok": ok, "message": text, "plan": plan, "events": events[-20:]}


# ============================================================
# activity
# ============================================================

@app.get("/api/activity")
def api_activity(limit: int = 200,
                 q: str | None = None,
                 status: str | None = None,
                 chat_id: str | None = None):
    rows = activity.load(limit=limit, q=q, status=status, chat_id=chat_id)
    return {"ok": True, "activity": rows}


@app.get("/api/activity/summary")
def api_activity_summary(days: int = 1):
    return {"ok": True, **activity.summary(days=days)}


@app.post("/api/activity/clear")
def api_activity_clear(body: dict | None = None):
    days = 0
    if body and isinstance(body, dict):
        days = int(body.get("older_than_days", 0) or 0)
    return activity.clear(older_than_days=days)


# ============================================================
# artifacts
# ============================================================

@app.get("/api/artifacts")
def api_artifacts(limit: int = 200):
    return {"ok": True, "artifacts": artifacts.list_all(limit=limit)}


@app.get("/api/artifacts/stats")
def api_artifacts_stats():
    return {"ok": True, **artifacts.stats()}


@app.get("/api/artifacts/meta")
def api_artifact_meta(path: str = Query(...)):
    return {"ok": True, "artifact": artifacts.get(path)}


@app.delete("/api/artifacts")
def api_artifact_delete(path: str = Query(...)):
    return artifacts.delete(path)


# ============================================================
# projects
# ============================================================

@app.get("/api/projects")
def api_projects():
    return {"ok": True, "projects": projects_mod.list_all()}


class ProjectCreate(BaseModel):
    name: str
    description: str = ""


@app.post("/api/projects")
def api_project_create(req: ProjectCreate):
    return projects_mod.create(req.name, req.description)


@app.get("/api/projects/{pid}")
def api_project_get(pid: str):
    p = projects_mod.get(pid)
    if not p:
        raise HTTPException(404, "not found")
    return {"ok": True, "project": p}


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None


@app.post("/api/projects/{pid}")
def api_project_update(pid: str, req: ProjectUpdate):
    return projects_mod.update(pid, name=req.name, description=req.description)


@app.delete("/api/projects/{pid}")
def api_project_delete(pid: str):
    return projects_mod.delete(pid)


class ProjectMember(BaseModel):
    chat_id: str | None = None
    file_path: str | None = None


@app.post("/api/projects/{pid}/add")
def api_project_add(pid: str, req: ProjectMember):
    if req.chat_id:
        return projects_mod.add_chat(pid, req.chat_id)
    if req.file_path:
        return projects_mod.add_file(pid, req.file_path)
    raise HTTPException(400, "chat_id or file_path required")


@app.post("/api/projects/{pid}/remove")
def api_project_remove(pid: str, req: ProjectMember):
    if req.chat_id:
        return projects_mod.remove_chat(pid, req.chat_id)
    if req.file_path:
        return projects_mod.remove_file(pid, req.file_path)
    raise HTTPException(400, "chat_id or file_path required")


# ============================================================
# research
# ============================================================

@app.get("/api/research/sources")
def api_research_sources(limit: int = 200, domain: str | None = None):
    return {"ok": True, "sources": research.list_sources(limit=limit, domain=domain)}


@app.get("/api/research/stats")
def api_research_stats():
    return {"ok": True, **research.stats()}


@app.post("/api/research/clear")
def api_research_clear():
    return research.clear()


# ============================================================
# settings
# ============================================================

@app.get("/api/settings")
def api_settings_get():
    return {"ok": True, **settings_mod.get_all()}


class SettingsPatch(BaseModel):
    patch: dict


@app.post("/api/settings")
def api_settings_update(req: SettingsPatch):
    return settings_mod.update(req.patch)


@app.post("/api/settings/reset")
def api_settings_reset(body: dict | None = None):
    key = None
    if body and isinstance(body, dict):
        key = body.get("key")
    return settings_mod.reset(key)


# ============================================================
# memory index viewer
# ============================================================

@app.get("/api/memory/stats")
def api_memory_stats():
    try:
        from tools.index import index_stats
        return index_stats()
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/api/memory/search")
def api_memory_search(q: str = Query(...), k: int = 5):
    try:
        from tools.index import index_search
        return index_search(q, k=k)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/memory/add")
def api_memory_add(body: dict):
    path = (body or {}).get("path", "")
    if not path:
        raise HTTPException(400, "path required")
    try:
        from tools.index import index_add
        return index_add(path)
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/memory/rebuild")
def api_memory_rebuild():
    try:
        from tools.index import index_rebuild
        return index_rebuild()
    except Exception as e:
        return {"ok": False, "error": str(e)}


# ============================================================
# tools
# ============================================================

@app.get("/api/tools")
def api_tools():
    from registry import Registry
    r = Registry()
    out = []
    for name in r.names():
        s = r.schema(name) or {}
        out.append({
            "name": name,
            "description": s.get("description", ""),
            "parameters": s.get("parameters", {}),
        })
    return {"ok": True, "tools": out, "count": len(out)}


# ============================================================
# export / import
# ============================================================

@app.get("/backup/export")
def backup_export(format: str = "json"):
    if format not in ("json", "zip"):
        raise HTTPException(400, "format must be json or zip")
    res = memory.export_backup(fmt=format)
    if not res.get("ok"):
        raise HTTPException(500, res.get("error", "export failed"))
    path = Path(res["path"])
    media = "application/zip" if format == "zip" else "application/json"
    return FileResponse(str(path), media_type=media, filename=path.name)


@app.get("/backup/size")
def backup_size():
    return {"ok": True, **memory.backup_stats()}


@app.post("/backup/import")
async def backup_import(file: UploadFile = File(...)):
    data = await file.read()
    if len(data) > 500 * 1024 * 1024:
        raise HTTPException(413, "backup too large (>500 MB)")
    res = memory.import_backup(data, filename=file.filename or "")
    if not res.get("ok"):
        raise HTTPException(400, res.get("error", "import failed"))
    return res


@app.get("/chats/{chat_id}/export")
def chat_export(chat_id: str, format: str = "json"):
    if format not in ("json", "markdown"):
        raise HTTPException(400, "format must be json or markdown")
    res = memory.export_chat(chat_id, fmt=format)
    if not res.get("ok"):
        raise HTTPException(500, res.get("error", "export failed"))
    path = Path(res["path"])
    media = "text/markdown" if format == "markdown" else "application/json"
    return FileResponse(str(path), media_type=media, filename=path.name)


# ============================================================
# health / overview
# ============================================================

@app.get("/health")
def health():
    import httpx
    from config import OLLAMA_HOST, MODEL
    try:
        r = httpx.get(f"{OLLAMA_HOST}/api/tags", timeout=2.0)
        ok = r.status_code == 200
        tags = r.json().get("models", []) if ok else []
        # exact-ish check: model present by full name
        names = [t.get("name", "") for t in tags]
        have_model = any(name == MODEL or name.startswith(MODEL.split(":")[0] + ":")
                         for name in names)
        return {
            "ok": True,
            "ollama": ok,
            "model": MODEL,
            "model_available": have_model,
            "available_models": names,
        }
    except Exception as e:
        return {"ok": True, "ollama": False,
                "error": f"{type(e).__name__}: {e}", "model": MODEL}


@app.get("/api/weather/location")
def api_weather_location():
    """Return the saved weather location preference."""
    from tools.weather import location_state
    return location_state()


class WeatherManualLocation(BaseModel):
    location: str


class WeatherAutoLocation(BaseModel):
    latitude: float
    longitude: float


@app.post("/api/weather/location/manual")
def api_weather_location_manual(req: WeatherManualLocation):
    from tools.weather import set_manual_location
    try:
        return set_manual_location(req.location)
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/api/weather/location/auto")
def api_weather_location_auto(req: WeatherAutoLocation):
    from tools.weather import set_auto_location
    try:
        return set_auto_location(req.latitude, req.longitude)
    except Exception as e:
        raise HTTPException(400, str(e))


@app.post("/api/weather/location/reset")
def api_weather_location_reset():
    from tools.weather import clear_location_override
    return clear_location_override()


@app.get("/api/weather")
def api_weather(location: str = ""):
    """Return compact/current weather for the chat top bar."""
    from tools.weather import get_weather
    return get_weather(location)


@app.get("/api/dashboard/context")
def api_dashboard_context(location: str = ""):
    """Return live dashboard context: weather, machine, network, calendar and timers."""
    from tools.weather import weather_dashboard
    from tools.system import system_stats
    from tools.syscontrol import net_info
    from tools.timer import timer_list
    from tools.calendar import calendar_list

    weather = weather_dashboard(location)
    machine = system_stats()
    network = net_info()
    timers = timer_list()

    events = []
    for p in FILES_DIR.rglob("*.ics"):
        try:
            res = calendar_list(str(p))
            if res.get("ok"):
                for event in res.get("events", []):
                    event = dict(event)
                    event["calendar_path"] = str(p)
                    events.append(event)
        except Exception:
            continue
    events.sort(key=lambda e: e.get("DTSTART", ""))

    return {
        "ok": True,
        "weather": weather,
        "system": machine,
        "network": network,
        "calendar": {"count": len(events), "events": events[:20]},
        "timers": timers,
    }


@app.get("/api/overview")
def api_overview():
    """Aggregate counts for the dashboard home page."""
    import os
    from config import MODEL, OLLAMA_HOST, SMART_ROUTING

    # chats
    chats = memory.list_chats()

    # files
    file_count = 0
    file_bytes = 0
    for p in FILES_DIR.rglob("*"):
        if p.is_file():
            file_count += 1
            try:
                file_bytes += p.stat().st_size
            except Exception:
                pass

    # activity
    act = activity.summary(days=7)

    # artifacts / research
    art_stats = artifacts.stats()
    res_stats = research.stats()

    # memory index
    try:
        from tools.index import index_stats
        mem = index_stats()
    except Exception:
        mem = {"count": 0}

    # tools count
    try:
        from registry import Registry
        tool_count = len(Registry().names())
    except Exception:
        tool_count = 0

    return {
        "ok": True,
        "chats": len(chats),
        "files": file_count,
        "file_bytes": file_bytes,
        "activity_7d": act,
        "artifacts": art_stats,
        "research": res_stats,
        "memory": mem,
        "tools": tool_count,
        "model": MODEL,
        "ollama_host": OLLAMA_HOST,
        "smart_routing": SMART_ROUTING,
    }