import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

import coding_manager
import room_manager
from backend.main import app
from backend.routers import chat, coding, system
from backend.runtime import cancellation_registry


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(coding_manager, "DATA_DIR", str(tmp_path / "data"))
    room_path = str(tmp_path / "data" / "app_state.db")
    load_rooms = room_manager.load_room_state
    save_rooms = room_manager.save_room_state
    monkeypatch.setattr(room_manager, "load_room_state", lambda: load_rooms(room_path))
    monkeypatch.setattr(room_manager, "save_room_state", lambda rooms, active: save_rooms(rooms, active, room_path))
    monkeypatch.setattr(chat, "delete_room_checkpoint", lambda thread_id: None)
    monkeypatch.setattr(chat, "yield_comfy_vram", lambda: {"success": True, "status": "unloaded"})
    monkeypatch.setattr(coding, "yield_comfy_vram", lambda: {"success": True, "status": "unloaded"})
    with TestClient(app) as test_client:
        yield test_client


def create_workspace(client, tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    response = client.post("/api/coding/workspaces", json={"root_path": str(root)})
    assert response.status_code == 201
    return root, response.json()["id"]


def parse_events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_ollama_status_schema(client, monkeypatch):
    monkeypatch.setattr(system, "check_ollama_status", lambda: {"connected": False, "message": "offline", "models": []})
    response = client.get("/api/system/ollama-status")
    assert response.status_code == 200
    assert response.json() == {"connected": False, "message": "offline", "models": []}


def test_system_actions_and_cors(client, monkeypatch):
    monkeypatch.setattr(system, "start_ollama_background", lambda: {"status": "starting", "message": "requested", "models": []})
    monkeypatch.setattr(system, "_pick_folder", lambda: None)
    assert client.post("/api/system/ollama-start").json()["status"] == "starting"
    assert client.post("/api/system/pick-folder").json() == {"path": None}
    response = client.options("/api/coding/state", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_workspace_task_file_diff_and_undo(client, tmp_path):
    root, workspace_id = create_workspace(client, tmp_path)
    original = "value = 1\n"
    (root / "example.py").write_bytes(original.encode("utf-8"))
    prefix = f"/api/coding/workspaces/{workspace_id}"
    response = client.post(f"{prefix}/tasks", json={"title": "Initial"})
    assert response.status_code == 201
    task_id = response.json()["id"]
    response = client.patch(f"{prefix}/tasks/{task_id}", json={"title": "Updated", "pinned_files": ["example.py"], "workflow_mode": "auto_act", "selected_model": "gemma4:12b"})
    assert response.status_code == 200
    assert response.json()["title"] == "Updated"
    assert client.get(f"{prefix}/tree").status_code == 200
    assert client.get(f"{prefix}/file", params={"path": "example.py"}).json()["content"] == original
    assert client.get(f"{prefix}/file", params={"path": "../secret"}).status_code == 400
    assert client.put(f"{prefix}/file", json={"path": "image.png", "content": "text"}).status_code == 400
    assert client.put(f"{prefix}/file", json={"path": "example.py", "content": "def broken(:\n"}).status_code == 400
    assert (root / "example.py").read_text(encoding="utf-8") == original
    response = client.put(f"{prefix}/file", json={"path": "example.py", "content": "value = 2\n"})
    assert response.status_code == 200
    diff = client.get(f"{prefix}/diff").json()
    assert "-value = 1" in diff["unified_diff"]
    assert diff["files"] == [{"file_path": "example.py", "original": original, "modified": "value = 2\n"}]
    assert client.post(f"{prefix}/undo").json()["restored"] == ["example.py"]
    assert (root / "example.py").read_text(encoding="utf-8") == original
    assert client.delete(f"{prefix}/tasks/{task_id}").status_code == 200
    assert client.delete(prefix).status_code == 200


def test_coding_sse_serializes_messages_and_persists_plan(client, tmp_path, monkeypatch):
    _, workspace_id = create_workspace(client, tmp_path)
    task_id = client.post(f"/api/coding/workspaces/{workspace_id}/tasks", json={}).json()["id"]
    call = AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "a.py"}, "id": "call-1"}])
    result = ToolMessage(content="file contents", name="read_file_lines", tool_call_id="call-1")
    final = AIMessage(content="A plan")

    def fake_agent(*args, **kwargs):
        yield {"type": "tool_start", "step": 1, "tool": "read_file_lines", "detail": "a.py", "message": call, "node": "agent"}
        yield {"type": "tool_end", "step": 1, "tool": "read_file_lines", "ok": True, "summary": "file contents", "message": result, "node": "tools"}
        yield {"type": "final", "content": "A plan", "steps_log": [{"step": 1, "tool": "read_file_lines", "ok": True}], "stopped": False, "message": final, "node": "agent"}

    monkeypatch.setattr(coding, "stream_coding_agent", fake_agent)
    response = client.post(f"/api/coding/workspaces/{workspace_id}/tasks/{task_id}/run", json={"prompt": "Plan", "phase": "plan"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_events(response)
    assert [event["type"] for event in events] == ["tool_start", "tool_end", "final"]
    assert events[0]["payload"]["message"]["type"] == "ai"
    assert events[1]["payload"]["message"]["type"] == "tool"
    task = client.get("/api/coding/state").json()["workspaces"][workspace_id]["tasks"][task_id]
    assert task["pending_plan"] == "A plan"
    assert task["messages"][-1]["steps_log"][0]["ok"] is True


def test_model_config_and_plan_act_switch(client, tmp_path, monkeypatch):
    root, workspace_id = create_workspace(client, tmp_path)
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]
    models = {"plan_model": "gemma4:12b", "act_model": "ollama:custom"}
    response = client.patch(f"{prefix}/model-config", json=models)
    assert response.status_code == 200
    assert json.loads((root / ".key.tomato").read_text(encoding="utf-8"))["coding_model_config"] == models
    calls = []

    def fake_agent(messages, root_path, phase, manager, model, **kwargs):
        calls.append((phase, model))
        message = AIMessage(content="plan" if phase == "plan" else "done")
        yield {"type": "final", "content": message.content, "steps_log": [], "stopped": False, "message": message}

    monkeypatch.setattr(coding, "stream_coding_agent", fake_agent)
    monkeypatch.setattr(coding, "warmup_coding_model", lambda model: calls.append(("warmup", model)))
    path = f"{prefix}/tasks/{task_id}/run"
    assert parse_events(client.post(path, json={"prompt": "plan", "phase": "plan"}))[-1]["type"] == "final"
    events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["tool_start", "tool_end", "final"]
    assert events[0]["payload"]["step"] == 0
    assert "gemma4:12b -> ollama:custom" in events[0]["payload"]["tool"]
    assert events[1]["payload"]["ok"] is True
    assert events[-1]["payload"]["steps_log"][0]["ok"] is True
    assert calls == [("plan", "gemma4:12b"), ("warmup", "ollama:custom"), ("act", "ollama:custom")]
    assert client.delete(prefix).status_code == 200
    assert client.get('/api/coding/state').json()['workspaces'][workspace_id]['connected'] is False
    assert client.post('/api/coding/workspaces', json={'root_path': str(root)}).json()['id'] == workspace_id


def test_model_switch_skip_and_warmup_failure_preserves_plan(client, tmp_path, monkeypatch):
    _, workspace_id = create_workspace(client, tmp_path)
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]
    path = f"{prefix}/tasks/{task_id}/run"
    calls = []

    def fake_agent(messages, root_path, phase, manager, model, **kwargs):
        calls.append((phase, model))
        response = AIMessage(content="plan" if phase == "plan" else "done")
        yield {"type": "final", "content": response.content, "steps_log": [], "stopped": False, "message": response}

    monkeypatch.setattr(coding, "stream_coding_agent", fake_agent)
    monkeypatch.setattr(coding, "warmup_coding_model", lambda model: pytest.fail("unexpected warmup"))
    client.post(path, json={"prompt": "plan", "phase": "plan"})
    events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["final"]
    models = {"plan_model": "gemma4:12b", "act_model": "ollama:custom"}
    assert client.patch(f"{prefix}/model-config", json=models).status_code == 200
    events = parse_events(client.post(path, json={"prompt": "direct", "phase": "act"}))
    assert [event["type"] for event in events] == ["final"]
    client.post(path, json={"prompt": "plan again", "phase": "plan"})

    def fail_warmup(model):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(coding, "warmup_coding_model", fail_warmup)
    events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["tool_start", "tool_end", "error"]
    assert events[1]["payload"]["ok"] is False
    task = client.get("/api/coding/state").json()["workspaces"][workspace_id]["tasks"][task_id]
    assert task["pending_plan"] == "plan"
    assert calls == [("plan", "gemma4:12b"), ("act", "gemma4:12b"), ("act", "ollama:custom"), ("plan", "gemma4:12b")]


