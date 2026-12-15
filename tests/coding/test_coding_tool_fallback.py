import json
import logging

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from coding_engine import _load_coding_prompt, _restore_text_tool_calls, run_coding_agent, stream_coding_agent
from tools.coding_workspace import WorkspaceSnapshotManager, create_coding_read_tools, create_coding_write_tools, resolve_safe_path


class FakeModel:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.inputs = []

    def bind_tools(self, tools):
        self.bound_names = {tool.name for tool in tools}
        return self

    def invoke(self, messages):
        self.inputs.append(list(messages))
        return next(self.responses)


def test_act_prompt_starts_with_native_tool_call_rule():
    assert _load_coding_prompt("act").startswith("핵심 규칙: 도구를 호출할 때는")


def call_text(name, arguments, key="arguments"):
    return json.dumps({"name": name, key: arguments}, ensure_ascii=False)


def test_native_tool_calls_take_precedence(tmp_path):
    text = call_text("create_or_overwrite_file", {"file_path": "wrong.txt", "content": "wrong"})
    response = AIMessage(content=text, tool_calls=[{
        "name": "create_or_overwrite_file", "args": {"file_path": "right.txt", "content": "right"}, "id": "native",
    }])
    assert _restore_text_tool_calls(response, {"create_or_overwrite_file"}) is response
    model = FakeModel([response, AIMessage(content="done")])
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert (tmp_path / "right.txt").read_text(encoding="utf-8") == "right"
    assert not (tmp_path / "wrong.txt").exists()
    assert any(isinstance(event.get("message"), ToolMessage) and event["message"].tool_call_id == "native" for event in events)


@pytest.mark.parametrize("key", ["arguments", "parameters"])
def test_json_fallback_executes_through_tools_and_snapshots(tmp_path, key):
    content = 'const text = "quoted \\\"value\\\"";\nconst path = "C:\\\\temp";\n'
    text = call_text("create_or_overwrite_file", {"file_path": "sample.ts", "content": content}, key)
    model = FakeModel([AIMessage(content=f"```json\n{text}\n```"), AIMessage(content="done")])
    manager = WorkspaceSnapshotManager(tmp_path)
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", manager, model=model))
    assistant = next(event["message"] for event in events if isinstance(event.get("message"), AIMessage) and event["message"].tool_calls)
    result = next(event["message"] for event in events if isinstance(event.get("message"), ToolMessage))
    assert assistant.content == ""
    assert assistant.tool_calls[0]["args"]["content"] == content
    assert result.tool_call_id == assistant.tool_calls[0]["id"] and result.status == "success"
    assert (tmp_path / "sample.ts").read_text(encoding="utf-8") == content
    assert manager.undo_last_turn() == ["sample.ts"]
    assert not (tmp_path / "sample.ts").exists()


@pytest.mark.parametrize("text", [
    '{"scripts": {"dev": "vite"}}',
    '{"name": "unknown_tool", "arguments": {}}',
    '{"name": "read_file_lines", "arguments": "{}"}',
    '{"name": ["read_file_lines"], "arguments": {}}',
    '{"name": "read_file_lines", "parameters": null}',
    '{"name": "read_file_lines", "arguments": {',
    '{"config": {"name": "read_file_lines", "arguments": {"file_path": "secret"}}}',
])
def test_unrelated_or_invalid_json_is_not_a_tool_call(text):
    response = AIMessage(content=f"```json\n{text}\n```")
    assert _restore_text_tool_calls(response, {"read_file_lines"}) is response


def test_plan_fallback_cannot_call_write_tools(tmp_path):
    text = call_text("create_or_overwrite_file", {"file_path": "blocked.txt", "content": "blocked"})
    model = FakeModel([AIMessage(content=text)])
    events = list(run_coding_agent([HumanMessage(content="plan")], tmp_path, "plan", WorkspaceSnapshotManager(tmp_path), model=model))
    assert "create_or_overwrite_file" not in model.bound_names
    assert not (tmp_path / "blocked.txt").exists()
    assert not any(isinstance(event.get("message"), ToolMessage) for event in events)


