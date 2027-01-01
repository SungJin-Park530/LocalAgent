from langchain_core.messages import AIMessageChunk
import pytest

import engine
import room_manager
from backend.state_store import StateStore


@pytest.mark.parametrize(("text", "intent"), [
    ("설정 기억해줘", "append_memory"),
    ("규칙 저장", "append_memory"),
    ("메모해둬", "append_memory"),
    ("기억을 수정해줘", "update_memory"),
    ("콘티 수정해줘", "update_document"),
    ("초안에 추가해줘", "append_document"),
    ("문서에 이어서 써줘", "append_document"),
    ("이 아이디어를 기억해줘?", "append_memory"),
    ("문서로 정리해줘", "update_document"),
    ("문서에 저장하지 말고 아이디어만 내줘", "chat"),
    ("이 설정은 기억해 두지 마", "chat"),
    ("콘티를 수정하면 어떨까?", "chat"),
    ("이 설정 기억해?", "chat"),
    ("규칙을 기억하고 있어?", "chat"),
    ("문서에 뭘 추가할까요?", "chat"),
    ("콘티 아이디어를 생각해보자", "chat"),
    ("파일을 검색해줘", "chat"),
])
def test_workspace_intent(text, intent):
    assert engine.workspace_intent(text) == intent


@pytest.mark.parametrize(("utterance", "tool_name", "arguments", "kind", "expected"), [
    ("규칙 기억해줘", "append_memory", {"text": "추가"}, "memory", "기존추가"),
    ("기억을 수정해줘", "update_memory", {"content": "수정"}, "memory", "수정"),
    ("초안에 추가해줘", "append_document", {"text": "추가"}, "document", "기존추가"),
    ("콘티 수정해줘", "update_document", {"content": "수정"}, "document", "수정"),
])
def test_intent_binds_and_executes_workspace_tool(tmp_path, monkeypatch, utterance, tool_name, arguments, kind, expected):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"room": {"messages": []}}})
    store.write_room_workspace("room", kind, "기존", "user")
    monkeypatch.setattr(room_manager, "ROOM_STATE_PATH", str(store.db_path))
    monkeypatch.setattr(engine, "CHECKPOINT_DB_PATH", str(tmp_path / "checkpoint.db"))
    monkeypatch.setattr(engine, "MODEL_PROFILES", {"test": {"name": "test", "options": {"num_ctx": 16384, "num_predict": 2048}}})
    monkeypatch.setattr(engine, "DEFAULT_PROFILE", "test")
    monkeypatch.setattr(engine, "assemble_system_prompt", lambda *args, **kwargs: "system")
    bound, calls = [], []

    class Model:
        def __init__(self, **kwargs):
            self.model, self.num_ctx, self.num_predict = kwargs["model"], kwargs["num_ctx"], kwargs["num_predict"]

        def bind_tools(self, tools):
            bound.append([tool.name for tool in tools])
            return self

        def stream(self, messages):
            calls.append(messages)
            if len(calls) == 1:
                yield AIMessageChunk(content="", tool_calls=[{"name": tool_name, "args": arguments, "id": "call-1"}])
            else:
                yield AIMessageChunk(content="완료", response_metadata={"done_reason": "stop"})

    monkeypatch.setattr(engine, "ChatOllama", Model)
    events = list(engine.run_agent_engine(utterance, None, [], "test", {"room_id": "thread"}, workspace_room_id="room"))
    assert bound == [[tool_name]]
    assert any(event.get("type") == "workspace_updated" for event in events)
    workspace = store.get_room_workspace("room")
    assert workspace[kind]["content"] == expected
    if kind == "document":
        assert workspace[kind]["previous_content"] == "기존"


def test_chat_question_never_binds_tools(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"room": {"messages": []}}})
    monkeypatch.setattr(room_manager, "ROOM_STATE_PATH", str(store.db_path))
    monkeypatch.setattr(engine, "CHECKPOINT_DB_PATH", str(tmp_path / "checkpoint.db"))
    monkeypatch.setattr(engine, "assemble_system_prompt", lambda *args, **kwargs: "system")
    class Model:
        def __init__(self, **kwargs):
            self.model, self.num_ctx, self.num_predict = kwargs["model"], kwargs["num_ctx"], kwargs["num_predict"]
        def bind_tools(self, tools):
            raise AssertionError("일반 대화에서 도구 바인딩 금지")
        def stream(self, messages):
            yield AIMessageChunk(content="함께 생각해봐요", response_metadata={"done_reason": "stop"})
    monkeypatch.setattr(engine, "ChatOllama", Model)
    events = list(engine.run_agent_engine("콘티 아이디어를 생각해보자", None, [], room_context={"room_id": "thread"}, workspace_room_id="room"))
    assert any(event.get("content") == "함께 생각해봐요" for event in events)
    assert store.get_room_workspace("room")["document"]["content"] == ""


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
            assert {item.name for item in tools} == {"update_memory"}
            return self

        def stream(self, messages):
            seen.append(messages)
            if len(seen) == 1:
                yield AIMessageChunk(content="", tool_calls=[{"name": "update_memory", "args": {"content": "새 기억"}, "id": "call-1"}])
            else:
                yield AIMessageChunk(content="완료", response_metadata={"done_reason": "stop"})

    monkeypatch.setattr(engine, "ChatOllama", Model)
    events = list(engine.run_agent_engine("기억을 수정해", None, ["web", "files"], "test", {"room_id": "thread"}, workspace_room_id="room"))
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
    events = list(engine.run_agent_engine("기억을 수정해", None, [], "test", {"room_id": "thread"}, workspace_room_id="room"))
    assert not any(event.get("type") == "workspace_updated" for event in events)
    assert any(event.get("type") == "text" and event["content"] == "충돌" for event in events)
    assert store.get_room_workspace("room")["memory"]["content"] == "사용자 수정"