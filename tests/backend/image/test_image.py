import json

import httpx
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
    settings.update(prompt_llm_model="local-model", tagger_model="vision-model", ui_mode="advanced")
    assert client.put("/api/image/settings", json=settings).json()["prompt_llm_model"] == "local-model"
    assert client.get("/api/image/settings").json()["tagger_model"] == "vision-model"
    assert client.get("/api/image/settings").json()["ui_mode"] == "advanced"
    settings["ui_mode"] = "invalid"
    assert client.put("/api/image/settings", json=settings).status_code == 422


def test_prompt_preset_crud_and_one_time_seed(image_client):
    client, store = image_client
    presets = client.get("/api/image/presets").json()
    assert len(presets) == 1
    default = presets[0]
    assert (default["name"], default["base_prompt"], default["base_negative_prompt"]) == ("기본 (Default)", image.DEFAULT_POSITIVE_PREFIX, image.DEFAULT_NEGATIVE_PROMPT)
    response = client.post("/api/image/presets", json={"name": " Custom ", "base_prompt": "positive", "base_negative_prompt": "negative"})
    assert response.status_code == 201
    created = response.json()
    assert (created["name"], created["base_prompt"], created["base_negative_prompt"]) == ("Custom", "positive", "negative")
    assert client.post("/api/image/presets", json={"name": "   "}).status_code == 422
    assert len(client.get("/api/image/presets").json()) == 2
    assert client.delete(f"/api/image/presets/{created['id']}").json() == {"deleted": created["id"]}
    assert client.delete(f"/api/image/presets/{created['id']}").status_code == 404
    assert client.delete(f"/api/image/presets/{default['id']}").status_code == 200
    assert StateStore(store.db_path)
    assert client.get("/api/image/presets").json() == []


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
            return {"response": json.dumps({"positive_prompt": "arcarmor, red armor", "negative_prompt": "people, landscape"})}

    client_options = []
    monkeypatch.setattr(image.ollama, "Client", lambda **kwargs: client_options.append(kwargs) or FakeOllama())
    monkeypatch.setattr(image.settings, "IMAGE_PROMPT_ASSIST_TIMEOUT", 9.0)
    monkeypatch.setattr(image.settings, "IMAGE_PROMPT_ASSIST_TEMPERATURE", 0.3)
    monkeypatch.setattr(image.settings, "IMAGE_PROMPT_ASSIST_TOP_P", 0.8)
    monkeypatch.setattr(image.settings, "IMAGE_PROMPT_ASSIST_NUM_CTX", 1024)
    monkeypatch.setattr(image.settings, "IMAGE_PROMPT_ASSIST_NUM_PREDICT", 80)
    monkeypatch.setattr(image.settings, "IMAGE_PROMPT_ASSIST_KEEP_ALIVE", "5m")
    response = client.post("/api/image/prompt-assist", json=request)
    assert response.json() == {"positive_prompt": image.DEFAULT_POSITIVE_PREFIX + ", arcarmor, red armor", "negative_prompt": image.DEFAULT_NEGATIVE_PROMPT}
    assert calls[0]["system"] == "Example prompt"
    assert client_options[0]["timeout"] == 9.0
    assert calls[0]["options"] == {"temperature": 0.3, "top_p": 0.8, "num_ctx": 1024, "num_predict": 80}
    assert calls[0]["keep_alive"] == "5m"
    assert json.loads(calls[0]["prompt"])["trigger_words"] == ["arcarmor"]
    monkeypatch.setattr(FakeOllama, "generate", lambda self, **kwargs: {"response": json.dumps({"positive_prompt": "red armor", "negative_prompt": "people, blurry", "negative_evidence": "사람 없이"})})
    excluded = client.post("/api/image/prompt-assist", json={**request, "text": "붉은 갑옷, 사람 없이", "model_family": "illustrious"})
    assert excluded.json()["negative_prompt"] == image.DEFAULT_NEGATIVE_PROMPT + ", people, blurry"
    ungrounded = client.post("/api/image/prompt-assist", json={**request, "text": "붉은 갑옷"})
    assert ungrounded.json()["negative_prompt"] == image.DEFAULT_NEGATIVE_PROMPT
    flux = client.post("/api/image/prompt-assist", json={**request, "model_family": "flux"})
    assert flux.json() == {"positive_prompt": image.DEFAULT_POSITIVE_PREFIX + ", arcarmor, red armor", "negative_prompt": image.DEFAULT_NEGATIVE_PROMPT}
    def timeout(self, **kwargs):
        raise httpx.ReadTimeout("timed out")
    monkeypatch.setattr(FakeOllama, "generate", timeout)
    fallback = client.post("/api/image/prompt-assist", json=request)
    assert fallback.status_code == 200
    assert fallback.json()["positive_prompt"] == image.DEFAULT_POSITIVE_PREFIX + ", arcarmor"
    assert fallback.json()["negative_prompt"] == image.DEFAULT_NEGATIVE_PROMPT
    assert "변환되지 않았습니다" in fallback.json()["warning"]
    monkeypatch.setattr(FakeOllama, "generate", lambda self, **kwargs: {"response": "not json"})
    assert client.post("/api/image/prompt-assist", json=request).status_code == 502
    def unavailable(self, **kwargs):
        raise ConnectionError("offline")
    monkeypatch.setattr(FakeOllama, "generate", unavailable)
    assert client.post("/api/image/prompt-assist", json=request).status_code == 502


def test_status_isolated_from_service(image_client, monkeypatch):
    client, _ = image_client
    monkeypatch.setattr(image.httpx, "get", lambda *args, **kwargs: type("Response", (), {"is_success": True})())
    monkeypatch.setattr("backend.comfy_server.local_process.listening_pid", lambda port: 123)
    assert client.get("/api/image/status").json() == {"connected": True, "url": "http://127.0.0.1:8188", "status": "running", "port": 8188, "pid": 123}


def test_prompt_template_contains_examples_and_default_tags():
    template = (image.Path(image.PROMPTS_DIR) / "image_prompt_assist.md.example").read_text(encoding="utf-8")
    assert "1girl, solo, black hair, brown eyes, long hair, straight hair" in template
    assert "1girl, solo, silver hair, blue eyes, school uniform, smile" in template
    assert image.DEFAULT_POSITIVE_PREFIX == "masterpiece, best quality, amazing quality, very aesthetic, absurdres"
    assert image.DEFAULT_NEGATIVE_PROMPT == "lowres, (bad), text, error, fewer, extra, missing, worst quality, jpeg artifacts, low quality, watermark, unfinished, displeasing, oldest, early, chromatic aberration, signature, extra digits, artistic error, username, scan, [abstract]"