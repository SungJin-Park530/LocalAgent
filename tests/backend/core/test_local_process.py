from types import SimpleNamespace

import pytest

from backend import local_process


def test_listening_pid_filters_ports_and_addresses(monkeypatch):
    output = """
    TCP    127.0.0.1:8188    0.0.0.0:0    LISTENING    42
    TCP    [::]:8188         [::]:0       LISTENING    42
    TCP    10.0.0.4:8188     0.0.0.0:0    LISTENING    99
    TCP    127.0.0.1:9999    0.0.0.0:0    LISTENING    88
    TCP    127.0.0.1:8188    127.0.0.1:1 ESTABLISHED  77
    """
    monkeypatch.setattr(local_process, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(local_process.subprocess, "CREATE_NO_WINDOW", 0x08000000, raising=False)
    monkeypatch.setattr(local_process.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=output))
    assert local_process.listening_pid(8188) == 42
    assert local_process.listening_pid(1234) is None


def test_ambiguous_listener_is_not_terminated(monkeypatch):
    output = "TCP 127.0.0.1:8188 0.0.0.0:0 LISTENING 42\nTCP [::1]:8188 [::]:0 LISTENING 43"
    monkeypatch.setattr(local_process, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(local_process.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(local_process.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=output))
    with pytest.raises(OSError):
        local_process.listening_pid(8188)


def test_windows_termination_tries_graceful_before_force(monkeypatch):
    calls = []
    monkeypatch.setattr(local_process, "os", SimpleNamespace(name="nt", getpid=lambda: 1))
    monkeypatch.setattr(local_process.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(local_process.subprocess, "run", lambda command, **kwargs: calls.append(command) or SimpleNamespace(returncode=1))
    local_process.terminate_tree(42)
    assert calls == [["taskkill", "/PID", "42", "/T"], ["taskkill", "/PID", "42", "/T", "/F"]]
    with pytest.raises(ValueError):
        local_process.terminate_tree(1)