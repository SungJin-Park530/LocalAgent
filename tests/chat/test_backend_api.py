from concurrent.futures import ThreadPoolExecutor
from threading import Event

from backend.routers import chat
from backend.runtime import cancellation_registry
from backend.state_store import StateStore
import coding_manager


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


def test_tool_approval_persists_and_reruns_original_prompt(client, monkeypatch, parse_events):
    calls = []

    def fake_agent(**kwargs):
        calls.append(kwargs)
        if "web" not in kwargs["selected_tools"]:
            yield {"type": "text", "content": "웹 도구를 활성화할까요?"}
            yield {"type": "tool_approval", "tool_approval": {"required_tools": ["web"], "required_tool_labels": ["웹·쇼핑 검색"], "original_prompt": "untrusted"}}
        else:
            yield {"type": "text", "content": "검색 결과"}

    monkeypatch.setattr(chat, "run_agent_engine", fake_agent)
    room_id = client.post("/api/chat/rooms", json={"name": "Test", "selected_tools": ["files"]}).json()["room_id"]
    prefix = f"/api/chat/rooms/{room_id}"
    response = client.post(f"{prefix}/stream", json={"message": "원문 요청"})
    assert [event["type"] for event in parse_events(response)] == ["text", "tool_approval", "done"]
    room = client.get(prefix).json()
    assert room["messages"][1]["tool_approval"] == {"status": "pending", "required_tools": ["web"], "required_tool_labels": ["웹·쇼핑 검색"], "original_prompt": "원문 요청"}
    response = client.post(f"{prefix}/messages/1/tool-approval", json={"action": "approve"})
    assert response.status_code == 200
    assert [event["type"] for event in parse_events(response)] == ["text", "done"]
    room = client.get(prefix).json()
    assert room["selected_tools"] == ["files", "web"]
    assert room["messages"][1]["tool_approval"]["status"] == "approved"
    assert [message["role"] for message in room["messages"]] == ["user", "assistant", "assistant"]
    assert room["messages"][-1]["blocks"] == [{"type": "text", "content": "검색 결과"}]
    assert calls[-1]["user_message"] == "원문 요청"
    assert calls[-1]["selected_tools"] == ["files", "web"]
    assert client.post(f"{prefix}/messages/1/tool-approval", json={"action": "approve"}).status_code == 409


def test_tool_approval_decline_and_expiration(client, monkeypatch):
    def fake_agent(**kwargs):
        yield {"type": "text", "content": "승인하시겠습니까?"}
        yield {"type": "tool_approval", "tool_approval": {"required_tools": ["browser"], "required_tool_labels": ["브라우저 기록"]}}

    monkeypatch.setattr(chat, "run_agent_engine", fake_agent)
    room_id = client.post("/api/chat/rooms", json={"name": "Test"}).json()["room_id"]
    prefix = f"/api/chat/rooms/{room_id}"
    client.post(f"{prefix}/stream", json={"message": "첫 요청"})
    response = client.post(f"{prefix}/messages/1/tool-approval", json={"action": "decline"})
    assert response.json()["messages"][1]["tool_approval"]["status"] == "declined"
    assert client.get(prefix).json()["selected_tools"] == []
    assert client.post(f"{prefix}/messages/1/tool-approval", json={"action": "approve"}).status_code == 409
    client.post(f"{prefix}/stream", json={"message": "두 번째 요청"})
    client.post(f"{prefix}/stream", json={"message": "세 번째 요청"})
    room = client.get(prefix).json()
    assert room["messages"][3]["tool_approval"]["status"] == "expired"
    assert room["messages"][5]["tool_approval"]["status"] == "pending"
    assert client.post(f"{prefix}/messages/3/tool-approval", json={"action": "approve"}).status_code == 409
    assert client.post(f"{prefix}/messages/-1/tool-approval", json={"action": "approve"}).status_code == 404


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