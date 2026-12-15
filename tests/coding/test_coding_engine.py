def test_warmup_uses_resolved_ollama_model(monkeypatch):
    import ollama
    from coding_engine import warmup_coding_model

    calls = []

    class FakeClient:
        def generate(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(ollama, "Client", FakeClient)
    warmup_coding_model("ollama:example:latest")
    assert calls == [{"model": "example:latest", "prompt": "", "stream": False}]
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
import pytest

from coding_engine import _compact_coding_messages, run_coding_agent, stream_coding_agent
from tools.coding_workspace import WorkspaceSnapshotManager, verify_modified_files


class FakeModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.bound_names = []
        self.inputs = []

    def bind_tools(self, tools):
        self.bound_names = [item.name for item in tools]
        return self

    def invoke(self, messages):
        self.inputs.append(messages)
        return next(self.responses)


def test_unread_existing_file_write_is_blocked(tmp_path):
    path = tmp_path / "existing.txt"
    path.write_text("original", encoding="utf-8")
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "create_or_overwrite_file", "args": {
            "file_path": "existing.txt", "content": "changed", "allow_overwrite": True,
        }, "id": "write"}]),
        AIMessage(content="stop"), AIMessage(content="stop"), AIMessage(content="stop"),
    ])
    events = list(run_coding_agent([HumanMessage(content="수정")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    result = next(event["message"] for event in events if isinstance(event.get("message"), ToolMessage))
    assert result.status == "error"
    assert "기존 파일을 수정하거나 덮어쓰기 전에 먼저 read_file_lines로 현재 파일 전체 내용을 확인하세요." in result.content
    assert path.read_text(encoding="utf-8") == "original"


@pytest.mark.parametrize("name,args", [
    ("replace_in_file", {"old_block": "original", "new_block": "changed"}),
    ("create_or_overwrite_file", {"content": "changed", "allow_overwrite": True}),
])
def test_existing_file_requires_read_and_succeeds_after_read(tmp_path, name, args):
    path = tmp_path / "existing.txt"
    path.write_text("original", encoding="utf-8")
    def call(tool, arguments, call_id):
        return AIMessage(content="", tool_calls=[{"name": tool, "args": arguments, "id": call_id}])
    model = FakeModel([
        call(name, {"file_path": "existing.txt", **args}, "blocked"),
        call("read_file_lines", {"file_path": "existing.txt"}, "read"),
        call(name, {"file_path": "existing.txt", **args}, "write"),
        AIMessage(content="done"),
    ])
    events = list(run_coding_agent([HumanMessage(content="수정")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    results = [event["message"] for event in events if isinstance(event.get("message"), ToolMessage)]
    assert [result.status for result in results] == ["error", "success", "success"]
    assert "기존 파일을 수정하거나 덮어쓰기 전에 먼저 read_file_lines" in results[0].content
    assert path.read_text(encoding="utf-8") == "changed"


def test_plan_read_context_is_carried_to_act_after_compaction(tmp_path):
    path = tmp_path / "existing.txt"
    path.write_text("original " + "x" * 600, encoding="utf-8")
    manager = WorkspaceSnapshotManager(tmp_path)
    plan = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "existing.txt"}, "id": "read"}]),
        AIMessage(content="plan"),
    ])
    history = [HumanMessage(content="plan")]
    history.extend(event["message"] for event in run_coding_agent(history, tmp_path, "plan", manager, model=plan) if event["type"] == "message")
    history.extend(HumanMessage(content=f"additional {index}") for index in range(7))
    act = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "replace_in_file", "args": {
            "file_path": "existing.txt", "old_block": "original", "new_block": "updated"}, "id": "write"}]),
        AIMessage(content="done"),
    ])
    events = list(run_coding_agent(history, tmp_path, "act", manager, model=act))
    assert "original " + "x" * 600 in act.inputs[0][0].content
    assert next(event["message"] for event in events if isinstance(event.get("message"), ToolMessage)).status == "success"
    assert path.read_text(encoding="utf-8").startswith("updated ")


