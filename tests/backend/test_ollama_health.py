from types import SimpleNamespace
from unittest.mock import Mock

import ollama

from utils import ollama_health


def test_start_ollama_uses_hidden_windows_process(monkeypatch):
    startupinfo = SimpleNamespace(dwFlags=0, wShowWindow=None)
    popen = Mock()
    monkeypatch.setattr(ollama_health, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(ollama_health, "check_ollama_status", lambda: {"connected": False})
    monkeypatch.setattr(ollama_health.subprocess, "STARTUPINFO", lambda: startupinfo, raising=False)
    monkeypatch.setattr(ollama_health.subprocess, "STARTF_USESHOWWINDOW", 1, raising=False)
    monkeypatch.setattr(ollama_health.subprocess, "SW_HIDE", 0, raising=False)
    monkeypatch.setattr(ollama_health.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(ollama_health.subprocess, "Popen", popen)

    result = ollama_health.start_ollama_background()

    assert result["status"] == "starting"
    popen.assert_called_once()
    args, kwargs = popen.call_args
    assert args == (["ollama", "serve"],)
    assert kwargs["shell"] is False
    assert kwargs["stdin"] is ollama_health.subprocess.DEVNULL
    assert kwargs["stdout"] is ollama_health.subprocess.DEVNULL
    assert kwargs["stderr"] is ollama_health.subprocess.DEVNULL
    assert kwargs["close_fds"] is True
    assert kwargs["creationflags"] == 0x08000000
    assert kwargs["startupinfo"] is startupinfo
    assert startupinfo.dwFlags & 1
    assert startupinfo.wShowWindow == 0