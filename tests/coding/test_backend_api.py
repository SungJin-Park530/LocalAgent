import json
import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from backend.routers import coding
from backend.runtime import cancellation_registry


def test_workspace_task_file_diff_and_undo(client, tmp_path, create_workspace):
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


def test_coding_sse_serializes_messages_and_persists_plan(client, tmp_path, monkeypatch, create_workspace, parse_events):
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


def test_model_config_and_plan_act_switch(client, tmp_path, monkeypatch, create_workspace, parse_events, caplog):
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
    monkeypatch.setattr(coding, "unload_ollama_model", lambda model: calls.append(("unload", model)))
    path = f"{prefix}/tasks/{task_id}/run"
    assert parse_events(client.post(path, json={"prompt": "plan", "phase": "plan"}))[-1]["type"] == "final"
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["tool_start", "tool_end", "final"]
    assert events[0]["payload"]["step"] == 0
    assert "gemma4:12b -> ollama:custom" in events[0]["payload"]["tool"]
    assert events[1]["payload"]["ok"] is True
    assert events[-1]["payload"]["steps_log"][0]["ok"] is True
    assert calls == [("plan", "gemma4:12b"), ("unload", "gemma4:12b"), ("act", "ollama:custom")]
    assert [record.getMessage() for record in caplog.records if "[VRAM/LLM] switch:" in record.getMessage()] == [
        "[VRAM/LLM] switch: gemma4:12b -> custom"
    ]
    assert client.delete(prefix).status_code == 200
    assert client.get('/api/coding/state').json()['workspaces'][workspace_id]['connected'] is False
    assert client.post('/api/coding/workspaces', json={'root_path': str(root)}).json()['id'] == workspace_id


def test_approved_plan_executes_fallback_through_coding_pipeline(client, tmp_path, monkeypatch, create_workspace, parse_events):
    import coding_engine

    root, workspace_id = create_workspace(client, tmp_path)
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]
    path = f"{prefix}/tasks/{task_id}/run"
    content = "value = 'approved'\n"
    call = json.dumps({"name": "create_or_overwrite_file", "arguments": {"file_path": "approved.py", "content": content, "reason": "승인된 코드 작성"}})

    class Model:
        def __init__(self):
            self.responses = iter([AIMessage(content="plan"), AIMessage(content=call), AIMessage(content="done")])

        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            return next(self.responses)

    model = Model()
    monkeypatch.setattr(coding_engine, "_make_model", lambda profile: model)
    assert client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}).status_code == 400
    assert not (root / "approved.py").exists()
    assert parse_events(client.post(path, json={"prompt": "plan", "phase": "plan"}))[-1]["type"] == "final"
    events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["tool_start", "tool_end", "final"]
    assert events[0]["payload"]["message"]["data"]["tool_calls"][0]["name"] == "create_or_overwrite_file"
    assert events[0]["payload"]["context"] == "approved.py — 승인된 코드 작성"
    assert events[1]["payload"]["ok"] is True
    assert events[1]["payload"]["context"] == events[0]["payload"]["context"]
    assert events[-1]["payload"]["steps_log"][0]["context"] == events[0]["payload"]["context"]
    task = client.get("/api/coding/state").json()["workspaces"][workspace_id]["tasks"][task_id]
    assert task["messages"][-1]["steps_log"][0]["context"] == events[0]["payload"]["context"]
    assert (root / "approved.py").read_text(encoding="utf-8") == content
    assert client.post(f"{prefix}/undo").json()["restored"] == ["approved.py"]


