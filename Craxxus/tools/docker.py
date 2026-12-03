"""Docker control — list, inspect, run."""

def _docker(args: list, timeout: int = 30) -> dict:
    import subprocess
    try:
        proc = subprocess.run(
            ["docker"] + args,
            capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace",
        )
        return {
            "ok": proc.returncode == 0,
            "stdout": (proc.stdout or "")[:6000],
            "stderr": (proc.stderr or "")[:2000],
        }
    except FileNotFoundError:
        return {"ok": False, "error": "docker not installed or not on PATH"}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def docker_ps(all_containers: bool = False) -> dict:
    args = ["ps", "--format", "{{.ID}}\t{{.Image}}\t{{.Status}}\t{{.Names}}"]
    if all_containers:
        args.insert(1, "-a")
    return _docker(args)


def docker_images() -> dict:
    return _docker(["images", "--format", "{{.Repository}}:{{.Tag}}\t{{.Size}}"])


def docker_start(name: str) -> dict:
    return _docker(["start", name])


def docker_stop(name: str) -> dict:
    return _docker(["stop", name])


def docker_logs(name: str, tail: int = 100) -> dict:
    return _docker(["logs", "--tail", str(int(tail)), name])


def docker_run(image: str, name: str = "", detach: bool = True) -> dict:
    args = ["run"]
    if detach:
        args.append("-d")
    if name:
        args.extend(["--name", name])
    args.append(image)
    return _docker(args)


TOOLS = {
    "docker_ps": {
        "fn": docker_ps,
        "schema": {
            "name": "docker_ps",
            "description": "List Docker containers.",
            "parameters": {
                "type": "object",
                "properties": {"all_containers": {"type": "boolean", "description": "Include stopped ones."}},
                "required": [],
            },
        },
    },
    "docker_images": {
        "fn": docker_images,
        "schema": {
            "name": "docker_images",
            "description": "List Docker images.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    "docker_start": {
        "fn": docker_start,
        "schema": {
            "name": "docker_start",
            "description": "Start a stopped container.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    "docker_stop": {
        "fn": docker_stop,
        "schema": {
            "name": "docker_stop",
            "description": "Stop a running container.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    "docker_logs": {
        "fn": docker_logs,
        "schema": {
            "name": "docker_logs",
            "description": "Show recent logs from a container.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "tail": {"type": "integer", "description": "Default 100 lines."},
                },
                "required": ["name"],
            },
        },
    },
}