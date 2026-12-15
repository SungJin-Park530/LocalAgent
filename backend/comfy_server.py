import os
import shutil
import subprocess
import time
from pathlib import Path
from threading import Lock
from urllib.parse import urlparse

import httpx

from backend.vram import unload_comfy_models
from backend import local_process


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
        self.started_at = None
        self.terminal_launch = False

    def status(self, url: str) -> dict:
        with self.lock:
            return self._status(url)

    def _status(self, url: str) -> dict:
        parsed = urlparse(url)
        port = parsed.port or 8188
        connected = is_connected(url)
        process = self.process if self.url == url else None
        starting = self.url == url and self.started_at is not None and time.monotonic() - self.started_at < 120 and (self.terminal_launch or (process is not None and process.poll() is None))
        if connected:
            self.started_at = None
        try:
            local_process.local_port(url, 8188)
            pid = local_process.listening_pid(port)
        except ValueError:
            pid = None
        except (OSError, subprocess.SubprocessError):
            pid = None
        if pid is None and starting and not self.terminal_launch:
            pid = process.pid
        return {"status": "running" if connected else "starting" if starting else "stopped", "port": port, "pid": pid}

    def start(self, url: str, root_path: str) -> dict:
        with self.lock:
            if self.url and self.url != url and self._status(self.url)["status"] in ("starting", "running"):
                raise ValueError("다른 URL에서 시작한 ComfyUI 프로세스가 이미 관리 중입니다.")
            local_process.local_port(url, 8188)
            current = self._status(url)
            if current["status"] != "stopped":
                return current
            self.process = None
            self.url = None
            command, cwd = portable_command(root_path)
            parsed = urlparse(url)
            if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "::1") or parsed.path not in ("", "/"):
                raise ValueError("로컬 ComfyUI를 시작하려면 로컬 HTTP URL을 설정하세요.")
            if parsed.port not in (None, 8188):
                if command[0].lower().endswith("cmd.exe"):
                    raise ValueError("배치 파일 실행은 기본 포트 8188만 지원합니다.")
                command.extend(["--port", str(parsed.port)])
            options = {"cwd": str(cwd), "stdin": subprocess.DEVNULL, "shell": False}
            if os.name == "nt":
                terminal = shutil.which("wt.exe")
                self.terminal_launch = False
                if terminal:
                    try:
                        launcher = subprocess.Popen([terminal, "-w", "0", "new-tab", "--title", "ComfyUI", "--", *command], **options)
                        try:
                            code = launcher.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            code = None
                        if code not in (None, 0):
                            raise OSError("Windows Terminal 실행 실패")
                        self.process = launcher
                        self.terminal_launch = True
                    except OSError:
                        self.process = None
                if not self.terminal_launch:
                    self.process = subprocess.Popen(command, creationflags=subprocess.CREATE_NEW_CONSOLE | subprocess.CREATE_NEW_PROCESS_GROUP, **options)
            else:
                options["start_new_session"] = True
                self.process = subprocess.Popen(command, **options)
                self.terminal_launch = False
            self.url = url
            self.started_at = time.monotonic()
            return {"status": "starting", "port": parsed.port or 8188, "pid": None if self.terminal_launch else self.process.pid}

    def stop(self, url: str) -> dict:
        with self.lock:
            port = local_process.local_port(url, 8188)
            if self.url and self.url != url:
                raise ValueError("설정된 URL이 관리 중인 ComfyUI 서버와 다릅니다.")
            pid = local_process.listening_pid(port)
            connected = is_connected(url)
            if pid is None:
                if connected or self._status(url)["status"] == "starting":
                    raise ValueError("서버 포트의 로컬 프로세스를 찾을 수 없습니다.")
                return {"status": "stopped", "port": port, "pid": None}
            free_result = unload_comfy_models(url) if connected else {"success": False, "status": "not_connected"}
            if local_process.listening_pid(port) != pid:
                raise ValueError("서버 포트의 프로세스가 변경되어 종료를 중단했습니다.")
            local_process.terminate_tree(pid)
            self.process = None
            self.url = None
            self.started_at = None
            self.terminal_launch = False
            return {"status": "stopped", "port": port, "pid": pid, "vram": free_result}


manager = ComfyServerManager()