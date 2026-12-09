import os
import signal
import subprocess
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse

import httpx

from backend.vram import unload_comfy_models


def is_connected(url: str) -> bool:
    try:
        return httpx.get(f"{url}/system_stats", timeout=1.0, follow_redirects=False, trust_env=False).is_success
    except httpx.HTTPError:
        return False


def portable_command(root_path: str) -> tuple[list[str], Path]:
    if not root_path.strip():
        raise ValueError("ComfyUI 설치 경로를 설정하세요.")
    root = Path(root_path).expanduser().resolve()
    for portable in (root, root.parent):
        executable = portable / "python_embeded" / "python.exe"
        main = portable / "ComfyUI" / "main.py"
        if executable.is_file() and main.is_file():
            return [str(executable), "-s", str(main), "--windows-standalone-build"], portable
        batch = portable / "run_nvidia_gpu.bat"
        if batch.is_file():
            return [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", str(batch)], portable
    raise ValueError("ComfyUI portable 실행 파일을 찾을 수 없습니다.")


class ComfyServerManager:
    def __init__(self):
        self.lock = Lock()
        self.process = None
        self.url = None

    def start(self, url: str, root_path: str) -> dict:
        with self.lock:
            if self.process is not None and self.process.poll() is None:
                if self.url != url:
                    raise ValueError("다른 URL에서 시작한 ComfyUI 프로세스가 이미 관리 중입니다.")
                return {"status": "already_running" if is_connected(url) else "starting", "pid": self.process.pid}
            self.process = None
            self.url = None
            if is_connected(url):
                return {"status": "already_running", "pid": None}
            command, cwd = portable_command(root_path)
            parsed = urlparse(url)
            if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "::1") or parsed.path not in ("", "/"):
                raise ValueError("로컬 ComfyUI를 시작하려면 로컬 HTTP URL을 설정하세요.")
            if parsed.port not in (None, 8188):
                if command[0].lower().endswith("cmd.exe"):
                    raise ValueError("배치 파일 실행은 기본 포트 8188만 지원합니다.")
                command.extend(["--port", str(parsed.port)])
            options = {"cwd": str(cwd), "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "shell": False}
            if os.name == "nt":
                options["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            else:
                options["start_new_session"] = True
            self.process = subprocess.Popen(command, **options)
            self.url = url
            return {"status": "starting", "pid": self.process.pid}

    def stop(self, url: str) -> dict:
        with self.lock:
            process = self.process
            if process is None or process.poll() is not None:
                self.process = None
                self.url = None
                if is_connected(url):
                    raise ValueError("이 앱이 시작하지 않은 ComfyUI 서버는 종료할 수 없습니다.")
                return {"status": "already_stopped", "pid": None}
            if self.url != url:
                raise ValueError("설정된 URL이 관리 중인 ComfyUI 서버와 다릅니다.")
            free_result = unload_comfy_models(url)
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], check=True, capture_output=True, timeout=10)
            else:
                os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=10)
            self.process = None
            self.url = None
            return {"status": "stopped", "pid": process.pid, "vram": free_result}


manager = ComfyServerManager()