"""Processes, ports, network, services, env vars, startup, disk."""

import os
import platform


def _psutil():
    try:
        import psutil
    except ImportError:
        raise RuntimeError("psutil not installed")
    return psutil


def process_list(limit: int = 30) -> dict:
    """Top processes by CPU."""
    try:
        ps = _psutil()
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}
    procs = []
    try:
        for p in ps.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            try:
                procs.append({
                    "pid": p.info["pid"],
                    "name": (p.info["name"] or "")[:60],
                    "cpu": round(p.info.get("cpu_percent") or 0, 1),
                    "mem_pct": round(p.info.get("memory_percent") or 0, 1),
                })
            except Exception:
                continue
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    procs.sort(key=lambda x: -x["cpu"])
    return {"ok": True, "count": len(procs), "processes": procs[:limit]}


def process_kill(pid: int = 0, name: str = "") -> dict:
    if not pid and not name:
        return {"ok": False, "error": "pid or name required"}
    try:
        ps = _psutil()
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}

    killed = []
    try:
        for p in ps.process_iter(["pid", "name"]):
            try:
                if pid and p.info["pid"] == int(pid):
                    p.terminate()
                    killed.append(p.info["pid"])
                elif name and (p.info["name"] or "").lower() == name.lower():
                    p.terminate()
                    killed.append(p.info["pid"])
            except Exception:
                continue
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return {"ok": True, "killed": killed, "count": len(killed)}


def process_find_port(port: int) -> dict:
    try:
        ps = _psutil()
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}
    found = []
    try:
        for conn in ps.net_connections(kind="inet"):
            if conn.laddr and conn.laddr.port == int(port):
                if conn.pid:
                    try:
                        p = ps.Process(conn.pid)
                        found.append({
                            "pid": conn.pid,
                            "name": p.name(),
                            "status": conn.status,
                        })
                    except Exception:
                        found.append({"pid": conn.pid, "status": conn.status})
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return {"ok": True, "port": port, "count": len(found), "processes": found}


def net_info() -> dict:
    try:
        ps = _psutil()
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}
    try:
        ifaces = ps.net_if_addrs()
        stats = ps.net_if_stats()
        out = {}
        for name, addrs in ifaces.items():
            v4 = [a.address for a in addrs if a.family.name == "AF_INET"]
            v6 = [a.address for a in addrs if a.family.name == "AF_INET6"]
            out[name] = {
                "ipv4": v4,
                "ipv6": v6[:3],
                "up": stats.get(name).isup if stats.get(name) else None,
            }
        return {"ok": True, "interfaces": out}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def service_list() -> dict:
    """List services. Windows: Get-Service. Linux: systemctl list-units."""
    import subprocess
    if platform.system() == "Windows":
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-Service | Select-Object -First 100 | "
                 "ForEach-Object { \"$($_.Name)`t$($_.Status)\" }"],
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace",
            )
            lines = [l.strip() for l in (proc.stdout or "").splitlines() if l.strip()]
            return {"ok": True, "count": len(lines), "services": lines}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    else:
        try:
            proc = subprocess.run(
                ["systemctl", "list-units", "--type=service", "--no-pager"],
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace",
            )
            return {"ok": True, "output": (proc.stdout or "")[:6000]}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def service_control(name: str, action: str = "status") -> dict:
    """action: start / stop / restart / status"""
    if not name:
        return {"ok": False, "error": "name required"}
    if action not in ("start", "stop", "restart", "status"):
        return {"ok": False, "error": "action must be start/stop/restart/status"}
    import subprocess
    if platform.system() == "Windows":
        cmd = f"{action.capitalize()}-Service -Name '{name}' -ErrorAction Stop" \
              if action != "status" else f"Get-Service -Name '{name}'"
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace",
            )
            return {"ok": proc.returncode == 0,
                    "stdout": (proc.stdout or "")[:3000],
                    "stderr": (proc.stderr or "")[:2000]}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    else:
        try:
            proc = subprocess.run(
                ["sudo", "systemctl", action, name],
                capture_output=True, text=True, timeout=30,
                encoding="utf-8", errors="replace",
            )
            return {"ok": proc.returncode == 0,
                    "stdout": (proc.stdout or "")[:3000],
                    "stderr": (proc.stderr or "")[:2000]}
        except Exception as e:
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def env_get(name: str = "") -> dict:
    if name:
        return {"ok": True, "name": name, "value": os.environ.get(name, "")}
    keys = sorted(os.environ.keys())
    return {"ok": True, "count": len(keys), "keys": keys[:200]}


def env_set(name: str, value: str) -> dict:
    """Set for this process only (does not persist)."""
    if not name:
        return {"ok": False, "error": "name required"}
    os.environ[name] = value
    return {"ok": True, "note": "set for this process only; use shell for permanent"}


def startup_list() -> dict:
    """List startup entries (Windows only)."""
    import subprocess
    if platform.system() != "Windows":
        return {"ok": False, "error": "startup_list is Windows-only"}
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_StartupCommand | "
             "Select-Object Name,Command,Location | ConvertTo-Json -Depth 3"],
            capture_output=True, text=True, timeout=30,
            encoding="utf-8", errors="replace",
        )
        import json as _j
        try:
            data = _j.loads(proc.stdout or "[]")
        except Exception:
            data = proc.stdout
        return {"ok": True, "entries": data}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def disk_usage(path: str = "") -> dict:
    try:
        ps = _psutil()
    except RuntimeError as e:
        return {"ok": False, "error": str(e)}
    target = path or os.path.expanduser("~")
    try:
        du = ps.disk_usage(target)
        return {
            "ok": True, "path": target,
            "total_gb": round(du.total / 1e9, 2),
            "used_gb": round(du.used / 1e9, 2),
            "free_gb": round(du.free / 1e9, 2),
            "percent": du.percent,
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


TOOLS = {
    "process_list": {"fn": process_list, "schema": {"name": "process_list", "description": "List top processes by CPU usage.", "parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": []}}},
    "process_kill": {"fn": process_kill, "schema": {"name": "process_kill", "description": "Terminate a process by PID or name.", "parameters": {"type": "object", "properties": {"pid": {"type": "integer"}, "name": {"type": "string"}}, "required": []}}},
    "process_find_port": {"fn": process_find_port, "schema": {"name": "process_find_port", "description": "Find what process is using a port.", "parameters": {"type": "object", "properties": {"port": {"type": "integer"}}, "required": ["port"]}}},
    "net_info": {"fn": net_info, "schema": {"name": "net_info", "description": "Show network interfaces, IPs, and status.", "parameters": {"type": "object", "properties": {}, "required": []}}},
    "service_list": {"fn": service_list, "schema": {"name": "service_list", "description": "List system services.", "parameters": {"type": "object", "properties": {}, "required": []}}},
    "service_control": {"fn": service_control, "schema": {"name": "service_control", "description": "Start, stop, restart, or check a service.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "action": {"type": "string"}}, "required": ["name"]}}},
    "env_get": {"fn": env_get, "schema": {"name": "env_get", "description": "Read an environment variable or list all keys.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": []}}},
    "env_set": {"fn": env_set, "schema": {"name": "env_set", "description": "Set an environment variable for this process.", "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "string"}}, "required": ["name", "value"]}}},
    "startup_list": {"fn": startup_list, "schema": {"name": "startup_list", "description": "List programs that run at startup (Windows).", "parameters": {"type": "object", "properties": {}, "required": []}}},
    "disk_usage": {"fn": disk_usage, "schema": {"name": "disk_usage", "description": "Disk usage for a path.", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": []}}},
}