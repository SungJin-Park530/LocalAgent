from fastapi.testclient import TestClient

import backend.vram
from backend.main import app
from backend.routers import image
from backend.state_store import StateStore


def test_vram_unload_calls_comfy_free(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "app_state.db")
    monkeypatch.setattr(image, "get_store", lambda: store)
    calls = []
    monkeypatch.setattr(backend.vram, "unload_comfy_models", lambda url: calls.append(url) or {"success": True, "status": "unloaded"})
    with TestClient(app) as client:
        assert client.post("/api/image/vram/unload").json() == {"success": True, "status": "unloaded"}
    assert calls == ["http://127.0.0.1:8188"]