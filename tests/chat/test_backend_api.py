from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from backend.routers import chat
from backend.runtime import cancellation_registry
from backend.state_store import StateStore
import coding_manager


def test_workspace_api_is_room_scoped_and_rejects_stale_saves(client):
    first = client.post("/api/chat/rooms", json={"name": "first"}).json()["room_id"]
    second = client.post("/api/chat/rooms", json={"name": "second"}).json()["room_id"]
    path = f"/api/chat/rooms/{first}/workspace"
    assert client.get(path).json()["memory"]["version"] == 0
    response = client.put(path + "/memory", json={"content": "기억", "expected_version": 0})
    assert response.status_code == 200
    assert response.json()["memory"]["updated_by"] == "user"
    assert client.put(path + "/memory", json={"content": "오래된 내용", "expected_version": 0}).status_code == 409
    assert client.get(path).json()["memory"]["content"] == "기억"
    assert client.get(f"/api/chat/rooms/{second}/workspace").json()["memory"]["content"] == ""
    assert client.get("/api/chat/rooms/missing/workspace").status_code == 404
    assert client.put(path + "/unknown", json={"content": "", "expected_version": 0}).status_code == 422


def test_document_api_returns_previous_content_only_for_document(client):
    room_id = client.post("/api/chat/rooms", json={"name": "document"}).json()["room_id"]
    path = f"/api/chat/rooms/{room_id}/workspace"
    assert client.put(path + "/document", json={"content": "이전", "expected_version": 0}).json()["document"]["previous_content"] == ""
    response = client.put(path + "/document", json={"content": "수정", "expected_version": 1})
    assert response.json()["document"]["previous_content"] == "이전"
    assert "previous_content" not in response.json()["memory"]
    assert client.get(path).json()["document"]["previous_content"] == "이전"


def test_workspace_update_signal_is_streamed_and_persisted(client, monkeypatch, parse_events):
    room_id = client.post("/api/chat/rooms", json={"name": "signals"}).json()["room_id"]
    monkeypatch.setattr(chat, "run_agent_engine", lambda **kwargs: iter([
        {"type": "workspace_updated", "memory_updated": True, "document_updated": False},
        {"type": "text", "content": "done"},
    ]))
    response = client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "hello"})
    assert [event["type"] for event in parse_events(response)] == ["workspace_updated", "text", "done"]
    message = client.get(f"/api/chat/rooms/{room_id}").json()["messages"][-1]
    assert message["memory_updated"] is True
    assert message["document_updated"] is False


@pytest.mark.parametrize(("memory", "document", "expected"), [
    (True, False, "장기기억 메모리를 업데이트했습니다."),
    (False, True, "문서를 업데이트했습니다."),
    (True, True, "장기기억 메모리와 문서를 업데이트했습니다."),
])
def test_workspace_update_empty_text_emits_and_persists_fallback(client, monkeypatch, parse_events, memory, document, expected):
    room_id = client.post("/api/chat/rooms", json={"name": "fallback"}).json()["room_id"]
    monkeypatch.setattr(chat, "run_agent_engine", lambda **kwargs: iter([
        {"type": "workspace_updated", "memory_updated": memory, "document_updated": document},
        {"type": "think", "content": "생각"},
        {"type": "text", "content": " \n"},
    ]))
    events = parse_events(client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "수정"}))
    assert [event["type"] for event in events] == ["workspace_updated", "think", "text", "text", "done"]
    assert events[-2]["payload"]["content"] == expected
    blocks = client.get(f"/api/chat/rooms/{room_id}").json()["messages"][-1]["blocks"]
    assert "".join(block["content"] for block in blocks if block["type"] == "text").strip() == expected


@pytest.mark.parametrize("content", ["완료", "가", "  완료  "])
def test_workspace_update_existing_text_has_no_fallback(client, monkeypatch, parse_events, content):
    room_id = client.post("/api/chat/rooms", json={"name": "answer"}).json()["room_id"]
    monkeypatch.setattr(chat, "run_agent_engine", lambda **kwargs: iter([
        {"type": "workspace_updated", "memory_updated": True, "document_updated": True},
        {"type": "text_chunk", "content": content},
    ]))
    events = parse_events(client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "수정"}))
    assert [event["type"] for event in events] == ["workspace_updated", "text_chunk", "done"]
    assert events[1]["payload"]["content"] == content