def test_coding_cancel_closes_pending_tools_and_releases_runtime(client, tmp_path, monkeypatch):
    _, workspace_id = create_workspace(client, tmp_path)
    task_id = client.post(f"/api/coding/workspaces/{workspace_id}/tasks", json={}).json()["id"]
    call = AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {}, "id": "call-1"}])

    def fake_agent(*args, **kwargs):
        cancellation_registry.get("coding:" + task_id).set()
        yield {"type": "tool_start", "step": 1, "tool": "read_file_lines", "message": call}

    monkeypatch.setattr(coding, "stream_coding_agent", fake_agent)
    response = client.post(f"/api/coding/workspaces/{workspace_id}/tasks/{task_id}/run", json={"prompt": "Work", "phase": "act"})
    assert [event["type"] for event in parse_events(response)] == ["cancelled"]
    task = client.get("/api/coding/state").json()["workspaces"][workspace_id]["tasks"][task_id]
    assert task["messages"][-2]["message"]["type"] == "tool"
    assert task["messages"][-2]["message"]["data"]["status"] == "error"
    assert cancellation_registry.get("coding:" + task_id) is None
    assert client.get(f"/api/coding/workspaces/{workspace_id}/diff").status_code == 200


def test_cancel_endpoint_interrupts_inflight_run(client, tmp_path, monkeypatch):
    _, workspace_id = create_workspace(client, tmp_path)
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]
    entered, resume = Event(), Event()
    call = AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {}, "id": "call-1"}])

    def fake_agent(*args, **kwargs):
        yield {"type": "tool_start", "step": 1, "tool": "read_file_lines", "message": call}
        entered.set()
        assert resume.wait(5)
        yield {"type": "tool_end", "step": 1, "tool": "read_file_lines", "ok": True,
               "summary": "done", "message": ToolMessage(content="done", name="read_file_lines", tool_call_id="call-1")}

    monkeypatch.setattr(coding, "stream_coding_agent", fake_agent)
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(client.post, f"{prefix}/tasks/{task_id}/run", json={"prompt": "Work", "phase": "act"})
        try:
            assert entered.wait(5)
            assert client.post(f"/api/coding/tasks/{task_id}/cancel").json()["cancel_requested"] is True
            assert client.post(f"{prefix}/undo").status_code == 409
        finally:
            resume.set()
        response = future.result(timeout=10)
    assert [event["type"] for event in parse_events(response)] == ["tool_start", "cancelled"]
    task = client.get("/api/coding/state").json()["workspaces"][workspace_id]["tasks"][task_id]
    assert task["messages"][-2]["message"]["type"] == "tool"
    assert task["messages"][-1]["steps_log"][0]["ok"] is True
    assert cancellation_registry.get("coding:" + task_id) is None


def test_coding_stream_error_and_unstarted_close(client, tmp_path, monkeypatch):
    _, workspace_id = create_workspace(client, tmp_path)
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]

    def fake_agent(*args, **kwargs):
        raise RuntimeError("model unavailable")
        yield

    monkeypatch.setattr(coding, "stream_coding_agent", fake_agent)
    response = client.post(f"{prefix}/tasks/{task_id}/run", json={"prompt": "Work", "phase": "plan"})
    assert parse_events(response)[0]["type"] == "error"
    stream_response = coding.run_task(workspace_id, task_id, coding.RunRequest(prompt="Again", phase="plan"))
    stream_response.stream.close()
    task = client.get("/api/coding/state").json()["workspaces"][workspace_id]["tasks"][task_id]
    assert task["messages"][-1]["content"] == "[Execution interrupted]"
    assert cancellation_registry.get("coding:" + task_id) is None
    assert client.get(f"{prefix}/diff").status_code == 200


def test_chat_crud_and_stream(client, monkeypatch):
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


def test_tool_approval_persists_and_reruns_original_prompt(client, monkeypatch):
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


def test_chat_cancel_persists_partial_reply(client, monkeypatch):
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