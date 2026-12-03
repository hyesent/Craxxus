"""Archive tools: zip and tar create/list/extract."""

import tarfile
import zipfile
from pathlib import Path

from config import FILES_DIR


ARCHIVE_DIR = FILES_DIR / "archives"
ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)


def _resolve(path: str) -> Path:
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = FILES_DIR / p
    return p


def _safe_extract_path(base: Path, member_name: str) -> Path:
    """Prevent zip-slip: member path must stay inside base."""
    target = (base / member_name).resolve()
    base_r = base.resolve()
    if not str(target).startswith(str(base_r)):
        raise ValueError(f"unsafe path in archive: {member_name}")
    return target


# ----------------------------------------------------------------- zip

def zip_list(path: str) -> dict:
    """List contents of a zip file."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        with zipfile.ZipFile(p) as z:
            entries = []
            for info in z.infolist():
                entries.append({
                    "name": info.filename,
                    "size": info.file_size,
                    "is_dir": info.is_dir(),
                })
        return {"ok": True, "path": str(p), "count": len(entries), "entries": entries}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def zip_extract(path: str, dest: str = "") -> dict:
    """Extract a zip to a destination directory."""
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    if dest:
        out = _resolve(dest)
    else:
        out = ARCHIVE_DIR / p.stem
    out.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(p) as z:
            for info in z.infolist():
                _safe_extract_path(out, info.filename)
            z.extractall(out)
        # count extracted
        n = sum(1 for _ in out.rglob("*") if _.is_file())
        return {"ok": True, "extracted_to": str(out), "files": n}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def zip_create(paths: list, out_name: str = "archive.zip") -> dict:
    """Create a zip from a list of files/dirs. `paths` can be a comma-separated string."""
    if isinstance(paths, str):
        paths = [x.strip() for x in paths.split(",") if x.strip()]
    if not isinstance(paths, list) or not paths:
        return {"ok": False, "error": "paths must be a non-empty list"}

    if not out_name.endswith(".zip"):
        out_name += ".zip"
    out_path = ARCHIVE_DIR / out_name

    resolved = [_resolve(x) for x in paths]
    missing = [str(x) for x in resolved if not x.exists()]
    if missing:
        return {"ok": False, "error": f"paths not found: {missing}"}

    try:
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
            for src in resolved:
                if src.is_file():
                    z.write(src, arcname=src.name)
                else:
                    for f in src.rglob("*"):
                        if f.is_file():
                            z.write(f, arcname=str(f.relative_to(src.parent)))
        return {"ok": True, "path": str(out_path),
                "size": out_path.stat().st_size}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ----------------------------------------------------------------- tar

def tar_list(path: str) -> dict:
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    try:
        with tarfile.open(p) as t:
            entries = [{"name": m.name, "size": m.size, "is_dir": m.isdir()}
                       for m in t.getmembers()]
        return {"ok": True, "path": str(p), "count": len(entries), "entries": entries}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def tar_extract(path: str, dest: str = "") -> dict:
    p = _resolve(path)
    if not p.exists():
        return {"ok": False, "error": f"not found: {p}"}
    out = _resolve(dest) if dest else ARCHIVE_DIR / p.stem
    out.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(p) as t:
            for m in t.getmembers():
                _safe_extract_path(out, m.name)
            t.extractall(out)
        n = sum(1 for _ in out.rglob("*") if _.is_file())
        return {"ok": True, "extracted_to": str(out), "files": n}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def tar_create(paths, out_name: str = "archive.tar.gz") -> dict:
    if isinstance(paths, str):
        paths = [x.strip() for x in paths.split(",") if x.strip()]
    if not isinstance(paths, list) or not paths:
        return {"ok": False, "error": "paths must be a non-empty list"}
    if not (out_name.endswith(".tar.gz") or out_name.endswith(".tgz")
            or out_name.endswith(".tar")):
        out_name += ".tar.gz"
    out_path = ARCHIVE_DIR / out_name
    resolved = [_resolve(x) for x in paths]
    missing = [str(x) for x in resolved if not x.exists()]
    if missing:
        return {"ok": False, "error": f"paths not found: {missing}"}
    try:
        mode = "w:gz" if out_name.endswith((".gz", ".tgz")) else "w"
        with tarfile.open(out_path, mode) as t:
            for src in resolved:
                t.add(src, arcname=src.name)
        return {"ok": True, "path": str(out_path),
                "size": out_path.stat().st_size}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ----------------------------------------------------------------- schemas

TOOLS = {
    "zip_list": {
        "fn": zip_list,
        "schema": {
            "name": "zip_list",
            "description": "List what's inside a .zip file.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    "zip_extract": {
        "fn": zip_extract,
        "schema": {
            "name": "zip_extract",
            "description": "Extract a .zip file to a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "The .zip file."},
                    "dest": {"type": "string", "description": "Output dir. Default: ~/.myai/files/archives/<name>/"},
                },
                "required": ["path"],
            },
        },
    },
    "zip_create": {
        "fn": zip_create,
        "schema": {
            "name": "zip_create",
            "description": "Create a .zip from files or directories.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paths": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of files/dirs to zip.",
                    },
                    "out_name": {"type": "string", "description": "Output filename, e.g. 'backup.zip'."},
                },
                "required": ["paths"],
            },
        },
    },
    "tar_list": {
        "fn": tar_list,
        "schema": {
            "name": "tar_list",
            "description": "List contents of a .tar, .tar.gz, or .tgz file.",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
    },
    "tar_extract": {
        "fn": tar_extract,
        "schema": {
            "name": "tar_extract",
            "description": "Extract a .tar / .tar.gz / .tgz archive.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "dest": {"type": "string"},
                },
                "required": ["path"],
            },
        },
    },
    "tar_create": {
        "fn": tar_create,
        "schema": {
            "name": "tar_create",
            "description": "Create a .tar.gz archive from files/directories.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paths": {"type": "array", "items": {"type": "string"}},
                    "out_name": {"type": "string"},
                },
                "required": ["paths"],
            },
        },
    },
}