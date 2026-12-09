import asyncio
import base64
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import comfy_image
from backend.comfy_image import PRESETS, RATIOS, build_workflow
from backend.main import app
from backend.routers import image, image_generation
from backend.state_store import StateStore


def parameters():
    return {"base_model": "base.safetensors", "loras": [{"name": "one", "weight": 0.5}, {"name": "two", "weight": 0.8}],
            "prompt": "sun", "negative_prompt": "rain", "width": 1024, "height": 1024,
            "batch": 2, "seed": 42, "steps": 24, "cfg": 6.0, "denoise": 0.6}


def test_sdxl_workflow():
    graph = build_workflow(parameters())
    assert PRESETS == {"fast": (16, 5.5), "balanced": (24, 6.0), "high": (32, 6.5)}
    assert RATIOS == {"1:1": (1024, 1024), "16:9": (1216, 832), "9:16": (832, 1216)}
    assert graph["lora_1"]["inputs"]["model"] == ["lora_0", 0]
    assert graph["clip"]["inputs"] == {"clip": ["lora_1", 1], "stop_at_clip_layer": -2}
    assert graph["sampler"]["inputs"]["latent_image"] == ["latent", 0]
    assert graph["sampler"]["inputs"]["sampler_name"] == "euler_ancestral"
    assert graph["latent"]["inputs"]["batch_size"] == 2


def test_workflow_sampler_parameter_guards():
    values = {**parameters(), "mode": "txt2img", "denoise": 0, "cfg": 0, "steps": 0}
    sampler = build_workflow(values)["sampler"]["inputs"]
    assert sampler["denoise"] == 1.0
    assert sampler["cfg"] == 6.0
    assert sampler["steps"] == 1
    values.update(mode="img2img", denoise=0.05, cfg=0.5, steps=2)
    sampler = build_workflow(values, "upload.png")["sampler"]["inputs"]
    assert sampler["denoise"] == 0.05
    assert sampler["cfg"] == 1.0
    assert sampler["steps"] == 2


def test_image_workflows():
    graph = build_workflow(parameters(), "upload.png")
    assert graph["encode"]["inputs"]["pixels"] == ["load", 0]
    assert graph["sampler"]["inputs"]["denoise"] == 0.6
    assert graph["repeat"]["inputs"]["amount"] == 2
    graph = build_workflow(parameters(), "upload.png", upscale=True)
    assert graph["scale"]["inputs"]["scale_by"] == 2.0
    assert graph["encode"]["inputs"]["pixels"] == ["scale", 0]
    assert graph["sampler"]["inputs"]["denoise"] == 0.35


