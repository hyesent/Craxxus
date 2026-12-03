"""PyWebView launcher: starts FastAPI server, opens a native window."""

import socket
import threading
import time

import uvicorn
import webview

from config import UI_HOST, UI_PORT, UI_TITLE


def _wait_port(host: str, port: int, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def _run_server():
    uvicorn.run("ui_server:app", host=UI_HOST, port=UI_PORT,
                log_level="warning", access_log=False)


def _warm_up_model():
    """Send a tiny prompt so Ollama loads the model into RAM."""
    try:
        import httpx
        from config import MODEL, OLLAMA_HOST
        payload = {
            "model": MODEL,
            "messages": [{"role": "user", "content": "hi"}],
            "stream": False,
            "options": {"num_predict": 1},
        }
        with httpx.Client(timeout=90) as c:
            c.post(f"{OLLAMA_HOST}/api/chat", json=payload)
    except Exception:
        pass


def _run_maintenance():
    """Run lightweight background maintenance and scheduled actions."""
    from config import RUN_RETENTION_DAYS
    last_purge = 0.0
    last_run_cleanup = 0.0

    while True:
        now = time.time()
        try:
            # Timers and watches need frequent polling so they are actually live.
            from tools.timer import due_timers
            from tools.watch import check_watches
            from agent import run_turn

            for item in due_timers():
                message = item.get("message", "").strip()
                if message:
                    run_turn(message, chat_id=item.get("chat_id") or None,
                             on_event=lambda _event: None)

            for item in check_watches():
                action = item.get("action", "").strip()
                files = item.get("files", [])
                if action:
                    suffix = "\nNew files detected:\n" + "\n".join(f"- {f}" for f in files) if files else ""
                    run_turn(action + suffix, chat_id=item.get("chat_id") or None,
                             on_event=lambda _event: None)

            # Data Generation jobs are persistent queues. One maintenance tick
            # advances at most one item, so a bulk job never floods the 1.5B
            # model with the whole dataset at once.
            from data_generation import run_next
            run_next()
        except Exception as e:
            print(f"[maintenance] scheduled work failed: {type(e).__name__}: {e}")

        # Trash cleanup and run retention are intentionally less frequent.
        if now - last_purge >= 3600:
            try:
                from tools.trash import purge_old
                purge_old()
            except Exception as e:
                print(f"[maintenance] trash purge failed: {type(e).__name__}: {e}")
            last_purge = now

            if RUN_RETENTION_DAYS > 0 and now - last_run_cleanup >= 3600:
                try:
                    import runstore
                    runstore.clear_runs(older_than_days=RUN_RETENTION_DAYS, rebuild_activity=True)
                except Exception as e:
                    print(f"[maintenance] run cleanup failed: {type(e).__name__}: {e}")
                last_run_cleanup = now

        time.sleep(2)


def main():
    t_server = threading.Thread(target=_run_server, daemon=True)
    t_server.start()

    if not _wait_port(UI_HOST, UI_PORT, timeout=8.0):
        print("server did not start")
        return

    # warm up in the background — don't block the window
    threading.Thread(target=_warm_up_model, daemon=True).start()
    threading.Thread(target=_run_maintenance, daemon=True).start()

    webview.create_window(
        UI_TITLE,
        f"http://{UI_HOST}:{UI_PORT}",
        width=1100, height=780, min_size=(700, 500),
    )
    webview.start()


if __name__ == "__main__":
    main()