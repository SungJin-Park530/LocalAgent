from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import comfy_server
from backend.main import app
from backend.routers import image
from backend.state_store import StateStore


def test_portable_paths_and_missing_root(tmp_path):
    portable = tmp_path / "portable"
    executable = portable / "python_embeded" / "python.exe"
    main = portable / "ComfyUI" / "main.py"
    executable.parent.mkdir(parents=True)
    main.parent.mkdir(parents=True)
    executable.touch()
    main.touch()
    for root in (portable, main.parent):
        command, cwd = comfy_server.portable_command(str(root))
        assert command == [str(executable), "-s", str(main), "--windows-standalone-build"]
        assert cwd == portable
    with pytest.raises(ValueError):
        comfy_server.portable_command("")


def test_portable_batch_fallback(tmp_path):
    batch = tmp_path / "run_nvidia_gpu.bat"
    batch.touch()
    command, cwd = comfy_server.portable_command(str(tmp_path))
    assert command[1:] == ["/d", "/c", str(batch)]
    assert cwd == tmp_path


def test_start_avoids_existing_and_duplicate_process(monkeypatch, tmp_path):
    manager = comfy_server.ComfyServerManager()
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: True)
    assert manager.start("http://localhost:8188", "")["status"] == "already_running"
    calls = []
    process = SimpleNamespace(pid=123, poll=lambda: None)
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: False)
    monkeypatch.setattr(comfy_server, "portable_command", lambda root: (["fake"], tmp_path))
    monkeypatch.setattr(comfy_server.subprocess, "Popen", lambda command, **kwargs: calls.append((command, kwargs)) or process)
    assert manager.start("http://localhost:8188", "root") == {"status": "starting", "pid": 123}
    assert manager.start("http://localhost:8188", "root")["status"] == "starting"
    assert len(calls) == 1
    assert calls[0][1]["shell"] is False


def test_start_rejects_remote_and_uses_configured_port(monkeypatch, tmp_path):
    manager = comfy_server.ComfyServerManager()
    calls = []
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: False)
    monkeypatch.setattr(comfy_server, "portable_command", lambda root: (["python.exe", "main.py"], tmp_path))
    monkeypatch.setattr(comfy_server.subprocess, "Popen", lambda command, **kwargs: calls.append(command) or SimpleNamespace(pid=9, poll=lambda: None))
    with pytest.raises(ValueError, match="로컬"):
        manager.start("http://remote:8188", "root")
    manager.start("http://localhost:9000", "root")
    assert calls == [["python.exe", "main.py", "--port", "9000"]]


def test_stop_unloads_before_stopping_owned_process(monkeypatch):
    manager = comfy_server.ComfyServerManager()
    calls = []
    manager.process = SimpleNamespace(pid=123, poll=lambda: None, wait=lambda timeout: calls.append("wait"))
    manager.url = "http://localhost:8188"
    monkeypatch.setattr(comfy_server, "unload_comfy_models", lambda url: calls.append("free") or {"success": True})
    if comfy_server.os.name == "nt":
        monkeypatch.setattr(comfy_server.subprocess, "run", lambda command, **kwargs: calls.append(command))
    else:
        monkeypatch.setattr(comfy_server.os, "killpg", lambda pid, sig: calls.append((pid, sig)))
    result = manager.stop(manager.url)
    assert result["status"] == "stopped"
    assert calls[0] == "free" and calls[-1] == "wait"
    assert manager.process is None


def test_stop_does_not_kill_external_server(monkeypatch):
    manager = comfy_server.ComfyServerManager()
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: True)
    with pytest.raises(ValueError, match="시작하지 않은"):
        manager.stop("http://localhost:8188")


def test_stop_failure_keeps_process_handle(monkeypatch):
    manager = comfy_server.ComfyServerManager()
    process = SimpleNamespace(pid=123, poll=lambda: None)
    manager.process = process
    manager.url = "http://localhost:8188"
    monkeypatch.setattr(comfy_server, "unload_comfy_models", lambda url: {"success": False})

    def fail(*args, **kwargs):
        raise OSError("termination failed")

    if comfy_server.os.name == "nt":
        monkeypatch.setattr(comfy_server.subprocess, "run", fail)
    else:
        monkeypatch.setattr(comfy_server.os, "killpg", fail)
    with pytest.raises(OSError):
        manager.stop(manager.url)
    assert manager.process is process


def test_server_routes_use_settings_and_report_conflict(monkeypatch, tmp_path):
    store = StateStore(tmp_path / "state.db")
    monkeypatch.setattr(image, "get_store", lambda: store)
    calls = []
    monkeypatch.setattr(comfy_server.manager, "start", lambda url, root: calls.append((url, root)) or {"status": "starting", "pid": 42})
    monkeypatch.setattr(comfy_server.manager, "stop", lambda url: (_ for _ in ()).throw(ValueError("external")))
    with TestClient(app) as client:
        assert client.post("/api/image/server/start").json() == {"status": "starting", "pid": 42}
        assert client.post("/api/image/server/stop").status_code == 409
        monkeypatch.setattr(comfy_server.manager, "stop", lambda url: {"status": "stopped", "pid": 42, "vram": {"success": True}})
        assert client.post("/api/image/server/stop").json()["status"] == "stopped"
    assert calls == [("http://127.0.0.1:8188", "")]