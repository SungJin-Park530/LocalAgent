from unittest.mock import MagicMock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, messages_from_dict

import coding_manager
from tools.coding_workspace import create_coding_write_tools
from views import coding


class SessionState(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


@pytest.fixture(autouse=True)
def isolate_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(coding_manager, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(coding, "list_installed_models", lambda: [])


def make_streamlit():
    streamlit = MagicMock()
    streamlit.session_state = SessionState()
    streamlit.text_input.return_value = ""
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: options[index]
    streamlit.radio.side_effect = lambda label, options, index=0, **kwargs: options[index]
    streamlit.button.return_value = False
    streamlit.chat_input.return_value = None
    return streamlit


def active_task():
    state = coding_manager.load_coding_state()
    workspace = state["workspaces"][state["active_workspace_id"]]
    return workspace["tasks"][workspace["active_task_id"]]


def restored_messages(task):
    return messages_from_dict([item["message"] for item in task["messages"]])


def test_plan_approval_and_restart_restore(tmp_path, monkeypatch):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    coding_manager.create_task(workspace["id"])
    streamlit = make_streamlit()
    streamlit.chat_input.return_value = "코드를 변경해줘"
    monkeypatch.setattr(coding, "st", streamlit)
    calls = []

    def run(messages, root, phase, manager, profile, **kwargs):
        calls.append((phase, list(messages), root))
        assert active_task()["messages"][-1]["role"] == "user"
        yield {"type": "message", "message": AIMessage(content="승인할 계획" if phase == "plan" else "수정 완료")}
        yield {"type": "final", "content": "완료", "steps_log": [], "stopped": False}

    monkeypatch.setattr(coding, "stream_coding_agent", run)
    coding.render_coding_page()
    assert active_task()["pending_plan"] == "승인할 계획"
    assert active_task()["title"] == "코드를 변경해줘"
    streamlit = make_streamlit()
    monkeypatch.setattr(coding, "st", streamlit)
    streamlit.button.side_effect = lambda label, **kwargs: label.startswith("✅")
    coding.render_coding_page()
    assert calls[1][0] == "act"
    assert any(isinstance(message, AIMessage) and message.content == "승인할 계획" for message in calls[1][1])
    assert isinstance(calls[1][1][-1], HumanMessage) and "승인" in calls[1][1][-1].content
    assert active_task()["pending_plan"] is None
    assert restored_messages(active_task())[-1].content == "수정 완료"


def test_task_switch_restores_settings_and_messages(tmp_path, monkeypatch):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    first_id = workspace["active_task_id"]
    coding_manager.update_task_state(workspace["id"], first_id, workflow_mode="auto_act")
    second = coding_manager.create_task(workspace["id"])
    coding_manager.update_task_state(workspace["id"], second["id"], pending_plan="다른 계획")
    streamlit = make_streamlit()
    monkeypatch.setattr(coding, "st", streamlit)
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: first_id if label == "작업 태스크" else options[index]
    coding.render_coding_page()
    assert coding_manager.load_coding_state()["workspaces"][workspace["id"]]["active_task_id"] == first_id
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: options[index]
    streamlit.chat_input.return_value = "즉시 수정"
    phases = []

    def run(messages, root, phase, manager, profile, **kwargs):
        phases.append(phase)
        yield {"type": "message", "message": AIMessage(content="완료")}
        yield {"type": "final", "content": "완료", "steps_log": [], "stopped": False}

    monkeypatch.setattr(coding, "stream_coding_agent", run)
    coding.render_coding_page()
    assert phases == ["act"]
    assert active_task()["messages"][0]["content"] == "즉시 수정"
    coding_manager.select_task(workspace["id"], second["id"])
    assert active_task()["pending_plan"] == "다른 계획"
    assert active_task()["messages"] == []


def test_interrupted_tool_calls_are_saved_and_closed(tmp_path, monkeypatch):
    coding_manager.add_or_select_workspace(str(tmp_path))
    streamlit = make_streamlit()
    streamlit.chat_input.return_value = "분석"
    monkeypatch.setattr(coding, "st", streamlit)

    def run(*args, **kwargs):
        yield {"type": "message", "message": AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "x.py"}, "id": "call1"}])}
        raise RuntimeError("모델 연결 오류")

    monkeypatch.setattr(coding, "stream_coding_agent", run)
    coding.render_coding_page()
    messages = restored_messages(active_task())
    assert isinstance(messages[-2], ToolMessage) and messages[-2].tool_call_id == "call1"
    assert messages[-3].tool_calls[0]["id"] == "call1"
    assert "모델 연결 오류" in messages[-1].content
    assert active_task()["pending_plan"] is None