def test_previous_run_read_does_not_authorize_new_act(tmp_path):
    path = tmp_path / "existing.txt"
    path.write_text("original", encoding="utf-8")
    history = [
        HumanMessage(content="old plan", additional_kwargs={"coding_phase": "plan"}),
        AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "existing.txt"}, "id": "old"}]),
        ToolMessage(content="Showing lines 1-1 of 1\n1 | original", name="read_file_lines", tool_call_id="old"),
        HumanMessage(content="new act", additional_kwargs={"coding_phase": "act", "approve_plan": False}),
    ]
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "replace_in_file", "args": {
            "file_path": "existing.txt", "old_block": "original", "new_block": "updated"}, "id": "write"}]),
        AIMessage(content="stop"), AIMessage(content="stop"), AIMessage(content="stop"),
    ])
    events = list(run_coding_agent(history, tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert next(event["message"] for event in events if isinstance(event.get("message"), ToolMessage)).status == "error"
    assert path.read_text(encoding="utf-8") == "original"
    assert "(이전 읽기 결과, 변경 가능)" not in model.inputs[0][0].content


def test_failed_read_does_not_authorize_write(tmp_path):
    path = tmp_path / "existing.txt"
    path.write_text("original", encoding="utf-8")
    history = [HumanMessage(content="plan"),
        AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "existing.txt"}, "id": "read"}]),
        ToolMessage(content="[Error] failed", status="error", name="read_file_lines", tool_call_id="read")]
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "replace_in_file", "args": {
            "file_path": "existing.txt", "old_block": "original", "new_block": "changed"}, "id": "write"}]),
        AIMessage(content="stop"), AIMessage(content="stop"), AIMessage(content="stop"),
    ])
    events = list(run_coding_agent(history, tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert next(event["message"] for event in events if isinstance(event.get("message"), ToolMessage)).status == "error"
    assert path.read_text(encoding="utf-8") == "original"


def test_stream_reports_tool_events_and_final(tmp_path):
    (tmp_path / "target.py").write_text("pass\n", encoding="utf-8")
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "target.py", "start_line": 1, "end_line": 20}, "id": "call1"}]),
        AIMessage(content="완료"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="읽기")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    steps = events
    assert [event["type"] for event in steps] == ["tool_start", "tool_end", "final"]
    assert steps[0]["detail"] == "target.py (1~20행)"
    assert steps[1]["ok"] is True
    assert steps[2]["content"] == "완료"
    assert steps[2]["steps_log"][0]["tool"] == "read_file_lines"
    assert steps[2]["steps_log"][0]["ok"] is True


def test_stream_reports_failed_tool(tmp_path):
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "missing.py"}, "id": "call1"}]),
        AIMessage(content="실패"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="읽기")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    assert next(event for event in events if event["type"] == "tool_end")["ok"] is False
    assert events[-1]["steps_log"][0]["ok"] is False


def test_stream_yields_between_tools_in_same_batch(tmp_path):
    (tmp_path / "source.py").write_text("pass\n", encoding="utf-8")
    model = FakeModel([
        AIMessage(content="", tool_calls=[
            {"name": "read_file_lines", "args": {"file_path": "source.py"}, "id": "read"},
            {"name": "create_or_overwrite_file", "args": {"file_path": "new.py", "content": "pass\n"}, "id": "write"},
        ]),
        AIMessage(content="완료"),
    ])
    stream = stream_coding_agent([HumanMessage(content="작업")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model)
    for event in stream:
        if event["type"] == "tool_end" and event["step"] == 1:
            break
    assert not (tmp_path / "new.py").exists()
    remaining = list(stream)
    assert (tmp_path / "new.py").exists()
    assert [step["ok"] for step in remaining[-1]["steps_log"]] == [True, True]


def test_pinned_context_is_refreshed_after_write(tmp_path):
    path = tmp_path / "sample.py"
    path.write_text("value = 1\n", encoding="utf-8")
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "replace_in_file", "args": {"file_path": "sample.py", "old_block": "value = 1", "new_block": "value = 2"}, "id": "call1"}]),
        AIMessage(content="완료"),
    ])
    list(stream_coding_agent([HumanMessage(content="수정")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model, pinned_files=["sample.py"]))
    assert "[고정된 핵심 파일 컨텍스트]" in model.inputs[0][0].content
    assert "value = 1" in model.inputs[0][0].content
    assert "value = 2" in model.inputs[1][0].content


def test_pinned_context_rejects_escape_and_assets(tmp_path):
    (tmp_path / "image.png").write_bytes(b"secret")
    model = FakeModel([AIMessage(content="완료")])
    list(stream_coding_agent([HumanMessage(content="분석")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model, pinned_files=["../outside", "image.png"]))
    assert "secret" not in model.inputs[0][0].content
    assert "읽을 수 없음" in model.inputs[0][0].content


def test_verification_reports_changes_and_syntax_errors(tmp_path):
    manager = WorkspaceSnapshotManager(tmp_path)
    valid = tmp_path / "valid.py"
    valid.write_text("value = 1\n", encoding="utf-8")
    manager.capture_before_write(valid)
    valid.write_text("value = 2\n", encoding="utf-8")
    manager.capture_before_write("bad.py")
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    manager.capture_before_write("note.txt")
    (tmp_path / "note.txt").write_text("hello", encoding="utf-8")
    modified = manager.get_modified_files()
    assert modified == ["valid.py", "bad.py", "note.txt"]
    result = verify_modified_files(tmp_path, modified)
    assert "✅ 문법 검증 통과: valid.py" in result
    assert "⚠️ 주의 필요: bad.py" in result
    assert "note.txt: 문법 검사 대상 아님" in result
    valid.write_text("value = 1\n", encoding="utf-8")
    assert "valid.py" not in manager.get_modified_files()


def test_act_final_includes_verification(tmp_path):
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "create_or_overwrite_file", "args": {"file_path": "new.py", "content": "pass\n"}, "id": "call1"}]),
        AIMessage(content="완료"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="작성")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert "✅ 문법 검증 통과: new.py" in events[-1]["verification"]