def test_fallback_path_escape_is_rejected(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    text = call_text("create_or_overwrite_file", {"file_path": "../escape.txt", "content": "blocked"})
    model = FakeModel([AIMessage(content=text)] * 3)
    events = list(run_coding_agent([HumanMessage(content="write")], root, "act", WorkspaceSnapshotManager(root), model=model))
    results = [event["message"] for event in events if isinstance(event.get("message"), ToolMessage)]
    assert len(results) == 3 and all(result.status == "error" for result in results)
    assert all("outside the workspace" in result.content for result in results)
    assert events[-1]["stopped"] is True
    assert not (tmp_path / "escape.txt").exists()


def test_text_retries_are_bounded_and_do_not_accumulate_responses(tmp_path):
    responses = [AIMessage(content=f'```json\n{{"scripts": {{"dev": "vite{index}"}}}}\n```') for index in range(3)]
    model = FakeModel(responses)
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 3
    for messages in model.inputs[1:]:
        assert not any(isinstance(message, AIMessage) for message in messages)
        assert sum(isinstance(message, HumanMessage) and "tool_calls" in message.content for message in messages) == 1
    assert events[-2]["message"].content.startswith("[⚠️ 주의:")
    assert events[-1]["stopped"] is False


def test_malformed_tool_json_retries_after_previous_write(tmp_path):
    malformed = '{"name":"create_or_overwrite_file","arguments":{"file_path":"second.py","content":'
    native = lambda name, content, call_id: AIMessage(content="", tool_calls=[{
        "name": "create_or_overwrite_file", "args": {"file_path": name, "content": content}, "id": call_id,
    }])
    model = FakeModel([native("first.py", "pass\n", "first"), AIMessage(content=malformed),
                       native("second.py", "value = 2\n", "second"), AIMessage(content="done")])
    list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert (tmp_path / "second.py").read_text(encoding="utf-8") == "value = 2\n"
    assert any("텍스트 본문에 JSON을 출력하지 말고" in str(message.content) for message in model.inputs[2])
    assert all(message.content != malformed for message in model.inputs[2])


def test_malformed_first_tool_json_retries_with_native_call(tmp_path):
    malformed = '{"name":"create_or_overwrite_file","arguments":{"file_path":"new.py","content":'
    model = FakeModel([AIMessage(content=malformed), AIMessage(content="", tool_calls=[{
        "name": "create_or_overwrite_file", "args": {"file_path": "new.py", "content": "pass\n"}, "id": "write",
    }]), AIMessage(content="done")])
    list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert (tmp_path / "new.py").read_text(encoding="utf-8") == "pass\n"
    assert any("텍스트 본문에 JSON을 출력하지 말고" in str(message.content) for message in model.inputs[1])
    assert all(message.content != malformed for message in model.inputs[1])


def test_unescaped_python_content_is_recovered_and_executed(tmp_path):
    code = 'def greet():\n    text = "hello, world"\n    print("value:", text)\n'
    malformed = '{"name":"create_or_overwrite_file","arguments":{"file_path":"greet.py","content":"' + code + '"}}'
    model = FakeModel([AIMessage(content=f"```json\n{malformed}\n```"), AIMessage(content="done")])
    manager = WorkspaceSnapshotManager(tmp_path)
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", manager, model=model))
    assistant = next(event["message"] for event in events if isinstance(event.get("message"), AIMessage) and event["message"].tool_calls)
    result = next(event["message"] for event in events if isinstance(event.get("message"), ToolMessage))
    assert assistant.tool_calls[0]["args"]["content"] == code
    assert result.status == "success" and result.tool_call_id == assistant.tool_calls[0]["id"]
    assert (tmp_path / "greet.py").read_text(encoding="utf-8") == code
    assert manager.undo_last_turn() == ["greet.py"]


def test_recover_logged_style_long_python_with_reason():
    code = ('print("hello", "world")\n' * 150) + 'if __name__ == "__main__":\n    main()\n'
    raw_code = json.dumps(code, ensure_ascii=False)[1:-1].replace(r'\"hello\"', '"hello"')
    text = ('```json\n{\n  "name": "create_or_overwrite_file",\n  "arguments": {\n'
            '    "file_path": "connect_four_game.py",\n    "content": "' + raw_code + '",\n'
            '    "reason": "정통 4목 게임을 구현합니다."\n  }\n}\n```')
    assert len(text) > 2000
    result = _restore_text_tool_calls(AIMessage(content=text), {"create_or_overwrite_file"})
    assert result.tool_calls[0]["args"] == {"file_path": "connect_four_game.py", "content": code, "reason": "정통 4목 게임을 구현합니다."}


def test_recover_replace_aliases_and_execute_after_read(tmp_path):
    path = tmp_path / "sample.py"
    path.write_text('print("old", "value")\n', encoding="utf-8")
    text = ('```json\n{"name":"replace_in_file","arguments":'
            '{"file_path":"sample.py","target_content":"print("old", "value")",'
            '"replacement_content":"print("new", "value")","reason":"수정"}}\n```')
    response = _restore_text_tool_calls(AIMessage(content=text), {"replace_in_file"})
    assert response.tool_calls[0]["args"] == {"file_path": "sample.py", "old_block": 'print("old", "value")',
                                               "new_block": 'print("new", "value")', "reason": "수정"}
    model = FakeModel([AIMessage(content="", tool_calls=[{"name": "read_file_lines", "args": {"file_path": "sample.py"}, "id": "read"}]),
                       AIMessage(content=text), AIMessage(content="done")])
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert path.read_text(encoding="utf-8") == 'print("new", "value")\n'
    assert all(event["message"].status == "success" for event in events if isinstance(event.get("message"), ToolMessage))


def test_recovery_preserves_json_escapes_and_real_newlines():
    code = 'const path = "C:\\\\temp";\nconsole.log("hello", path);\nconst tab = "\\t";\n'
    encoded = json.dumps(code)[1:-1].replace(r'\"hello\"', '"hello"')
    text = '{"name":"create_or_overwrite_file","parameters":{"content":"' + encoded + '","reason":"test","file_path":"file.js"}}'
    response = _restore_text_tool_calls(AIMessage(content=text), {"create_or_overwrite_file"})
    assert response.tool_calls[0]["args"] == {"file_path": "file.js", "content": code, "reason": "test"}


def test_recovery_rejects_duplicate_or_conflicting_fields():
    cases = [
        '{"name":"replace_in_file","arguments":{"file_path":"a.py","target_content":"print("a")","old_block":"x","replacement_content":"y"}}',
        '{"name":"create_or_overwrite_file","arguments":{"file_path":"a.py","content":"print("a")","file_path":"b.py"}}',
    ]
    for text in cases:
        response = AIMessage(content=text)
        assert _restore_text_tool_calls(response, {"replace_in_file", "create_or_overwrite_file"}) is response


def test_control_character_recovery_with_reordered_arguments(tmp_path):
    code = "def get_cpu_move(board, player):\n    return (0, 0)\n"
    malformed = ('```json\n{"name":"create_or_overwrite_file","arguments":'
                 '{"content":"' + code + '","file_path":"connect_four_game.py","reason":"write game"}}\n```')
    model = FakeModel([AIMessage(content=malformed), AIMessage(content="done")])
    manager = WorkspaceSnapshotManager(tmp_path)
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", manager, model=model))
    result = next(event["message"] for event in events if isinstance(event.get("message"), ToolMessage))
    assert result.status == "success"
    assert (tmp_path / "connect_four_game.py").read_text(encoding="utf-8") == code
    assert manager.undo_last_turn() == ["connect_four_game.py"]


def test_failed_json_logs_error_and_bounded_snippets(tmp_path, caplog):
    malformed = '{"name":"create_or_overwrite_file","arguments":{"file_path":"missing.py","content":"' + 'x' * 500 + '\\q"}}'
    model = FakeModel([AIMessage(content=malformed)] * 3)
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    warnings = [record.getMessage() for record in caplog.records if "tool JSON parse failed" in record.getMessage()]
    assert len(warnings) == 3
    assert all("Invalid \\escape" in message and "line 1, column" in message for message in warnings)
    assert all("head=" in message and "tail=" in message and "missing.py" in message and "\\\\q" in message for message in warnings)
    assert all("around=" in message and len(message) < 1100 for message in warnings)
    assert all("Invalid \\escape" in message and "\\\\q" in message.split("around=")[1] for message in warnings)
    assert not (tmp_path / "missing.py").exists()


def test_unescaped_recovery_obeys_path_sandbox(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    text = '{"name":"create_or_overwrite_file","arguments":{"file_path":"../escape.py","content":"print("hello")\n"}}'
    model = FakeModel([AIMessage(content=text)] * 3)
    events = list(run_coding_agent([HumanMessage(content="write")], root, "act", WorkspaceSnapshotManager(root), model=model))
    results = [event["message"] for event in events if isinstance(event.get("message"), ToolMessage)]
    assert len(results) == 3 and all(result.status == "error" for result in results)
    assert not (tmp_path / "escape.py").exists()


def test_unescaped_recovery_cannot_overwrite_unread_file(tmp_path):
    target = tmp_path / "existing.py"
    target.write_text("original = True\n", encoding="utf-8")
    text = '{"name":"create_or_overwrite_file","arguments":{"file_path":"existing.py","content":"print("hello")\n"}}'
    model = FakeModel([AIMessage(content=text)] * 3)
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    results = [event["message"] for event in events if isinstance(event.get("message"), ToolMessage)]
    assert all(result.status == "error" for result in results)
    assert "read_file_lines" in results[0].content
    assert target.read_text(encoding="utf-8") == "original = True\n"


@pytest.mark.parametrize("text", [
    '{"name":"unknown_tool","arguments":{"file_path":"a.py","content":"print("hi")\n"}}',
    '{"name":"create_or_overwrite_file","arguments":{"file_path":"a.py","content":"bad \\q\n"}}',
    '{"name":"create_or_overwrite_file","arguments":{"file_path":"a.py","content":"print("hi")\n","allow_overwrite":true}}',
])
def test_ambiguous_malformed_content_is_not_recovered(text):
    response = AIMessage(content=text)
    assert _restore_text_tool_calls(response, {"create_or_overwrite_file"}) is response


def test_malformed_tool_json_retry_limit(tmp_path):
    malformed = '{"name":"create_or_overwrite_file","arguments":{"file_path":"a.py","content":'
    model = FakeModel([AIMessage(content=malformed) for _ in range(3)])
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    assert len(model.inputs) == 3
    assert all(not any(message.content == malformed for message in messages) for messages in model.inputs)
    assert "도구 호출 JSON을 해석하지 못해" in events[-2]["message"].content
    assert not (tmp_path / "a.py").exists()


def test_repeated_replace_failure_guides_overwrite_and_recovers(tmp_path):
    (tmp_path / "sample.txt").write_text("original\n", encoding="utf-8")
    calls = [{"name": "read_file_lines", "args": {"file_path": "sample.txt"}, "id": "read"}]
    calls.extend([
        {"name": "replace_in_file", "args": {"file_path": path, "old_block": "missing", "new_block": "new"}, "id": str(index)}
        for index, path in enumerate(["sample.txt", "./sample.txt"])
    ])
    calls.append({"name": "create_or_overwrite_file", "args": {
        "file_path": "sample.txt", "content": "rewritten\n", "allow_overwrite": True,
    }, "id": "overwrite"})
    model = FakeModel([*(AIMessage(content="", tool_calls=[call]) for call in calls), AIMessage(content="done")])
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    results = [event["message"] for event in events if isinstance(event.get("message"), ToolMessage)][1:]
    assert "부분 수정에 연속 실패했습니다" not in results[0].content
    assert "부분 수정에 연속 실패했습니다" in results[1].content
    assert "allow_overwrite=True" in results[1].content
    assert results[2].status == "success"
    assert (tmp_path / "sample.txt").read_text(encoding="utf-8") == "rewritten\n"
    assert events[-1]["stopped"] is False


@pytest.mark.parametrize("separator", ["/", "\\"])
def test_duplicate_workspace_prefix_is_normalized_and_sandboxed(tmp_path, separator):
    root = tmp_path / "LocalCodingTest"
    root.mkdir()
    assert resolve_safe_path(root, f"LocalCodingTest{separator}index.html") == root / "index.html"
    with pytest.raises(PermissionError):
        resolve_safe_path(root, f"LocalCodingTest{separator}..{separator}escape.txt")
    nested = root / "LocalCodingTest"
    nested.mkdir()
    assert resolve_safe_path(root, f"LocalCodingTest{separator}index.html") == nested / "index.html"


def test_duplicate_workspace_prefix_writes_at_root_and_can_be_undone(tmp_path):
    root = tmp_path / "LocalCodingTest"
    root.mkdir()
    model = FakeModel([
        AIMessage(content="", tool_calls=[{"name": "create_or_overwrite_file", "args": {
            "file_path": "LocalCodingTest/index.html", "content": "hello",
        }, "id": "write"}]),
        AIMessage(content="done"),
    ])
    manager = WorkspaceSnapshotManager(root)
    list(run_coding_agent([HumanMessage(content="write")], root, "act", manager, model=model))
    assert (root / "index.html").read_text(encoding="utf-8") == "hello"
    assert manager.undo_last_turn() == ["index.html"]


def test_tool_reason_schema_and_context_survive_stream_and_final(tmp_path):
    (tmp_path / "sample.py").write_text("value = 1\n", encoding="utf-8")
    tools = create_coding_read_tools(tmp_path) + create_coding_write_tools(tmp_path)
    assert all("reason" in tool.tool_call_schema.model_json_schema()["properties"] for tool in tools)
    model = FakeModel([
        AIMessage(content="", tool_calls=[
            {"name": "read_file_lines", "args": {"file_path": "sample.py", "start_line": 1, "end_line": 50}, "id": "read"},
            {"name": "replace_in_file", "args": {"file_path": "sample.py", "old_block": "value = 1", "new_block": "value = 2", "reason": "게임 점수 계산 수정"}, "id": "write"},
        ]),
        AIMessage(content="done"),
    ])
    events = list(stream_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    starts = [event for event in events if event["type"] == "tool_start"]
    ends = [event for event in events if event["type"] == "tool_end"]
    assert starts[0]["context"] == "sample.py — 기존 코드 확인 (1~50행)"
    assert starts[1]["context"] == "sample.py — 게임 점수 계산 수정"
    assert [event["context"] for event in ends] == [event["context"] for event in starts]
    assert [step["context"] for step in events[-1]["steps_log"]] == [event["context"] for event in starts]
    assert ends[1]["ok"] is True


def test_replace_failure_counter_resets_for_different_file(tmp_path):
    for name in ("first.txt", "second.txt"):
        (tmp_path / name).write_text("original", encoding="utf-8")
    calls = [{"name": "replace_in_file", "args": {"file_path": name, "old_block": "missing", "new_block": "new"}, "id": str(index)}
             for index, name in enumerate(["first.txt", "second.txt", "first.txt"])]
    model = FakeModel([AIMessage(content="", tool_calls=[call]) for call in calls])
    events = list(run_coding_agent([HumanMessage(content="write")], tmp_path, "act", WorkspaceSnapshotManager(tmp_path), model=model))
    results = [event["message"] for event in events if isinstance(event.get("message"), ToolMessage)]
    assert all("부분 수정에 연속 실패했습니다" not in result.content for result in results)