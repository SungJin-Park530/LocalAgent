import json

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import image
from backend.state_store import StateStore


@pytest.fixture
def image_client(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "app_state.db")
    monkeypatch.setattr(image, "get_store", lambda: store)
    with TestClient(app) as client:
        yield client, store


def test_settings_defaults_and_roundtrip(image_client):
    client, _ = image_client
    settings = client.get("/api/image/settings").json()
    assert settings["comfyui_url"] == "http://127.0.0.1:8188"
    assert settings["ui_mode"] == "easy"
    settings.update(prompt_llm_model="local-model", ui_mode="advanced")
    assert client.put("/api/image/settings", json=settings).json()["prompt_llm_model"] == "local-model"
    assert client.get("/api/image/settings").json()["ui_mode"] == "advanced"
    settings["ui_mode"] = "invalid"
    assert client.put("/api/image/settings", json=settings).status_code == 422


def test_history_delete_preserves_file(image_client, tmp_path):
    client, store = image_client
    path = tmp_path / "image.png"
    path.write_bytes(b"image")
    with store._connect() as connection, connection:
        connection.execute("INSERT INTO image_generations (mode, prompt, width, height, steps, cfg, seed, image_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ("txt2img", "test", 1024, 1024, 20, 7, 42, str(path)))
    entry = client.get("/api/image/history").json()[0]
    assert client.get(f"/api/image/history/{entry['id']}/image").content == b"image"
    assert client.delete(f"/api/image/history/{entry['id']}").status_code == 200
    assert path.exists()
    assert client.get("/api/image/history").json() == []
    assert client.delete(f"/api/image/history/{entry['id']}").status_code == 404


def test_models_merge_scan_and_trained_metadata(image_client, tmp_path):
    client, store = image_client
    root = tmp_path / "comfy"
    checkpoints = root / "models" / "checkpoints"
    loras = root / "models" / "loras"
    checkpoints.mkdir(parents=True)
    loras.mkdir(parents=True)
    (checkpoints / "base.safetensors").touch()
    path = loras / "custom.safetensors"
    path.touch()
    settings = client.get("/api/image/settings").json()
    settings["comfyui_root_path"] = str(root)
    client.put("/api/image/settings", json=settings)
    with store._connect() as connection, connection:
        connection.execute("INSERT INTO trained_loras (name, file_path, trigger_word) VALUES (?, ?, ?)", ("custom", str(path), "trigger"))
    models = client.get("/api/image/models").json()
    assert models["checkpoints"][0]["name"] == "base.safetensors"
    assert len(models["loras"]) == 1
    assert models["loras"][0]["trigger_word"] == "trigger"


def test_prompt_assist_and_invalid_response(image_client, monkeypatch, tmp_path):
    client, _ = image_client
    (tmp_path / "image_prompt_assist.md.example").write_text("Example prompt", encoding="utf-8")
    monkeypatch.setattr(image, "PROMPTS_DIR", str(tmp_path))
    request = {"text": "붉은 갑옷", "model_family": "sdxl", "trigger_words": ["arcarmor"]}
    assert client.post("/api/image/prompt-assist", json=request).status_code == 400
    settings = client.get("/api/image/settings").json()
    settings["prompt_llm_model"] = "local-model"
    client.put("/api/image/settings", json=settings)
    calls = []

    class FakeOllama:
        def generate(self, **kwargs):
            calls.append(kwargs)
            return {"response": json.dumps({"positive_prompt": "arcarmor, red armor", "negative_prompt": "blurry"})}

    monkeypatch.setattr(image.ollama, "Client", lambda **kwargs: FakeOllama())
    response = client.post("/api/image/prompt-assist", json=request)
    assert response.json()["positive_prompt"] == "arcarmor, red armor"
    assert calls[0]["system"] == "Example prompt"
    assert json.loads(calls[0]["prompt"])["trigger_words"] == ["arcarmor"]
    monkeypatch.setattr(FakeOllama, "generate", lambda self, **kwargs: {"response": "not json"})
    assert client.post("/api/image/prompt-assist", json=request).status_code == 502
    def unavailable(self, **kwargs):
        raise ConnectionError("offline")
    monkeypatch.setattr(FakeOllama, "generate", unavailable)
    assert client.post("/api/image/prompt-assist", json=request).status_code == 502


def test_status_isolated_from_service(image_client, monkeypatch):
    client, _ = image_client
    monkeypatch.setattr(image.httpx, "get", lambda *args, **kwargs: type("Response", (), {"is_success": True})())
    assert client.get("/api/image/status").json() == {"connected": True, "url": "http://127.0.0.1:8188"}