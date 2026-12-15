import os
import shutil
import subprocess
import time
from pathlib import Path
from threading import RLock
from urllib.parse import urlparse

import httpx
import ollama
from backend import local_process


_lock = RLock()
_started_at = None
_process = None
_tray_launch = False


def _host() -> str:
    value = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    return value if "://" in value else f"http://{value}"


def _port() -> int:
    return urlparse(_host()).port or 11434


def _listening_pid() -> int | None:
    try:
        return local_process.listening_pid(local_process.local_port(_host(), 11434))
    except (ValueError, OSError, subprocess.SubprocessError):
        return None


def _tray_executable() -> str | None:
    candidates = []
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Programs" / "Ollama" / "ollama app.exe")
    executable = shutil.which("ollama")
    if executable:
        candidates.append(Path(executable).parent / "ollama app.exe")
    return next((str(path) for path in candidates if path.is_file()), None)


def check_ollama_status() -> dict:
    global _started_at, _process, _tray_launch
    connected = False
    models = []
    try:
        response = ollama.Client(timeout=1.0).list()
        models = sorted({item.model for item in response.models if item.model})
        connected = True
        message = "Ollama is responding."
    except ollama.ResponseError as error:
        connected = True
        message = f"Ollama returned an error: {error}"
    except (ConnectionError, httpx.RequestError, OSError) as error:
        message = f"Ollama is not reachable: {error}"
    with _lock:
        starting = _started_at is not None and time.monotonic() - _started_at < 120 and (_tray_launch or (_process is not None and _process.poll() is None))
        if connected or not starting:
            _started_at = None
            _process = None
            _tray_launch = False
        pid = _listening_pid()
        if pid is None and starting and not _tray_launch and _process is not None:
            pid = _process.pid
        return {"status": "running" if connected else "starting" if starting else "stopped", "connected": connected, "message": message, "models": models, "port": _port(), "pid": pid}


def start_ollama_background() -> dict:
    global _started_at, _process, _tray_launch
    with _lock:
        status = check_ollama_status()
        if status["status"] in ("running", "starting"):
            return status
        try:
            local_process.local_port(_host(), 11434)
        except ValueError as error:
            return {"status": "error", "message": str(error), "models": []}
        options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True, "shell": False}
        tray = _tray_executable() if os.name == "nt" else None
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        else:
            options["start_new_session"] = True
        try:
            try:
                _process = subprocess.Popen([tray] if tray else ["ollama", "serve"], **options)
                _tray_launch = tray is not None
            except OSError:
                if not tray:
                    raise
                _process = subprocess.Popen(["ollama", "serve"], **options)
                _tray_launch = False
        except OSError as error:
            return {"status": "error", "message": f"Could not start Ollama: {error}", "models": []}
        _started_at = time.monotonic()
        return {"status": "starting", "connected": False, "message": "Ollama start requested.", "models": [], "port": _port(), "pid": None if _tray_launch else _process.pid}


def stop_ollama() -> dict:
    global _started_at, _process, _tray_launch
    with _lock:
        port = local_process.local_port(_host(), 11434)
        pid = local_process.listening_pid(port)
        status = check_ollama_status()
        if pid is None:
            if status["status"] != "stopped":
                raise ValueError("서버 포트의 로컬 프로세스를 찾을 수 없습니다.")
            return {"status": "stopped", "port": port, "pid": None}
        if local_process.listening_pid(port) != pid:
            raise ValueError("서버 포트의 프로세스가 변경되어 종료를 중단했습니다.")
        local_process.terminate_tree(pid)
        _started_at = None
        _process = None
        _tray_launch = False
        return {"status": "stopped", "port": port, "pid": pid}