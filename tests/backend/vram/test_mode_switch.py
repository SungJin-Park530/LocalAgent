from langchain_core.messages import AIMessage

from backend.routers import chat, coding, image, image_generation
from backend.state_store import StateStore


def test_chat_and_coding_yield_comfy_before_running(client, tmp_path, monkeypatch, create_workspace):
    calls = []
    monkeypatch.setattr(chat, "yield_comfy_vram", lambda: calls.append("chat"))
    monkeypatch.setattr(coding, "yield_comfy_vram", lambda: calls.append("coding"))
    monkeypatch.setattr(chat, "run_agent_engine", lambda **kwargs: iter([{"type": "text", "content": "ok"}]))

    def fake_coding(*args, **kwargs):
        assert calls == ["chat", "coding"]
        message = AIMessage(content="done")
        yield {"type": "final", "content": "done", "steps_log": [], "stopped": False, "message": message}

    monkeypatch.setattr(coding, "stream_coding_agent", fake_coding)
    room_id = client.post("/api/chat/rooms", json={"name": "Test"}).json()["room_id"]
    assert client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "hello"}).status_code == 200
    _, workspace_id = create_workspace(client, tmp_path)
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]
    assert client.post(f"{prefix}/tasks/{task_id}/run", json={"prompt": "work", "phase": "act"}).status_code == 200
    assert calls == ["chat", "coding"]


def test_image_generation_unloads_ollama_before_stream(client, tmp_path, monkeypatch):
    store = StateStore(tmp_path / "image.db")
    monkeypatch.setattr(image, "get_store", lambda: store)
    calls = []
    monkeypatch.setattr(image_generation, "unload_ollama_models", lambda: calls.append("unload"))

    async def generate(*args, **kwargs):
        assert calls == ["unload"]
        yield "progress", {"step": 1}

    monkeypatch.setattr(image_generation.comfy_image, "generate", generate)
    response = client.post("/api/image/generate", json={"mode": "txt2img", "prompt": "sun", "base_model": "base.safetensors"})
    assert response.status_code == 200
    assert '"progress"' in response.text
    assert calls == ["unload"]