def test_workspace_update_error_does_not_emit_fallback(client, monkeypatch, parse_events):
    room_id = client.post("/api/chat/rooms", json={"name": "failure"}).json()["room_id"]
    def fake_agent(**kwargs):
        yield {"type": "workspace_updated", "memory_updated": True}
        raise RuntimeError("model failure")
    monkeypatch.setattr(chat, "run_agent_engine", fake_agent)
    events = parse_events(client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "수정"}))
    assert [event["type"] for event in events] == ["workspace_updated", "error"]
    assert events[-1]["payload"]["detail"] == "model failure"


def test_workspace_update_cancel_does_not_emit_fallback(client, monkeypatch, parse_events):
    room_id = client.post("/api/chat/rooms", json={"name": "cancel"}).json()["room_id"]
    entered, resume = Event(), Event()
    def fake_agent(**kwargs):
        yield {"type": "workspace_updated", "document_updated": True}
        entered.set()
        assert resume.wait(5)
    monkeypatch.setattr(chat, "run_agent_engine", fake_agent)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(client.post, f"/api/chat/rooms/{room_id}/stream", json={"message": "수정"})
        try:
            assert entered.wait(5)
            assert client.post(f"/api/chat/rooms/{room_id}/cancel").status_code == 200
        finally:
            resume.set()
        events = parse_events(future.result(timeout=10))
    assert [event["type"] for event in events] == ["workspace_updated", "cancelled"]


def test_workspace_update_blank_model_response_runs_fallback_through_graph(client, monkeypatch, parse_events, tmp_path):
    import engine
    from langchain_core.messages import AIMessageChunk

    room_id = client.post("/api/chat/rooms", json={"name": "graph"}).json()["room_id"]
    calls = []
    class Model:
        def __init__(self, **kwargs):
            self.model, self.num_ctx, self.num_predict = kwargs["model"], kwargs["num_ctx"], kwargs["num_predict"]

        def bind_tools(self, tools):
            return self

        def stream(self, messages):
            calls.append(messages)
            if len(calls) == 1:
                yield AIMessageChunk(content="", tool_calls=[{"name": "update_document", "args": {"content": "수정된 문서"}, "id": "call-1"}])
            else:
                yield AIMessageChunk(content="", response_metadata={"done_reason": "stop"})

    monkeypatch.setattr(engine, "ChatOllama", Model)
    monkeypatch.setattr(engine, "classify_intent", lambda message: ("document", 1.0))
    monkeypatch.setattr(engine, "CHECKPOINT_DB_PATH", str(tmp_path / "checkpoints.db"))
    monkeypatch.setattr(engine, "assemble_system_prompt", lambda *args, **kwargs: "system")
    events = parse_events(client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "문서를 수정해"}))
    assert [event["type"] for event in events][-2:] == ["text", "done"]
    assert events[-2]["payload"]["content"] == "문서를 업데이트했습니다."
    assert len(calls) == 3
    assert "짧고 자연스럽게 안내" in calls[0][0].content
    assert client.get(f"/api/chat/rooms/{room_id}/workspace").json()["document"]["content"] == "수정된 문서"


def test_message_feedback_persists_and_toggles(client, monkeypatch):
    room_id = client.post("/api/chat/rooms", json={"name": "Feedback"}).json()["room_id"]
    monkeypatch.setattr(chat, "run_agent_engine", lambda **kwargs: iter([{"type": "text", "content": "Hello"}]))
    client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "Hi"})
    path = f"/api/chat/rooms/{room_id}"
    message = client.get(path).json()["messages"][-1]
    assert message["feedback"] is None
    feedback_path = f"/api/messages/{message['id']}/feedback"
    for value in (1, -1, None):
        assert client.patch(feedback_path, json={"feedback": value}).json()["feedback"] == value
        assert client.get(path).json()["messages"][-1]["feedback"] == value
    for value in (0, 2, True, "1"):
        assert client.patch(feedback_path, json={"feedback": value}).status_code == 422
    assert client.patch(feedback_path, json={}).status_code == 422
    assert client.patch("/api/messages/chat-999999/feedback", json={"feedback": 1}).status_code == 404
    assert client.patch(f"/api/messages/chat-{'9' * 100}/feedback", json={"feedback": 1}).status_code == 404


def test_coding_feedback_survives_state_save(client):
    state = {"version": 1, "workspaces": {"w": {"tasks": {"t": {"messages": [{"role": "assistant", "content": "code"}]}}}}}
    store = StateStore(coding_manager._state_path())
    store.save_coding(state)
    message = client.get("/api/coding/state").json()["workspaces"]["w"]["tasks"]["t"]["messages"][0]
    assert message["id"].startswith("coding-")
    assert client.patch(f"/api/messages/{message['id']}/feedback", json={"feedback": -1}).status_code == 200
    store.save_coding(state)
    assert client.get("/api/coding/state").json()["workspaces"]["w"]["tasks"]["t"]["messages"][0]["feedback"] == -1
    assert client.patch(f"/api/messages/{message['id']}/feedback", json={"feedback": None}).json()["feedback"] is None