def test_act_retries_text_only_response_then_writes(tmp_path):
    model = FakeModel([
        AIMessage(content="작업 완료"),
        AIMessage(content="", tool_calls=[{"name": "create_or_overwrite_file", "args": {"file_path": "new.py", "content": "pass\n"}, "id": "write"}]),
        AIMessage(content="실제 작성 완료"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="작성")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 3
    assert "아직 실제 파일이 생성되거나 수정되지 않았습니다" in model.inputs[1][-1].content
    assert (tmp_path / "new.py").read_text(encoding="utf-8") == "pass\n"
    assert events[-1]["content"] == "실제 작성 완료"
    assert events[-1]["steps_log"][0]["ok"] is True


def test_act_warns_after_two_zero_write_retries(tmp_path):
    model = FakeModel([AIMessage(content="완료"), AIMessage(content="수정 완료"), AIMessage(content="끝")])
    events = list(stream_coding_agent([HumanMessage(content="작성")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 3
    assert events[-1]["content"] == "[⚠️ 주의: 이번 실행에서 실제로 생성되거나 수정된 파일이 없습니다.]\n\n끝"
    assert events[-1]["message"].content == events[-1]["content"]


def test_act_noop_write_does_not_bypass_guard(tmp_path):
    (tmp_path / "same.py").write_text("pass\n", encoding="utf-8")
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "replace_in_file", "args": {"file_path": "same.py", "old_block": "pass", "new_block": "pass"}, "id": "write"}]),
        AIMessage(content="완료"), AIMessage(content="완료"), AIMessage(content="완료"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="수정")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 4
    assert events[-1]["content"].startswith("[⚠️ 주의:")


def test_act_failed_write_does_not_bypass_guard(tmp_path):
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "replace_in_file", "args": {"file_path": "missing.py", "old_block": "old", "new_block": "new"}, "id": "write"}]),
        AIMessage(content="완료"), AIMessage(content="완료"), AIMessage(content="완료"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="수정")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert events[-1]["steps_log"][0]["ok"] is False
    assert len(model.inputs) == 4
    assert events[-1]["content"].startswith("[⚠️ 주의:")


def test_act_retry_limit_is_shared_across_read_tool_calls(tmp_path):
    (tmp_path / "existing.py").write_text("pass\n", encoding="utf-8")
    model = FakeModel([
        AIMessage(content="완료"),
        AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "existing.py"}, "id": "read"}]),
        AIMessage(content="완료"), AIMessage(content="끝"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="수정")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 4
    assert events[-1]["content"].startswith("[⚠️ 주의:")


def test_coding_and_local_model_presets(monkeypatch):
    import coding_engine

    calls = []
    monkeypatch.setattr(coding_engine, "ChatOllama", lambda **kwargs: calls.append(kwargs))
    coding_engine._make_model("coder:qwen2.5-coder:14b")
    coding_engine._make_model("ollama:installed-model:latest")
    assert calls[0]["model"] == "qwen2.5-coder:14b" and calls[0]["temperature"] == 0.1
    assert calls[1]["model"] == "installed-model:latest" and calls[1]["temperature"] == 0.1