def test_undo_and_clear(tmp_path, monkeypatch):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    coding_manager.update_task_state(workspace["id"], workspace["active_task_id"], pending_plan="계획")
    streamlit = make_streamlit()
    monkeypatch.setattr(coding, "st", streamlit)
    coding.render_coding_page()
    manager = streamlit.session_state.coding_snapshot_managers[str(tmp_path)]
    tools = {item.name: item for item in create_coding_write_tools(tmp_path, manager)}
    tools["create_or_overwrite_file"].invoke({"file_path": "new.py", "content": "pass\n"})
    streamlit.button.side_effect = lambda label, **kwargs: label.startswith("↩️")
    coding.render_coding_page()
    assert not (tmp_path / "new.py").exists()
    streamlit.button.side_effect = lambda label, **kwargs: label == "대화 초기화"
    coding.render_coding_page()
    assert active_task()["pending_plan"] is None
    assert active_task()["messages"] == []


def test_project_switch_and_settings_are_persisted(tmp_path, monkeypatch):
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    first_root.mkdir()
    second_root.mkdir()
    first = coding_manager.add_or_select_workspace(str(first_root))
    second = coding_manager.add_or_select_workspace(str(second_root))
    streamlit = make_streamlit()
    monkeypatch.setattr(coding, "st", streamlit)
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: first["id"] if label == "프로젝트" else options[index]
    coding.render_coding_page()
    assert coding_manager.load_coding_state()["active_workspace_id"] == first["id"]
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: options[-1] if label == "코딩 모델" else options[index]
    streamlit.radio.side_effect = lambda label, options, index=0, **kwargs: "auto_act"
    coding.render_coding_page()
    assert active_task()["workflow_mode"] == "auto_act"
    assert active_task()["selected_model"] == f"coder:{list(coding.CODING_MODEL_CANDIDATES)[-1]}"
    assert str(first_root) in streamlit.session_state.coding_snapshot_managers
    coding_manager.select_workspace(second["id"])
    assert active_task()["workflow_mode"] == "plan_act"


def test_pins_are_added_removed_and_reject_escape(tmp_path, monkeypatch):
    coding_manager.add_or_select_workspace(str(tmp_path))
    (tmp_path / "sample.py").write_text("pass\n", encoding="utf-8")
    streamlit = make_streamlit()
    monkeypatch.setattr(coding, "st", streamlit)
    streamlit.text_input.side_effect = lambda label, **kwargs: "sample.py" if "상대 경로" in label else ""
    streamlit.button.side_effect = lambda label, **kwargs: label == "파일 고정"
    coding.render_coding_page()
    assert active_task()["pinned_files"] == ["sample.py"]
    streamlit.button.side_effect = lambda label, **kwargs: label.startswith("고정 해제:")
    coding.render_coding_page()
    assert active_task()["pinned_files"] == []
    streamlit.text_input.side_effect = lambda label, **kwargs: "../outside.py" if "상대 경로" in label else ""
    streamlit.button.side_effect = lambda label, **kwargs: label == "파일 고정"
    coding.render_coding_page()
    assert active_task()["pinned_files"] == []
    streamlit.error.assert_called_once()


def test_installed_model_selection_survives_unavailable_server(tmp_path, monkeypatch):
    coding_manager.add_or_select_workspace(str(tmp_path))
    streamlit = make_streamlit()
    monkeypatch.setattr(coding, "st", streamlit)
    monkeypatch.setattr(coding, "list_installed_models", lambda: ["local:latest"])
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: "ollama:local:latest" if label == "코딩 모델" else options[index]
    coding.render_coding_page()
    assert active_task()["selected_model"] == "ollama:local:latest"
    monkeypatch.setattr(coding, "list_installed_models", lambda: [])
    streamlit.selectbox.side_effect = lambda label, options, index=0, **kwargs: options[index]
    coding.render_coding_page()
    assert active_task()["selected_model"] == "ollama:local:latest"


def test_ollama_model_query_and_failure(monkeypatch):
    from ollama import ListResponse

    client = MagicMock()
    client.list.return_value = ListResponse(models=[ListResponse.Model(model="local:latest")])
    monkeypatch.setattr(coding.ollama, "Client", lambda **kwargs: client)
    assert coding._query_installed_models() == ["local:latest"]
    client.list.side_effect = ConnectionError("offline")
    assert coding._query_installed_models() == []


def test_verification_is_persisted_and_rendered(tmp_path, monkeypatch):
    coding_manager.add_or_select_workspace(str(tmp_path))
    streamlit = make_streamlit()
    streamlit.chat_input.return_value = "수정"
    monkeypatch.setattr(coding, "st", streamlit)

    def run(*args, **kwargs):
        yield {"type": "final", "message": AIMessage(content="완료"), "steps_log": [], "stopped": False,
               "verification": "✅ 문법 검증 통과: sample.py"}

    monkeypatch.setattr(coding, "stream_coding_agent", run)
    coding.render_coding_page()
    assert restored_messages(active_task())[-1].response_metadata["verification"] == "✅ 문법 검증 통과: sample.py"
    streamlit.chat_input.return_value = None
    coding.render_coding_page()
    streamlit.markdown.assert_any_call("✅ 문법 검증 통과: sample.py")


