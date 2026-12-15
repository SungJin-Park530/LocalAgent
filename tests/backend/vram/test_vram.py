from types import SimpleNamespace

from backend import vram


def test_unload_comfy_models_sends_free_request(monkeypatch):
    calls = []

    class Response:
        def raise_for_status(self):
            calls.append("checked")

    monkeypatch.setattr(vram.httpx, "post", lambda *args, **kwargs: calls.append((args, kwargs)) or Response())
    assert vram.unload_comfy_models("http://comfy:8188") == {"success": True, "status": "unloaded"}
    assert calls[0] == (("http://comfy:8188/free",), {"json": {"unload_models": True, "free_memory": True}, "timeout": 1.5, "follow_redirects": False, "trust_env": False})


def test_unload_ollama_models_requests_zero_keep_alive(monkeypatch):
    calls = []

    class Client:
        def __init__(self, **kwargs):
            calls.append(("client", kwargs))

        def ps(self):
            return SimpleNamespace(models=[SimpleNamespace(name="vision:latest"), {"name": "text:latest"}])

        def generate(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(vram.ollama, "Client", Client)
    result = vram.unload_ollama_models()
    assert result == {"success": True, "status": "unloaded", "models": ["vision:latest", "text:latest"]}
    assert calls[1:] == [
        {"model": "vision:latest", "prompt": "", "keep_alive": 0},
        {"model": "text:latest", "prompt": "", "keep_alive": 0},
    ]


def test_unload_ollama_models_skips_when_already_empty(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            pass

        def ps(self):
            return {"models": []}

    monkeypatch.setattr(vram.ollama, "Client", Client)
    assert vram.unload_ollama_models() == {"success": True, "status": "already_empty", "models": []}


def test_unload_selected_model_only_when_loaded(monkeypatch):
    calls = []

    class Client:
        def __init__(self, **kwargs):
            pass

        def ps(self):
            return {"models": [{"name": "planner:latest"}, {"name": "coder:latest"}]}

        def generate(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(vram.ollama, "Client", Client)
    assert vram.unload_ollama_model("planner") is True
    assert vram.unload_ollama_model("missing") is False
    assert calls == [{"model": "planner:latest", "prompt": "", "keep_alive": 0}]