def png(width=16, height=16):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "red").save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def client(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "state.db")
    monkeypatch.setattr(image, "get_store", lambda: store)
    monkeypatch.setattr(image_generation, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(image_generation, "unload_ollama_models", lambda: {"success": True, "status": "already_empty"})
    with TestClient(app) as test_client:
        yield test_client, store


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_stream_saves_each_output_and_upscales(client, monkeypatch):
    test_client, store = client
    calls = []

    async def fake_generate(url, params, reference, upscale):
        calls.append((url, params, reference, upscale))
        yield "progress", {"step": 2, "max_steps": 4, "percent": 50}
        yield "image", png(32 if upscale else 16, 32 if upscale else 16)
        if not upscale:
            yield "image", png()

    monkeypatch.setattr(comfy_image, "generate", fake_generate)
    request = {"mode": "txt2img", "prompt": "sun", "base_model": "base.safetensors", "preset": "fast", "batch": 2, "seed": 42}
    response = test_client.post("/api/image/generate", json=request)
    result = events(response)
    assert response.status_code == 200 and response.headers["content-type"].startswith("text/event-stream")
    assert [event["type"] for event in result] == ["progress", "complete", "complete"]
    assert calls[0][1]["steps"] == 16 and calls[0][1]["cfg"] == 5.5
    assert len(test_client.get("/api/image/history").json()) == 2
    first = result[1]["payload"]
    assert test_client.get(first["image_url"]).content == png()
    response = test_client.post("/api/image/upscale", json={"generation_id": first["generation"]["id"]})
    result = events(response)
    assert result[-1]["payload"]["generation"]["mode"] == "img2img"
    assert result[-1]["payload"]["generation"]["width"] == 32
    assert calls[1][2] == png() and calls[1][3] is True
    assert calls[1][1]["denoise"] == 0.35 and calls[1][1]["seed"] == 42


def test_img2img_and_invalid_inputs(client, monkeypatch):
    test_client, _ = client
    calls = []

    async def fake_generate(url, params, reference, upscale):
        calls.append((params, reference))
        yield "image", png()

    monkeypatch.setattr(comfy_image, "generate", fake_generate)
    request = {"mode": "img2img", "prompt": "sun", "base_model": "dir/base.safetensors", "denoise": 0.45,
               "steps": 30, "cfg": 8, "reference_image_base64": base64.b64encode(png()).decode()}
    assert events(test_client.post("/api/image/generate", json=request))[-1]["type"] == "complete"
    assert calls[0][0]["denoise"] == 0.45 and calls[0][0]["steps"] == 30 and calls[0][1] == png()
    for bad in ("../secret", "/absolute", "C:\\secret", "..\\secret"):
        assert test_client.post("/api/image/generate", json={**request, "base_model": bad}).status_code == 422
    assert test_client.post("/api/image/generate", json={**request, "reference_image_base64": "not an image"}).status_code == 422
    assert test_client.post("/api/image/generate", json={**request, "reference_image_base64": base64.b64encode(b"invalid").decode()}).status_code == 422
    assert test_client.post("/api/image/generate", json={**request, "reference_generation_id": 1}).status_code == 422
    assert test_client.post("/api/image/generate", json={**request, "seed": 2**53}).status_code == 422
    assert test_client.post("/api/image/generate", json={**request, "denoise": 0.049}).status_code == 422
    assert test_client.post("/api/image/generate", json={**request, "cfg": 0}).status_code == 422
    txt2img = {"mode": "txt2img", "prompt": "sun", "base_model": "base", "denoise": 0}
    assert events(test_client.post("/api/image/generate", json=txt2img))[-1]["type"] == "complete"
    assert calls[-1][0]["denoise"] == 1.0
    assert test_client.post("/api/image/upscale", json={"generation_id": 999}).status_code == 404
    monkeypatch.setattr(image_generation, "MAX_REQUEST_BYTES", 10)
    assert test_client.post("/api/image/generate", content=b"x" * 11).status_code == 413


def test_reference_and_file_sandbox(client, tmp_path, monkeypatch):
    test_client, store = client
    folder = tmp_path / "generated_images"
    folder.mkdir()
    (folder / "sample.png").write_bytes(png())
    (folder / "private.txt").write_text("private")
    outside = tmp_path / "secret.png"
    outside.write_bytes(png())
    with store._connect() as connection, connection:
        cursor = connection.execute("INSERT INTO image_generations (mode, prompt, base_model, width, height, steps, cfg, seed, image_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    ("txt2img", "sun", "base", 16, 16, 24, 6, 42, str(outside)))
        bad_id = cursor.lastrowid
        cursor = connection.execute("INSERT INTO image_generations (mode, prompt, base_model, width, height, steps, cfg, seed, image_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    ("txt2img", "sun", "base", 16, 16, 24, 6, 42, str(folder / "sample.png")))
        good_id = cursor.lastrowid
    assert test_client.get("/api/image/files/sample.png").content == png()
    assert test_client.get("/api/image/files/private.txt").status_code == 404
    assert test_client.get("/api/image/files/%2e%2e%5csecret.png").status_code == 404
    assert test_client.post("/api/image/upscale", json={"generation_id": bad_id}).status_code == 404
    calls = []

    async def fake_generate(url, params, reference, upscale):
        calls.append(reference)
        yield "image", png()

    monkeypatch.setattr(comfy_image, "generate", fake_generate)
    request = {"mode": "img2img", "prompt": "sun", "base_model": "base", "reference_generation_id": good_id}
    assert events(test_client.post("/api/image/generate", json=request))[-1]["type"] == "complete"
    assert calls == [png()]


def test_existing_output_is_not_removed_on_collision(client, tmp_path, monkeypatch):
    folder = tmp_path / "generated_images"
    folder.mkdir()
    path = folder / "collision.png"
    path.write_bytes(png())
    monkeypatch.setattr(image_generation, "uuid4", lambda: type("Id", (), {"hex": "collision"})())
    with pytest.raises(FileExistsError):
        image_generation.save_generation(client[1], {**parameters(), "mode": "txt2img"}, png())
    assert path.read_bytes() == png()


def test_stream_error_event(client, monkeypatch):
    async def fail(*args):
        raise RuntimeError("offline")
        yield

    monkeypatch.setattr(comfy_image, "generate", fail)
    result = events(client[0].post("/api/image/generate", json={"mode": "txt2img", "prompt": "sun", "base_model": "base"}))
    assert result == [{"type": "error", "payload": {"detail": "offline"}}]


@pytest.mark.parametrize("with_reference", [False, True])
def test_comfy_transport_connects_first_and_filters_prompt(monkeypatch, with_reference):
    calls = []
    messages = [
        {"type": "progress", "data": {"prompt_id": "other", "value": 99, "max": 100}},
        {"type": "progress", "data": {"prompt_id": "ours", "value": 2, "max": 4}},
        {"type": "execution_success", "data": {"prompt_id": "ours"}},
        {"type": "executing", "data": {"prompt_id": "ours", "node": None}},
    ]

    class Socket:
        async def __aenter__(self):
            calls.append("connect")
            return self

        async def __aexit__(self, *args):
            pass

        async def recv(self):
            return json.dumps(messages.pop(0))

    class Response:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            pass

        def json(self):
            return self.body

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, **kwargs):
            if url.endswith("/upload/image"):
                calls.append("upload")
                assert kwargs["files"]["image"][0] == "reference.jpg"
                assert kwargs["files"]["image"][2] == "image/jpeg"
                return Response({"name": "uploaded.jpg", "subfolder": "inputs"})
            calls.append("queue")
            if with_reference:
                assert kwargs["json"]["prompt"]["load"]["inputs"]["image"] == "inputs/uploaded.jpg"
            return Response({"prompt_id": "ours"})

        async def get(self, url):
            calls.append("history")
            return Response({"ours": {"outputs": {"save": {"images": [{"filename": "out.png", "subfolder": "", "type": "output"}]}}}})

    async def download(client, url, params):
        calls.append("download")
        return png()

    monkeypatch.setattr(comfy_image.websockets, "connect", lambda *args, **kwargs: Socket())
    monkeypatch.setattr(comfy_image.httpx, "AsyncClient", Client)
    monkeypatch.setattr(comfy_image, "_download", download)

    reference = None
    if with_reference:
        buffer = io.BytesIO()
        Image.new("RGB", (16, 16)).save(buffer, format="JPEG")
        reference = buffer.getvalue()

    async def run():
        return [event async for event in comfy_image.generate("http://localhost:8188", parameters(), reference)]

    result = asyncio.run(run())
    assert calls == (["connect", "upload", "queue", "history", "download"] if with_reference else ["connect", "queue", "history", "download"])
    assert result == [("progress", {"step": 2, "max_steps": 4, "percent": 50}), ("image", png())]


def test_comfy_execution_error(client, monkeypatch):
    class Socket:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def recv(self):
            return json.dumps({"type": "execution_error", "data": {"prompt_id": "ours", "exception_message": "sampler failed"}})

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"prompt_id": "ours"}

    class Client:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, **kwargs):
            return Response()

    monkeypatch.setattr(comfy_image.websockets, "connect", lambda *args, **kwargs: Socket())
    monkeypatch.setattr(comfy_image.httpx, "AsyncClient", Client)
    result = events(client[0].post("/api/image/generate", json={"mode": "txt2img", "prompt": "sun", "base_model": "base"}))
    assert result == [{"type": "error", "payload": {"detail": "sampler failed"}}]