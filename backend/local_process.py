import ipaddress
import os
import signal
import subprocess
from urllib.parse import urlparse


def local_port(url: str, default: int) -> int:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in ("localhost", "127.0.0.1", "::1") or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise ValueError("로컬 서버 URL이 필요합니다.")
    return parsed.port or default


def listening_pid(port: int) -> int | None:
    if os.name != "nt":
        return None
    result = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True, text=True, timeout=5, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    found = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) != 5 or parts[0].upper() != "TCP" or parts[3].upper() != "LISTENING":
            continue
        host, separator, number = parts[1].rpartition(":")
        if not separator or number != str(port) or not parts[4].isdigit():
            continue
        try:
            address = ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            continue
        if address.is_loopback or address.is_unspecified:
            found.add(int(parts[4]))
    if len(found) > 1:
        raise OSError("여러 프로세스가 포트를 사용 중이므로 종료할 수 없습니다.")
    return next(iter(found), None)


def terminate_tree(pid: int) -> None:
    if pid <= 0 or pid == os.getpid():
        raise ValueError("서버 프로세스 PID가 올바르지 않습니다.")
    if os.name == "nt":
        result = subprocess.run(["taskkill", "/PID", str(pid), "/T"], capture_output=True, timeout=10, check=False, creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        os.kill(pid, signal.SIGTERM)