def test_plan_binds_only_read_tools(tmp_path):
    model = FakeModel([AIMessage(content="계획입니다")])
    events = list(run_coding_agent([HumanMessage(content="분석")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    assert set(model.bound_names) == {"list_project_tree", "get_repo_map", "read_file_lines", "search_in_project"}
    assert events[-1] == {"type": "done", "phase": "plan", "stopped": False}


def test_compacts_only_old_long_read_results_without_mutation():
    old = ToolMessage(content="x" * 600, name="read_file_lines", tool_call_id="old")
    write = ToolMessage(content="y" * 600, name="replace_in_file", tool_call_id="write")
    recent = ToolMessage(content="z" * 600, name="search_in_project", tool_call_id="recent")
    messages = [old, write, HumanMessage(content="hello"), recent]
    result = _compact_coding_messages(messages, recent_window=1)
    assert "이전 탐색 결과 압축됨: read_file_lines" in result[0].content
    assert result[0].tool_call_id == "old" and old.content == "x" * 600
    assert result[1] is write and result[3] is recent


def test_breaker_stops_after_three_consecutive_failures(tmp_path):
    responses = [AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": f"missing{index}.py"}, "id": f"call{index}"}]) for index in range(3)]
    model = FakeModel(responses)
    events = list(run_coding_agent([HumanMessage(content="찾아줘")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 3
    assert events[-1]["stopped"] is True
    summary = events[-2]["message"].content
    assert "연속 3회 실패" in summary and "missing0.py" in summary and "missing2.py" in summary


def test_plan_rejects_write_tool_even_if_model_calls_it(tmp_path):
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "create_or_overwrite_file", "args": {"file_path": "bad.py", "content": "pass"}, "id": "call1"}]),
        AIMessage(content="중단합니다"),
    ])
    events = list(run_coding_agent([HumanMessage(content="계획")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    assert not (tmp_path / "bad.py").exists()
    assert any("허용되지 않은 도구" in str(event.get("message", "")) for event in events)


def test_act_removes_blocked_plan_write_but_keeps_other_tool_calls(tmp_path):
    plan_call = AIMessage(content="", tool_calls=[
        {"name": "create_or_overwrite_file", "args": {"file_path": "bad.py", "content": "pass"}, "id": "blocked"},
        {"name": "read_file_lines", "args": {"file_path": "existing.py"}, "id": "read"},
    ])
    blocked = ToolMessage(content="[Error] PermissionError: 현재 단계에서 허용되지 않은 도구: create_or_overwrite_file", name="create_or_overwrite_file", tool_call_id="blocked", status="error")
    read = ToolMessage(content="기존 내용", name="read_file_lines", tool_call_id="read")
    messages = [HumanMessage(content="계획"), plan_call, blocked, read, AIMessage(content="승인할 계획"), HumanMessage(content="계획 승인")]
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "create_or_overwrite_file", "args": {"file_path": "new.py", "content": "pass\n"}, "id": "write"}]),
        AIMessage(content="완료"),
    ])
    list(stream_coding_agent(messages, tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    model_messages = model.inputs[0]
    calls = [call["id"] for message in model_messages if isinstance(message, AIMessage) for call in message.tool_calls]
    results = [message.tool_call_id for message in model_messages if isinstance(message, ToolMessage)]
    assert calls == ["read"] and results == ["read"]
    assert any(message.content == "승인할 계획" for message in model_messages)
    assert len(plan_call.tool_calls) == 2 and blocked in messages


def test_act_uses_write_tools_and_snapshot_manager(tmp_path):
    manager = WorkspaceSnapshotManager(tmp_path)
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "create_or_overwrite_file", "args": {"file_path": "new.py", "content": "pass\n"}, "id": "call1"}]),
        AIMessage(content="완료"),
    ])
    list(run_coding_agent([HumanMessage(content="작성")], tmp_path, "act", manager, model=model))
    assert {"replace_in_file", "create_or_overwrite_file"} <= set(model.bound_names)
    assert (tmp_path / "new.py").exists()
    assert manager.undo_last_turn() == ["new.py"]


def test_breaker_stops_remaining_calls_in_same_batch(tmp_path):
    calls = [{"name": "read_file_lines", "args": {"file_path": f"missing{index}.py"}, "id": f"call{index}"} for index in range(3)]
    calls.append({"name": "create_or_overwrite_file", "args": {"file_path": "not_created.py", "content": "pass"}, "id": "fourth"})
    model = FakeModel([AIMessage(content="", tool_calls=calls)])
    events = list(run_coding_agent([HumanMessage(content="작업")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert events[-1]["stopped"] is True
    assert not (tmp_path / "not_created.py").exists()
    assert any(isinstance(event.get("message"), ToolMessage) and "중단되었습니다" in event["message"].content for event in events)


def test_success_resets_consecutive_failures(tmp_path):
    (tmp_path / "ok.py").write_text("pass\n", encoding="utf-8")
    paths = ["missing1.py", "missing2.py", "ok.py", "missing3.py", "missing4.py"]
    responses = [AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": path}, "id": f"call{index}"}]) for index, path in enumerate(paths)]
    responses.append(AIMessage(content="완료"))
    model = FakeModel(responses)
    events = list(run_coding_agent([HumanMessage(content="찾아줘")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 6 and events[-1]["stopped"] is False


def test_recursion_limit_closes_pending_tool_calls(tmp_path):
    (tmp_path / "ok.py").write_text("pass\n", encoding="utf-8")
    responses = [AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "ok.py"}, "id": f"call{index}"}]) for index in range(50)]
    model = FakeModel(responses)
    events = list(run_coding_agent([HumanMessage(content="반복")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    assert events[-1]["stopped"] is True
    messages = [event["message"] for event in events if event["type"] == "message"]
    calls = {call["id"] for message in messages if isinstance(message, AIMessage) for call in message.tool_calls}
    results = {message.tool_call_id for message in messages if isinstance(message, ToolMessage)}
    assert calls == results
    assert "단계 수 제한" in messages[-1].content