def test_plan_read_is_carried_through_api_approval(client, tmp_path, monkeypatch, create_workspace, parse_events):
    import coding_engine

    root, workspace_id = create_workspace(client, tmp_path)
    (root / "existing.txt").write_text("original", encoding="utf-8")
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]
    path = f"{prefix}/tasks/{task_id}/run"

    class Model:
        def __init__(self):
            self.inputs = []
            self.responses = iter([
                AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "existing.txt"}, "id": "read"}]),
                AIMessage(content="plan"),
                AIMessage(content="", tool_calls=[{"name": "replace_in_file", "args": {
                    "file_path": "existing.txt", "old_block": "original", "new_block": "changed"}, "id": "write"}]),
                AIMessage(content="done"),
            ])

        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            self.inputs.append(list(messages))
            return next(self.responses)

    model = Model()
    monkeypatch.setattr(coding_engine, "_make_model", lambda profile: model)
    assert parse_events(client.post(path, json={"prompt": "plan", "phase": "plan"}))[-1]["type"] == "final"
    events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert events[1]["payload"]["ok"] is True
    assert "1 | original" in model.inputs[2][0].content
    assert (root / "existing.txt").read_text(encoding="utf-8") == "changed"


def test_model_switch_skip_and_unload_failure_preserves_plan(client, tmp_path, monkeypatch, create_workspace, parse_events):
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
    monkeypatch.setattr(coding, "unload_ollama_model", lambda model: pytest.fail("unexpected unload"))
    client.post(path, json={"prompt": "plan", "phase": "plan"})
    events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["final"]
    models = {"plan_model": "gemma4:12b", "act_model": "ollama:custom"}
    assert client.patch(f"{prefix}/model-config", json=models).status_code == 200
    events = parse_events(client.post(path, json={"prompt": "direct", "phase": "act"}))
    assert [event["type"] for event in events] == ["final"]
    client.post(path, json={"prompt": "plan again", "phase": "plan"})

    def fail_unload(model):
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(coding, "unload_ollama_model", fail_unload)
    events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["tool_start", "tool_end", "error"]
    assert events[1]["payload"]["ok"] is False
    task = client.get("/api/coding/state").json()["workspaces"][workspace_id]["tasks"][task_id]
    assert task["pending_plan"] == "plan"
    assert calls == [("plan", "gemma4:12b"), ("act", "gemma4:12b"), ("act", "ollama:custom"), ("plan", "gemma4:12b")]


def test_same_model_alias_skips_unload_and_switch_log(client, tmp_path, monkeypatch, create_workspace, parse_events, caplog):
    _, workspace_id = create_workspace(client, tmp_path)
    prefix = f"/api/coding/workspaces/{workspace_id}"
    task_id = client.post(f"{prefix}/tasks", json={}).json()["id"]
    assert client.patch(f"{prefix}/model-config", json={"plan_model": "gemma4:12b", "act_model": "ollama:gemma4:12b"}).status_code == 200
    calls = []

    def fake_agent(messages, root_path, phase, manager, model, **kwargs):
        calls.append((phase, model))
        message = AIMessage(content="plan" if phase == "plan" else "done")
        yield {"type": "final", "content": message.content, "steps_log": [], "stopped": False, "message": message}

    monkeypatch.setattr(coding, "stream_coding_agent", fake_agent)
    monkeypatch.setattr(coding, "unload_ollama_model", lambda model: pytest.fail("same model must remain loaded"))
    path = f"{prefix}/tasks/{task_id}/run"
    assert parse_events(client.post(path, json={"prompt": "plan", "phase": "plan"}))[-1]["type"] == "final"
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        events = parse_events(client.post(path, json={"prompt": "approve", "phase": "act", "approve_plan": True}))
    assert [event["type"] for event in events] == ["final"]
    assert calls == [("plan", "gemma4:12b"), ("act", "ollama:gemma4:12b")]
    assert not any("[VRAM/LLM] switch:" in record.getMessage() for record in caplog.records)


def test_coding_cancel_closes_pending_tools_and_releases_runtime(client, tmp_path, monkeypatch, create_workspace, parse_events):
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


def test_cancel_endpoint_interrupts_inflight_run(client, tmp_path, monkeypatch, create_workspace, parse_events):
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


def test_coding_stream_error_and_unstarted_close(client, tmp_path, monkeypatch, create_workspace, parse_events):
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