def test_steps_are_saved_and_rendered_collapsed(tmp_path, monkeypatch):
    coding_manager.add_or_select_workspace(str(tmp_path))
    streamlit = make_streamlit()
    streamlit.chat_input.return_value = "분석"
    monkeypatch.setattr(coding, "st", streamlit)
    step = {"step": 1, "tool": "read_file_lines", "detail": "x.py (1~200행)", "ok": True, "summary": "내용"}

    def run(*args, **kwargs):
        yield {"type": "tool_start", "step": 1, "tool": step["tool"], "detail": step["detail"]}
        yield {"type": "tool_end", "step": 1, "tool": step["tool"], "ok": True, "summary": "내용"}
        yield {"type": "message", "message": AIMessage(content="완료")}
        yield {"type": "final", "content": "완료", "steps_log": [step], "stopped": False}

    monkeypatch.setattr(coding, "stream_coding_agent", run)
    coding.render_coding_page()
    assert active_task()["messages"][-1]["steps_log"] == [step]
    streamlit.status.return_value.__enter__.return_value.update.assert_called_with(label="✅ 작업 완료 (1단계 실행)", state="complete", expanded=False)
    streamlit.chat_input.return_value = None
    coding.render_coding_page()
    assert any(call.kwargs.get("expanded") is False and "작업 단계" in call.args[0] for call in streamlit.status.call_args_list)


def test_real_engine_stream_persists_tool_messages_and_steps(tmp_path, monkeypatch):
    from coding_engine import stream_coding_agent

    (tmp_path / "sample.py").write_text("pass\n", encoding="utf-8")
    coding_manager.add_or_select_workspace(str(tmp_path))
    streamlit = make_streamlit()
    streamlit.chat_input.return_value = "파일을 분석해줘"
    monkeypatch.setattr(coding, "st", streamlit)

    class Model:
        def __init__(self):
            self.responses = iter([
                AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "sample.py"}, "id": "call1"}]),
                AIMessage(content="분석 계획"),
            ])

        def bind_tools(self, tools):
            return self

        def invoke(self, messages):
            return next(self.responses)

    monkeypatch.setattr(coding, "stream_coding_agent", lambda *args, **kwargs: stream_coding_agent(*args, model=Model(), **kwargs))
    coding.render_coding_page()
    task = active_task()
    messages = restored_messages(task)
    assert messages[1].tool_calls[0]["id"] == "call1"
    assert isinstance(messages[2], ToolMessage) and messages[2].tool_call_id == "call1"
    assert task["pending_plan"] == "분석 계획"
    assert task["messages"][-1]["steps_log"][0]["ok"] is True


def test_rerun_interrupt_preserves_steps_and_closes_calls(tmp_path, monkeypatch):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    streamlit = make_streamlit()
    streamlit.chat_input.return_value = "수정"
    monkeypatch.setattr(coding, "st", streamlit)

    class RerunSignal(BaseException):
        pass

    def run(messages, root, phase, manager, profile, **kwargs):
        manager.begin_turn()
        tools = {item.name: item for item in create_coding_write_tools(tmp_path, manager)}
        tools["create_or_overwrite_file"].invoke({"file_path": "changed.py", "content": "pass\n"})
        yield {"type": "message", "message": AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "changed.py"}, "id": "call1"}])}
        yield {"type": "tool_start", "step": 1, "tool": "read_file_lines", "detail": "changed.py"}
        raise RerunSignal()

    monkeypatch.setattr(coding, "stream_coding_agent", run)
    with pytest.raises(RerunSignal):
        coding.render_coding_page()
    assert streamlit.session_state["coding_running_context"]["workspace_id"] == workspace["id"]
    streamlit.chat_input.return_value = None
    coding.render_coding_page()
    task = active_task()
    messages = restored_messages(task)
    assert isinstance(messages[-2], ToolMessage) and messages[-2].tool_call_id == "call1"
    assert messages[-1].content == coding.INTERRUPT_MESSAGE
    assert task["messages"][-1]["steps_log"][0]["tool"] == "read_file_lines"
    assert task["messages"][-1]["steps_log"][0]["ok"] is None
    assert "coding_running_context" not in streamlit.session_state
    streamlit.warning.assert_called_once_with(coding.INTERRUPT_WARNING)
    coding.render_coding_page()
    assert sum(message.content == coding.INTERRUPT_MESSAGE for message in restored_messages(active_task())) == 1


def test_interrupt_after_model_response_is_checked_before_completion(tmp_path, monkeypatch):
    coding_manager.add_or_select_workspace(str(tmp_path))
    streamlit = make_streamlit()
    streamlit.chat_input.return_value = "분석"
    monkeypatch.setattr(coding, "st", streamlit)

    class RerunSignal(BaseException):
        pass

    def run(*args, **kwargs):
        yield {"type": "final", "content": "계획", "message": AIMessage(content="계획"), "steps_log": [], "stopped": False}

    monkeypatch.setattr(coding, "stream_coding_agent", run)
    streamlit.empty.side_effect = RerunSignal
    with pytest.raises(RerunSignal):
        coding.render_coding_page()
    streamlit.empty.side_effect = None
    streamlit.chat_input.return_value = None
    coding.render_coding_page()
    task = active_task()
    assert task["pending_plan"] is None
    assert restored_messages(task)[-1].content == coding.INTERRUPT_MESSAGE