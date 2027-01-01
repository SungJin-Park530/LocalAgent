from langchain_core.messages import AIMessageChunk

import engine
import room_manager
from backend.state_store import StateStore


def test_workspace_tools_are_isolated_and_reject_stale_replacements(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"one": {"messages": []}, "two": {"messages": []}}})
    monkeypatch.setattr(room_manager, "ROOM_STATE_PATH", str(store.db_path))
    versions = {"memory": 0, "document": 0}
    tools = {item.name: item for item in engine.workspace_tools("one", versions)}
    assert set(tools) == {"update_memory", "append_memory", "update_document", "append_document"}
    tools["update_memory"].invoke({"content": "기억"})
    tools["append_memory"].invoke({"text": " 추가"})
    tools["update_document"].invoke({"content": "문서"})
    tools["append_document"].invoke({"text": " 추가"})
    assert store.get_room_workspace("one")["memory"]["content"] == "기억 추가"
    assert store.get_room_workspace("one")["document"]["content"] == "문서 추가"
    assert store.get_room_workspace("two")["memory"]["content"] == ""
    store.write_room_workspace("one", "memory", "사용자 수정", "user")
    import pytest
    from langchain_core.tools import ToolException
    with pytest.raises(ToolException):
        tools["update_memory"].invoke({"content": "낡은 내용"})
    assert store.get_room_workspace("one")["memory"]["content"] == "사용자 수정"


def test_graph_workspace_tools_and_text_stream(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"room": {"messages": []}}})
    monkeypatch.setattr(room_manager, "ROOM_STATE_PATH", str(store.db_path))
    monkeypatch.setattr(engine, "CHECKPOINT_DB_PATH", str(tmp_path / "checkpoint.db"))
    monkeypatch.setattr(engine, "MODEL_PROFILES", {"test": {"name": "test", "options": {"num_ctx": 16384, "num_predict": 2048}}})
    monkeypatch.setattr(engine, "DEFAULT_PROFILE", "test")
    monkeypatch.setattr(engine, "assemble_system_prompt", lambda *args, **kwargs: "system")
    seen = []

    class Model:
        def __init__(self, **kwargs):
            self.model, self.num_ctx, self.num_predict = kwargs["model"], kwargs["num_ctx"], kwargs["num_predict"]

        def bind_tools(self, tools):
            assert {item.name for item in tools} == {"update_memory", "append_memory", "update_document", "append_document"}
            return self

        def stream(self, messages):
            seen.append(messages)
            if len(seen) == 1:
                yield AIMessageChunk(content="", tool_calls=[{"name": "update_memory", "args": {"content": "새 기억"}, "id": "call-1"}])
            else:
                yield AIMessageChunk(content="완료", response_metadata={"done_reason": "stop"})

    monkeypatch.setattr(engine, "ChatOllama", Model)
    events = list(engine.run_agent_engine("기억해", None, ["web", "files"], "test", {"room_id": "thread"}, workspace_room_id="room"))
    assert any(event.get("type") == "workspace_updated" and event["memory_updated"] and not event["document_updated"] for event in events)
    assert any(event.get("type") == "text" and event["content"] == "완료" for event in events)
    assert store.get_room_workspace("room")["memory"]["content"] == "새 기억"
    assert store.get_room_workspace("room")["memory"]["updated_by"] == "agent"
    assert "새 기억" in seen[-1][0].content
    plain_events = list(engine.run_agent_engine("그냥 대화", None, [], "test", {"room_id": "thread"}, workspace_room_id="room"))
    assert any(event.get("type") == "text" and event["content"] == "완료" for event in plain_events)
    assert not any(event.get("type") in {"tool_start", "workspace_updated"} for event in plain_events)


def test_stale_agent_update_does_not_signal_success(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"room": {"messages": []}}})
    monkeypatch.setattr(room_manager, "ROOM_STATE_PATH", str(store.db_path))
    monkeypatch.setattr(engine, "CHECKPOINT_DB_PATH", str(tmp_path / "checkpoint.db"))
    monkeypatch.setattr(engine, "MODEL_PROFILES", {"test": {"name": "test", "options": {"num_ctx": 16384, "num_predict": 2048}}})
    monkeypatch.setattr(engine, "DEFAULT_PROFILE", "test")
    monkeypatch.setattr(engine, "assemble_system_prompt", lambda *args, **kwargs: "system")
    calls = []

    class Model:
        def __init__(self, **kwargs):
            self.model, self.num_ctx, self.num_predict = kwargs["model"], kwargs["num_ctx"], kwargs["num_predict"]

        def bind_tools(self, tools):
            return self

        def stream(self, messages):
            calls.append(messages)
            if len(calls) == 1:
                store.write_room_workspace("room", "memory", "사용자 수정", "user")
                yield AIMessageChunk(content="", tool_calls=[{"name": "update_memory", "args": {"content": "오래된 수정"}, "id": "call-1"}])
            else:
                yield AIMessageChunk(content="충돌", response_metadata={"done_reason": "stop"})

    monkeypatch.setattr(engine, "ChatOllama", Model)
    events = list(engine.run_agent_engine("기억해", None, [], "test", {"room_id": "thread"}, workspace_room_id="room"))
    assert not any(event.get("type") == "workspace_updated" for event in events)
    assert any(event.get("type") == "text" and event["content"] == "충돌" for event in events)
    assert store.get_room_workspace("room")["memory"]["content"] == "사용자 수정"