from datetime import datetime, timezone
from types import SimpleNamespace

import httpx

from backend.routers import system


def test_ai_runtime_combines_models_and_comfy_stats(client, monkeypatch):
    expiry = datetime(2026, 12, 15, tzinfo=timezone.utc)
    monkeypatch.setattr(system, "check_ollama_status", lambda: {"connected": True, "status": "running", "port": 11434, "pid": 11, "models": ["coder", "vision"]})
    monkeypatch.setattr(system.ollama, "Client", lambda **kwargs: SimpleNamespace(ps=lambda: SimpleNamespace(models=[SimpleNamespace(name="coder", size_vram=2 * 1024 ** 3, expires_at=expiry)])))
    monkeypatch.setattr(system.image, "_settings", lambda store: {"comfyui_url": "http://localhost:8188"})
    monkeypatch.setattr(system.comfy_server.manager, "status", lambda url: {"status": "running", "port": 8188, "pid": 22})
    response = httpx.Response(200, json={"system": {"os": "nt"}, "devices": [{"vram_total": 100}]}, request=httpx.Request("GET", "http://localhost:8188/system_stats"))
    monkeypatch.setattr(system.httpx, "get", lambda *args, **kwargs: response)
    result = client.get("/api/system/ai-runtime")
    assert result.status_code == 200
    payload = result.json()
    assert datetime.fromisoformat(payload["ollama"]["loaded_models"][0]["expires_at"]) == expiry
    payload["ollama"]["loaded_models"][0]["expires_at"] = None
    assert payload == {
        "ollama": {"status": "running", "port": 11434, "pid": 11, "available_models": ["coder", "vision"],
                   "loaded_models": [{"name": "coder", "size_vram_gb": 2, "expires_at": None}]},
        "comfyui": {"status": "running", "port": 8188, "pid": 22, "system_stats": {"system": {"os": "nt"}, "devices": [{"vram_total": 100}]}},
    }


def test_ai_runtime_handles_unavailable_servers(client, monkeypatch):
    monkeypatch.setattr(system, "check_ollama_status", lambda: {"connected": False, "status": "starting", "port": 11434, "pid": 1})
    monkeypatch.setattr(system.image, "_settings", lambda store: {"comfyui_url": "http://localhost:8188"})
    monkeypatch.setattr(system.comfy_server.manager, "status", lambda url: {"status": "stopped", "port": 8188, "pid": None})
    result = client.get("/api/system/ai-runtime").json()
    assert result["ollama"]["loaded_models"] is None
    assert result["ollama"]["available_models"] is None
    assert result["comfyui"]["system_stats"] is None


def test_ai_runtime_handles_partial_outage(client, monkeypatch):
    monkeypatch.setattr(system, "check_ollama_status", lambda: {"connected": True, "status": "running", "port": 11434, "pid": 1, "models": ["coder"]})
    def fail():
        raise httpx.ConnectError("offline")
    monkeypatch.setattr(system.ollama, "Client", lambda **kwargs: SimpleNamespace(ps=fail))
    monkeypatch.setattr(system.image, "_settings", lambda store: {"comfyui_url": "http://localhost:8188"})
    monkeypatch.setattr(system.comfy_server.manager, "status", lambda url: {"status": "running", "port": 8188, "pid": 2})
    monkeypatch.setattr(system.httpx, "get", lambda *args, **kwargs: fail())
    result = client.get("/api/system/ai-runtime").json()
    assert result["ollama"]["available_models"] == ["coder"]
    assert result["ollama"]["loaded_models"] is None
    assert result["comfyui"]["system_stats"] is None


def test_model_load_and_unload(client, monkeypatch):
    calls = []
    monkeypatch.setattr(system.ollama, "Client", lambda **kwargs: SimpleNamespace(generate=lambda **data: calls.append(data)))
    assert client.post("/api/system/ollama/models/load", json={"model": " coder "}).json()["status"] == "loaded"
    assert client.post("/api/system/ollama/models/unload", json={"model": "coder"}).json()["status"] == "unloaded"
    assert calls == [{"model": "coder", "prompt": "", "keep_alive": "-1"}, {"model": "coder", "prompt": "", "keep_alive": 0}]
    assert client.post("/api/system/ollama/models/load", json={"model": "  "}).status_code == 422


def test_model_and_comfy_failures_return_errors(client, monkeypatch):
    def fail(**kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(system.ollama, "Client", lambda **kwargs: SimpleNamespace(generate=fail))
    assert client.post("/api/system/ollama/models/load", json={"model": "coder"}).status_code == 502
    monkeypatch.setattr(system.image, "_settings", lambda store: {"comfyui_url": "http://localhost:8188"})
    calls = []
    monkeypatch.setattr(system.vram, "unload_comfy_models", lambda url: calls.append(url) or {"success": True, "status": "unloaded"})
    assert client.post("/api/system/comfyui/vram/unload").json()["status"] == "unloaded"
    assert calls == ["http://localhost:8188"]
    monkeypatch.setattr(system.vram, "unload_comfy_models", lambda url: {"success": False, "detail": "offline"})
    assert client.post("/api/system/comfyui/vram/unload").status_code == 502