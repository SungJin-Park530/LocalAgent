from types import SimpleNamespace
import ollama
import pytest

from utils import ollama_health


@pytest.fixture(autouse=True)
def isolate_lifecycle(monkeypatch):
    monkeypatch.setattr(ollama_health, "_started_at", None)
    monkeypatch.setattr(ollama_health, "_process", None)
    monkeypatch.setattr(ollama_health, "_tray_launch", False)
    monkeypatch.setattr(ollama_health.local_process, "listening_pid", lambda port: None)
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:11434")


def test_tray_start_and_running_transition(monkeypatch):
    calls = []
    connected = [False]
    monkeypatch.setattr(ollama_health, "_tray_executable", lambda: "ollama app.exe")
    monkeypatch.setattr(ollama_health.subprocess, "Popen", lambda command, **options: calls.append((command, options)) or SimpleNamespace(pid=123, poll=lambda: 0))

    class Client:
        def list(self):
            if not connected[0]:
                raise ConnectionError("offline")
            return SimpleNamespace(models=[SimpleNamespace(model="test")])

    monkeypatch.setattr(ollama_health.ollama, "Client", lambda **kwargs: Client())
    assert ollama_health.start_ollama_background()["status"] == "starting"
    assert calls[0][0] == ["ollama app.exe"]
    assert ollama_health.check_ollama_status()["status"] == "starting"
    assert ollama_health.start_ollama_background()["status"] == "starting"
    assert len(calls) == 1
    connected[0] = True
    monkeypatch.setattr(ollama_health.local_process, "listening_pid", lambda port: 456)
    status = ollama_health.check_ollama_status()
    assert (status["status"], status["port"], status["pid"], status["models"]) == ("running", 11434, 456, ["test"])


def test_tray_failure_falls_back_to_serve(monkeypatch):
    monkeypatch.setattr(ollama_health, "_tray_executable", lambda: "ollama app.exe")
    monkeypatch.setattr(ollama_health, "check_ollama_status", lambda: {"status": "stopped"})
    calls = []
    def popen(command, **options):
        calls.append(command)
        if len(calls) == 1:
            raise OSError("missing")
        return SimpleNamespace(pid=123, poll=lambda: None)
    monkeypatch.setattr(ollama_health.subprocess, "Popen", popen)
    assert ollama_health.start_ollama_background()["pid"] == 123
    assert calls == [["ollama app.exe"], ["ollama", "serve"]]


def test_stop_external_ollama_and_block_remote(monkeypatch):
    killed = []
    monkeypatch.setattr(ollama_health, "check_ollama_status", lambda: {"status": "running"})
    monkeypatch.setattr(ollama_health.local_process, "listening_pid", lambda port: 234 if port == 11434 else None)
    monkeypatch.setattr(ollama_health.local_process, "terminate_tree", killed.append)
    assert ollama_health.stop_ollama() == {"status": "stopped", "port": 11434, "pid": 234}
    assert killed == [234]
    monkeypatch.setenv("OLLAMA_HOST", "http://remote:11434")
    with pytest.raises(ValueError, match="로컬"):
        ollama_health.stop_ollama()