def test_chat_crud_and_stream(client, monkeypatch, parse_events):
    response = client.post("/api/chat/rooms", json={"name": "Test", "selected_tools": []})
    assert response.status_code == 201
    room_id = response.json()["room_id"]
    assert client.patch(f"/api/chat/rooms/{room_id}", json={"name": "Renamed"}).json()["name"] == "Renamed"
    monkeypatch.setattr(chat, "run_agent_engine", lambda **kwargs: iter([{"type": "text", "content": "Hello"}]))
    response = client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "Hi"})
    assert [event["type"] for event in parse_events(response)] == ["text", "done"]
    room = client.get(f"/api/chat/rooms/{room_id}").json()
    assert room["messages"][-1]["blocks"] == [{"type": "text", "content": "Hello"}]
    assert client.delete(f"/api/chat/rooms/{room_id}").status_code == 200


def test_legacy_tool_approval_endpoint_is_removed(client):
    room_id = client.post("/api/chat/rooms", json={"name": "Test"}).json()["room_id"]
    assert client.post(f"/api/chat/rooms/{room_id}/messages/1/tool-approval", json={"action": "approve"}).status_code == 404


def test_chat_settings_options_and_model_persistence(client, monkeypatch):
    monkeypatch.setattr(chat, "get_available_personas", lambda: [{"key": "sample", "display": "Sample"}])
    monkeypatch.setattr(chat, "get_available_custom_prompts", lambda: ["example.md"])
    options = client.get("/api/chat/options").json()
    assert options["personas"] == [{"key": "sample", "display": "Sample"}]
    assert options["custom_prompts"] == ["example.md"]
    assert any(profile["key"] == options["default_model"] for profile in options["model_profiles"])
    response = client.post("/api/chat/rooms", json={"name": "Test", "model": "custom:latest", "persona": "sample", "custom_prompt": "example.md", "selected_tools": ["web"]})
    assert response.status_code == 201
    room_id = response.json()["room_id"]
    room = client.get(f"/api/chat/rooms/{room_id}").json()
    assert (room["model"], room["persona"], room["custom_prompt"], room["selected_tools"]) == ("custom:latest", "sample", "example.md", ["web"])
    assert client.patch(f"/api/chat/rooms/{room_id}", json={"model": " "}).status_code == 422
    assert client.patch(f"/api/chat/rooms/{room_id}", json={"model": "updated:latest", "persona": None, "custom_prompt": None}).status_code == 200
    assert client.get(f"/api/chat/rooms/{room_id}").json()["model"] == "updated:latest"
    calls = []

    def fake_agent(**kwargs):
        calls.append(kwargs)
        return iter([{"type": "text", "content": "ok"}])

    monkeypatch.setattr(chat, "run_agent_engine", fake_agent)
    assert client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "Hi"}).status_code == 200
    assert client.post(f"/api/chat/rooms/{room_id}/stream", json={"message": "Hi", "profile_key": "explicit"}).status_code == 200
    assert [call["profile_key"] for call in calls] == ["updated:latest", "explicit"]


def test_chat_cancel_persists_partial_reply(client, monkeypatch, parse_events):
    room_id = client.post("/api/chat/rooms", json={"name": "Test"}).json()["room_id"]
    entered, resume = Event(), Event()

    def fake_agent(**kwargs):
        yield {"type": "text", "content": "partial"}
        entered.set()
        assert resume.wait(5)
        yield {"type": "text", "content": " result"}

    monkeypatch.setattr(chat, "run_agent_engine", fake_agent)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(client.post, f"/api/chat/rooms/{room_id}/stream", json={"message": "Hi"})
        try:
            assert entered.wait(5)
            assert client.post(f"/api/chat/rooms/{room_id}/cancel").status_code == 200
            assert client.patch(f"/api/chat/rooms/{room_id}", json={"name": "Busy"}).status_code == 409
        finally:
            resume.set()
        response = future.result(timeout=10)
    assert parse_events(response)[-1]["type"] == "cancelled"
    room = client.get(f"/api/chat/rooms/{room_id}").json()
    assert room["messages"][-1]["blocks"] == [{"type": "text", "content": "partial result"}]
    assert cancellation_registry.get("chat:" + room_id) is None