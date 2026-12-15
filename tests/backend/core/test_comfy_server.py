from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import comfy_server
from backend.main import app
from backend.routers import image
from backend.state_store import StateStore


@pytest.fixture(autouse=True)
def isolate_processes(monkeypatch):
    monkeypatch.setattr(comfy_server.local_process, "listening_pid", lambda port: None)
    monkeypatch.setattr(comfy_server.shutil, "which", lambda name: None)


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
    assert manager.start("http://localhost:8188", "")["status"] == "running"
    calls = []
    process = SimpleNamespace(pid=123, poll=lambda: None)
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: False)
    monkeypatch.setattr(comfy_server, "portable_command", lambda root: (["fake"], tmp_path))
    monkeypatch.setattr(comfy_server.subprocess, "Popen", lambda command, **kwargs: calls.append((command, kwargs)) or process)
    assert manager.start("http://localhost:8188", "root") == {"status": "starting", "port": 8188, "pid": 123}
    assert manager.start("http://localhost:8188", "root")["status"] == "starting"
    assert len(calls) == 1
    assert calls[0][1]["shell"] is False
    assert manager.status("http://localhost:8188")["status"] == "starting"
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: True)
    monkeypatch.setattr(comfy_server.local_process, "listening_pid", lambda port: 456)
    assert manager.status("http://localhost:8188") == {"status": "running", "port": 8188, "pid": 456}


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
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: True)
    monkeypatch.setattr(comfy_server.local_process, "listening_pid", lambda port: 123)
    monkeypatch.setattr(comfy_server, "unload_comfy_models", lambda url: calls.append("free") or {"success": True})
    monkeypatch.setattr(comfy_server.local_process, "terminate_tree", lambda pid: calls.append(pid))
    result = manager.stop(manager.url)
    assert result["status"] == "stopped"
    assert calls == ["free", 123]
    assert manager.process is None


def test_stop_external_server_by_port(monkeypatch):
    manager = comfy_server.ComfyServerManager()
    killed = []
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: True)
    monkeypatch.setattr(comfy_server.local_process, "listening_pid", lambda port: 456 if port == 8188 else None)
    monkeypatch.setattr(comfy_server.local_process, "terminate_tree", killed.append)
    monkeypatch.setattr(comfy_server, "unload_comfy_models", lambda url: {"success": True})
    assert manager.stop("http://localhost:8188")["pid"] == 456
    assert killed == [456]
    with pytest.raises(ValueError, match="로컬"):
        manager.stop("http://remote:8188")


def test_stop_aborts_when_listener_changes(monkeypatch):
    manager = comfy_server.ComfyServerManager()
    listeners = iter([123, 456])
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: True)
    monkeypatch.setattr(comfy_server.local_process, "listening_pid", lambda port: next(listeners))
    monkeypatch.setattr(comfy_server.local_process, "terminate_tree", lambda pid: pytest.fail("must not terminate"))
    monkeypatch.setattr(comfy_server, "unload_comfy_models", lambda url: {"success": True})
    with pytest.raises(ValueError, match="변경"):
        manager.stop("http://localhost:8188")


def test_stop_failure_keeps_process_handle(monkeypatch):
    manager = comfy_server.ComfyServerManager()
    process = SimpleNamespace(pid=123, poll=lambda: None)
    manager.process = process
    manager.url = "http://localhost:8188"
    monkeypatch.setattr(comfy_server.local_process, "listening_pid", lambda port: 123)
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: True)
    monkeypatch.setattr(comfy_server, "unload_comfy_models", lambda url: {"success": False})

    def fail(*args, **kwargs):
        raise OSError("termination failed")

    monkeypatch.setattr(comfy_server.local_process, "terminate_tree", fail)
    with pytest.raises(OSError):
        manager.stop(manager.url)
    assert manager.process is process


def test_terminal_tab_and_console_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(comfy_server, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(comfy_server, "is_connected", lambda url: False)
    monkeypatch.setattr(comfy_server, "portable_command", lambda root: (["python.exe", "main.py"], tmp_path))
    monkeypatch.setattr(comfy_server.shutil, "which", lambda name: "wt.exe")
    calls = []
    launcher = SimpleNamespace(pid=77, wait=lambda timeout: 0, poll=lambda: 0)
    monkeypatch.setattr(comfy_server.subprocess, "Popen", lambda command, **kwargs: calls.append((command, kwargs)) or launcher)
    manager = comfy_server.ComfyServerManager()
    assert manager.start("http://localhost:8188", "root")["pid"] is None
    assert calls[0][0] == ["wt.exe", "-w", "0", "new-tab", "--title", "ComfyUI", "--", "python.exe", "main.py"]
    assert manager.status("http://localhost:8188")["status"] == "starting"
    calls.clear()
    launcher.wait = lambda timeout: 1
    manager = comfy_server.ComfyServerManager()
    assert manager.start("http://localhost:8188", "root")["pid"] == 77
    assert calls[1][0] == ["python.exe", "main.py"]
    assert calls[1][1]["creationflags"] & comfy_server.subprocess.CREATE_NEW_CONSOLE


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