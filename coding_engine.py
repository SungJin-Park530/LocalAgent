import json
import logging
import re
from pathlib import Path
from typing import Annotated, Literal, TypedDict
from uuid import uuid4

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_ollama import ChatOllama
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from config.settings import CODING_MODEL_CANDIDATES, DEFAULT_PROFILE, MODEL_PROFILES, PROMPTS_DIR
from tools.coding_workspace import (
    WorkspaceSnapshotManager,
    create_coding_read_tools,
    create_coding_write_tools,
    is_binary_or_asset,
    resolve_safe_path,
    verify_modified_files,
)


READ_TOOL_NAMES = frozenset({"list_project_tree", "get_repo_map", "read_file_lines", "search_in_project"})
logger = logging.getLogger("uvicorn.error")
WRITE_TOOL_NAMES = frozenset({"replace_in_file", "create_or_overwrite_file"})
MAX_FAILURES = 3
COMPACT_MIN_CHARS = 500
MAX_ZERO_WRITE_RETRIES = 2
MAX_TOOL_JSON_RETRIES = 2
TOOL_JSON_REMINDER = "텍스트 본문에 JSON을 출력하지 말고, 바인딩된 네이티브 도구(tool_calls)를 직접 호출해 파일을 작성하세요."
TOOL_JSON_WARNING = "[⚠️ 도구 호출 JSON을 해석하지 못해 실행을 중단했습니다. 네이티브 도구 호출을 다시 시도하세요.]"
ZERO_WRITE_REMINDER = (
    "아직 실제 파일이 생성되거나 수정되지 않았습니다. JSON이나 코드블록을 본문에 출력하지 말고 "
    "바인딩된 도구를 네이티브 tool_calls로 호출하세요. 파일 수정에는 "
    "create_or_overwrite_file 또는 replace_in_file을 사용하세요."
)
ZERO_WRITE_WARNING = "[⚠️ 주의: 이번 실행에서 실제로 생성되거나 수정된 파일이 없습니다.]"
REPLACE_FAILURE_HINT = (
    "부분 수정에 연속 실패했습니다. read_file_lines로 파일 전체 내용을 확인하고, "
    "전체 내용을 이미 확보한 경우에만 create_or_overwrite_file로 덮어쓰세요. "
    "기존 파일은 allow_overwrite=True로 호출하세요."
)
READ_BEFORE_MODIFY = "기존 파일을 수정하거나 덮어쓰기 전에 먼저 read_file_lines로 현재 파일 전체 내용을 확인하세요."


class CodingState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    consecutive_failures: int
    failure_details: list[str]
    stopped: bool
    tool_index: int
    has_written: bool
    zero_write_retries: int
    tool_json_retries: int
    failed_replace_path: str | None
    failed_replace_count: int
    read_paths: list[str]


def _recover_unescaped_file_call(content: str, allowed_names: set[str]) -> dict | None:
    blocks = re.findall(r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```", content, re.DOTALL | re.IGNORECASE)
    if len(blocks) > 1:
        return None
    text = (blocks[0] if blocks else content).strip()
    decoder = json.JSONDecoder(strict=False)
    schemas = {
        "create_or_overwrite_file": {"file_path", "content", "reason", "allow_overwrite"},
        "replace_in_file": {"file_path", "old_block", "new_block", "target_content", "replacement_content", "reason", "start_line", "end_line"},
    }
    code_fields = {"content", "old_block", "new_block", "target_content", "replacement_content"}

    def skip(index):
        while index < len(text) and text[index].isspace():
            index += 1
        return index

    def token(index, expected):
        index = skip(index)
        if not text.startswith(expected, index):
            raise ValueError("unexpected token")
        return index + len(expected)

    def value(index):
        return decoder.raw_decode(text, skip(index))

    try:
        index = token(0, "{")
        key, index = value(index)
        if key != "name":
            return None
        name, index = value(token(index, ":"))
        if name not in schemas or name not in allowed_names:
            return None
        key, index = value(token(index, ","))
        if key not in ("arguments", "parameters"):
            return None
        index = token(token(index, ":"), "{")
        arguments = {}
        while True:
            key, index = value(index)
            if not isinstance(key, str) or key not in schemas[name] or key in arguments:
                return None
            index = skip(token(index, ":"))
            if key in code_fields:
                index = token(index, '"')
                start = index
                backslashes = 0
                escaped = []
                while index < len(text):
                    character = text[index]
                    if character == '"' and backslashes % 2 == 0:
                        boundary = skip(index + 1)
                        if boundary < len(text) and text[boundary] == ',':
                            try:
                                next_key, next_index = value(boundary + 1)
                                if isinstance(next_key, str) and text[skip(next_index):].startswith(':'):
                                    break
                            except ValueError:
                                pass
                        elif boundary < len(text) and text[boundary] == '}':
                            if text[skip(boundary + 1):].startswith('}'):
                                break
                        escaped.append('\\')
                    escaped.append(character)
                    backslashes = backslashes + 1 if character == '\\' else 0
                    index += 1
                if index == len(text) or index < start:
                    return None
                argument = json.loads('"' + ''.join(escaped) + '"', strict=False)
                index += 1
            else:
                argument, index = value(index)
            arguments[key] = argument
            index = skip(index)
            if index < len(text) and text[index] == ',':
                index += 1
                continue
            index = token(token(index, "}"), "}")
            if skip(index) != len(text):
                return None
            break
        if not isinstance(arguments.get("file_path"), str) or not arguments["file_path"]:
            return None
        if name == "replace_in_file":
            for alias, canonical in (("target_content", "old_block"), ("replacement_content", "new_block")):
                if alias in arguments:
                    if canonical in arguments:
                        return None
                    arguments[canonical] = arguments.pop(alias)
        required = ("content",) if name == "create_or_overwrite_file" else ("old_block", "new_block")
        if any(not isinstance(arguments.get(field), str) for field in required):
            return None
        if "reason" in arguments and not isinstance(arguments["reason"], str):
            return None
        if "allow_overwrite" in arguments and not isinstance(arguments["allow_overwrite"], bool):
            return None
        if arguments.get("allow_overwrite") is True:
            return None
        if any(field in arguments and (not isinstance(arguments[field], int) or isinstance(arguments[field], bool))
               for field in ("start_line", "end_line")):
            return None
        return {"name": name, "args": arguments, "id": str(uuid4()), "type": "tool_call"}
    except (ValueError, TypeError):
        return None


def _restore_text_tool_calls(response: AIMessage, allowed_names: set[str]) -> AIMessage:
    if response.tool_calls or not isinstance(response.content, str):
        return response
    decoder = json.JSONDecoder()
    lenient_decoder = json.JSONDecoder(strict=False)
    calls = []
    position = 0
    while (position := response.content.find("{", position)) != -1:
        try:
            value, end = decoder.raw_decode(response.content, position)
        except json.JSONDecodeError:
            try:
                value, end = lenient_decoder.raw_decode(response.content, position)
            except json.JSONDecodeError:
                position += 1
                continue
        position = end
        if not isinstance(value, dict):
            continue
        name = value.get("name")
        arguments = value.get("arguments", value.get("parameters"))
        if isinstance(name, str) and name in allowed_names and isinstance(arguments, dict):
            calls.append({"name": name, "args": arguments, "id": str(uuid4()), "type": "tool_call"})
    if not calls:
        recovered = _recover_unescaped_file_call(response.content, allowed_names)
        if recovered:
            calls.append(recovered)
    return response.model_copy(update={"content": "", "tool_calls": calls}) if calls else response


def _contains_tool_json(content: object, allowed_names: set[str]) -> bool:
    if not isinstance(content, str) or "{" not in content:
        return False
    for match in re.finditer(r'"name"\s*:\s*"([^"\\]+)"', content):
        if match.group(1) in allowed_names and re.search(r'"(?:arguments|parameters)"\s*:', content[match.end():]):
            return True
    return False


def _log_tool_json_failure(content: str) -> None:
    start = content.find("{")
    around = ""
    try:
        json.JSONDecoder().raw_decode(content, start)
    except json.JSONDecodeError as error:
        detail = f"{error.msg} (line {error.lineno}, column {error.colno}, offset {error.pos})"
        around = content[max(0, error.pos - 150):error.pos + 150]
    else:
        detail = "JSON 구조 또는 도구 인자가 올바르지 않습니다"
    logger.warning("[coding] tool JSON parse failed: %s; length=%d; head=%r; around=%r; tail=%r",
                   detail, len(content), content[:200], around, content[-200:])


def _compact_coding_messages(messages: list[BaseMessage], recent_window: int = 6) -> list[BaseMessage]:
    boundary = max(0, len(messages) - max(recent_window, 0))
    compacted = []
    for index, message in enumerate(messages):
        if (index < boundary and isinstance(message, ToolMessage)
                and message.name in READ_TOOL_NAMES and isinstance(message.content, str)
                and len(message.content) > COMPACT_MIN_CHARS):
            message = message.model_copy(update={
                "content": f"[이전 탐색 결과 압축됨: {message.name} - 최신 내용이 필요하면 다시 조회하세요]"
            })
        compacted.append(message)
    return compacted


def _current_flow_messages(messages: list[BaseMessage]) -> list[BaseMessage]:
    markers = [(index, message) for index, message in enumerate(messages)
               if isinstance(message, HumanMessage) and message.additional_kwargs.get("coding_phase") in ("plan", "act")]
    if not markers:
        return messages
    index, current = markers[-1]
    if current.additional_kwargs.get("coding_phase") == "act" and current.additional_kwargs.get("approve_plan"):
        for earlier_index, earlier in reversed(markers[:-1]):
            if earlier.additional_kwargs.get("coding_phase") == "plan":
                index = earlier_index
                break
    return messages[index:]


def _read_file_history(messages: list[BaseMessage], root: Path) -> dict[str, str]:
    calls = {}
    reads = {}
    for message in _current_flow_messages(messages):
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                if call["name"] == "read_file_lines" and isinstance(call["args"].get("file_path"), str):
                    calls[call["id"]] = call["args"]["file_path"]
        elif isinstance(message, ToolMessage) and message.tool_call_id in calls and message.status == "success":
            if not isinstance(message.content, str) or not message.content.startswith("Showing lines "):
                continue
            try:
                path = resolve_safe_path(root, calls.pop(message.tool_call_id))
                if path.is_file():
                    reads[str(path)] = message.content
            except (OSError, ValueError, PermissionError, RuntimeError):
                continue
    return reads


def _remove_blocked_plan_writes(messages: list[BaseMessage]) -> list[BaseMessage]:
    blocked_ids = {
        message.tool_call_id for message in messages
        if isinstance(message, ToolMessage) and message.name in WRITE_TOOL_NAMES
        and message.status == "error" and "현재 단계에서 허용되지 않은 도구" in str(message.content)
    }
    cleaned = []
    for message in messages:
        if isinstance(message, ToolMessage) and message.tool_call_id in blocked_ids:
            continue
        if isinstance(message, AIMessage) and any(call["id"] in blocked_ids for call in message.tool_calls):
            calls = [call for call in message.tool_calls if call["id"] not in blocked_ids]
            if not calls and not message.content:
                continue
            message = message.model_copy(update={"tool_calls": calls})
        cleaned.append(message)
    return cleaned


def _load_coding_prompt(phase: Literal["plan", "act"]) -> str:
    root = Path(PROMPTS_DIR) / "coding"
    names = ("01_coder_system.md", "02_plan_mode.md") if phase == "plan" else ("03_act_mode.md", "01_coder_system.md")
    sections = []
    for name in names:
        path = root / name
        if not path.is_file():
            path = root / f"{name}.example"
        sections.append(path.read_text(encoding="utf-8").strip())
    return "\n\n".join(sections)


def _failed_tool_result(name: str, result: str) -> bool:
    lowered = result.lower().strip()
    if lowered.startswith(("[error]", "[syntaxerror]", "error:", "실패:", "오류:", "차단:")):
        return True
    if name in WRITE_TOOL_NAMES:
        return any(marker in result for marker in (
            "수정할 수 없습니다", "치환할 수 없습니다", "다시 확인하세요", "더 포함해서 호출하세요",
            "이미 존재하는 파일입니다", "파일을 저장하지 않았습니다", "실패", "오류", "에러", "차단",
        )) or "error" in lowered or "failed" in lowered
    return False


def resolve_model_profile(profile_key: str):
    if profile_key.startswith("ollama:") and profile_key.removeprefix("ollama:"):
        profile = {"name": profile_key.removeprefix("ollama:"), "options": {"temperature": 0.1, "reasoning": False}}
    elif profile_key.startswith("coder:") and profile_key.removeprefix("coder:") in CODING_MODEL_CANDIDATES:
        profile = CODING_MODEL_CANDIDATES[profile_key.removeprefix("coder:")]
    elif profile_key in MODEL_PROFILES:
        profile = MODEL_PROFILES[profile_key]
    else:
        raise ValueError(f"Unknown model profile: {profile_key}")
    return profile


def warmup_coding_model(profile_key: str):
    from ollama import Client
    Client().generate(model=resolve_model_profile(profile_key)["name"], prompt="", stream=False)


def _make_model(profile_key: str):
    profile = resolve_model_profile(profile_key)
    options = profile.get("options", {})
    return ChatOllama(
        model=profile["name"], temperature=options.get("temperature", 0.3),
        num_predict=options.get("num_predict", 8192), num_ctx=options.get("num_ctx", 16384),
        reasoning=options.get("reasoning", True), repeat_penalty=options.get("repeat_penalty", 1.15),
    )


def _run_graph_events(
    messages: list[BaseMessage], workspace_root: str | Path, phase: Literal["plan", "act"],
    snapshot_manager: WorkspaceSnapshotManager, profile_key: str = DEFAULT_PROFILE, *, model=None, pinned_files=None,
):
    """Yield generated messages and a final event for one workspace-bound graph run."""
    if phase not in ("plan", "act"):
        raise ValueError(f"Unknown coding phase: {phase}")
    root = resolve_safe_path(workspace_root, ".")
    if snapshot_manager.workspace_root != root:
        raise ValueError("Snapshot manager belongs to a different workspace")
    tools = create_coding_read_tools(root)
    if phase == "act":
        tools += create_coding_write_tools(root, snapshot_manager)
    prompt = _load_coding_prompt(phase)
    runner = (model if model is not None else _make_model(profile_key)).bind_tools(tools)
    tool_by_name = {item.name: item for item in tools}

    def agent_node(state: CodingState):
        sections = []
        read_paths = set(state["read_paths"])
        for pinned in pinned_files or []:
            try:
                path = resolve_safe_path(root, pinned)
                if Path(pinned).is_absolute() or not path.is_file() or is_binary_or_asset(path):
                    raise ValueError("텍스트 파일이 아닙니다")
                content = tool_by_name["read_file_lines"].invoke({"file_path": pinned, "start_line": 1, "end_line": 200})
                clipped = content[:20000] + ("\n... (고정 컨텍스트 글자 수 제한)" if len(content) > 20000 else "")
                sections.append(f"{pinned}:\n{clipped}")
                read_paths.add(str(path))
            except (OSError, UnicodeError, RuntimeError, ValueError, PermissionError) as error:
                sections.append(f"{pinned}: 읽을 수 없음 ({error})")
        if phase == "act":
            for path, content in _read_file_history(state["messages"], root).items():
                clipped = content[:20000] + ("\n... (읽기 결과가 잘렸습니다. 나머지를 다시 읽으세요)" if len(content) > 20000 else "")
                sections.append(f"{Path(path).relative_to(root).as_posix()} (이전 읽기 결과, 변경 가능):\n{clipped}")
        system_prompt = prompt + ("\n\n[고정된 핵심 파일 컨텍스트]\n" + "\n\n".join(sections) if sections else "")
        model_messages = [SystemMessage(content=system_prompt), *_compact_coding_messages(state["messages"])]
        retries = state["zero_write_retries"]
        tool_json_retries = state["tool_json_retries"]
        while True:
            response = _restore_text_tool_calls(runner.invoke(model_messages), set(tool_by_name))
            if phase == "act" and not response.tool_calls and _contains_tool_json(response.content, set(tool_by_name)):
                _log_tool_json_failure(response.content)
                if tool_json_retries >= MAX_TOOL_JSON_RETRIES:
                    response = response.model_copy(update={"content": TOOL_JSON_WARNING})
                    break
                if not any(isinstance(message, HumanMessage) and message.content == TOOL_JSON_REMINDER for message in model_messages):
                    model_messages.append(HumanMessage(content=TOOL_JSON_REMINDER))
                tool_json_retries += 1
                continue
            if phase != "act" or response.tool_calls or (state["has_written"] and snapshot_manager.get_modified_files()):
                break
            if retries >= MAX_ZERO_WRITE_RETRIES:
                response = response.model_copy(update={"content": f"{ZERO_WRITE_WARNING}\n\n{response.content}"})
                break
            if retries == state["zero_write_retries"]:
                model_messages.append(HumanMessage(content=ZERO_WRITE_REMINDER))
            retries += 1
        return {"messages": [response], "tool_index": 0, "zero_write_retries": retries,
            "tool_json_retries": tool_json_retries, "read_paths": list(read_paths)}

    def tools_node(state: CodingState):
        failures = state["consecutive_failures"]
        details = list(state["failure_details"])
        assistant = next(message for message in reversed(state["messages"]) if isinstance(message, AIMessage))
        call = assistant.tool_calls[state["tool_index"]]
        name = call["name"]
        replace_path = None
        if name == "replace_in_file" and isinstance(call["args"].get("file_path"), str):
            try:
                replace_path = str(resolve_safe_path(root, call["args"]["file_path"]))
            except (OSError, ValueError, PermissionError, RuntimeError):
                pass
        replace_count = 0
        read_paths = set(state["read_paths"])
        if failures >= MAX_FAILURES:
            result, failed = "[Error] 연속 실패로 도구 실행이 중단되었습니다.", True
        else:
            try:
                if name not in tool_by_name:
                    raise PermissionError(f"현재 단계에서 허용되지 않은 도구: {name}")
                file_path = call["args"].get("file_path")
                if name in WRITE_TOOL_NAMES and isinstance(file_path, str):
                    target = resolve_safe_path(root, file_path)
                    if target.is_file() and str(target) not in read_paths:
                        raise PermissionError(READ_BEFORE_MODIFY)
                result = str(tool_by_name[name].invoke(call["args"]))
                failed = _failed_tool_result(name, result)
                if name == "read_file_lines" and not failed and result.startswith("Showing lines ") and isinstance(file_path, str):
                    read_paths.add(str(resolve_safe_path(root, file_path)))
            except Exception as error:
                result, failed = f"[Error] {type(error).__name__}: {error}", True
            if failed and replace_path:
                replace_count = state["failed_replace_count"] + 1 if replace_path == state["failed_replace_path"] else 1
                if replace_count >= 2:
                    result = f"{result}\n{REPLACE_FAILURE_HINT}"
            failures = failures + 1 if failed else 0
            details = (details + [f"{name}: {result}"])[-MAX_FAILURES:] if failed else []
        output = ToolMessage(content=result, name=name, tool_call_id=call["id"], status="error" if failed else "success")
        has_written = state["has_written"] or (
            name in WRITE_TOOL_NAMES and not failed and bool(snapshot_manager.get_modified_files())
        )
        return {"messages": [output], "consecutive_failures": failures, "failure_details": details,
            "tool_index": state["tool_index"] + 1, "has_written": has_written,
            "failed_replace_path": replace_path if replace_count else None, "failed_replace_count": replace_count,
            "read_paths": list(read_paths)}

    def after_tool(state: CodingState):
        assistant = next(message for message in reversed(state["messages"]) if isinstance(message, AIMessage))
        if state["tool_index"] < len(assistant.tool_calls):
            return "tools"
        return "breaker" if state["consecutive_failures"] >= MAX_FAILURES else "agent"

    def breaker_node(state: CodingState):
        summary = "도구 실행이 연속 3회 실패하여 중단했습니다. 시도 및 실패 원인:\n" + "\n".join(
            f"- {detail}" for detail in state["failure_details"]
        )
        return {"messages": [AIMessage(content=summary)], "stopped": True}

    graph = StateGraph(CodingState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.add_node("breaker", breaker_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", lambda state: "tools" if state["messages"][-1].tool_calls else END)
    graph.add_conditional_edges("tools", after_tool)
    graph.add_edge("breaker", END)
    compiled = graph.compile()
    if phase == "act":
        snapshot_manager.begin_turn()
    stopped = False
    pending_calls = {}
    try:
        for update in compiled.stream(
            {"messages": _remove_blocked_plan_writes(messages) if phase == "act" else list(messages),
             "consecutive_failures": 0, "failure_details": [], "stopped": False,
             "tool_index": 0, "has_written": False, "zero_write_retries": 0, "tool_json_retries": 0,
             "failed_replace_path": None, "failed_replace_count": 0,
             "read_paths": list(_read_file_history(messages, root))},
            config={"recursion_limit": 40}, stream_mode="updates",
        ):
            for node, values in update.items():
                stopped = stopped or values.get("stopped", False)
                for message in values.get("messages", []):
                    if isinstance(message, AIMessage):
                        pending_calls.update({call["id"]: call["name"] for call in message.tool_calls})
                    elif isinstance(message, ToolMessage):
                        pending_calls.pop(message.tool_call_id, None)
                    yield {"type": "message", "node": node, "message": message}
    except GraphRecursionError:
        stopped = True
        for call_id, name in pending_calls.items():
            yield {"type": "message", "node": "limit", "message": ToolMessage(
                content="[Error] 실행 단계 수 제한으로 도구 호출이 취소되었습니다.",
                name=name, tool_call_id=call_id, status="error",
            )}
        yield {"type": "message", "node": "limit", "message": AIMessage(content="실행 단계 수 제한에 도달하여 중단했습니다. 현재까지의 도구 결과와 변경사항을 확인하세요.")}
    yield {"type": "done", "phase": phase, "stopped": stopped}


def _tool_detail(name: str, arguments: dict) -> str:
    path = str(arguments.get("file_path") or arguments.get("sub_dir") or ".")
    if name == "read_file_lines":
        return f"{path} ({arguments.get('start_line', 1)}~{arguments.get('end_line', 200)}행)"
    if name == "replace_in_file":
        return f"{path} 부분 수정"
    if name == "create_or_overwrite_file":
        return f"{path} 파일 작성"
    if name == "search_in_project":
        return f"{path}: {arguments.get('query', '')}"
    return path


def _tool_context(name: str, arguments: dict) -> str:
    path = str(arguments.get("file_path") or arguments.get("sub_dir") or ".")
    reason = arguments.get("reason")
    reason = " ".join(reason.split())[:160] if isinstance(reason, str) else ""
    if not reason:
        if name == "read_file_lines":
            reason = f"기존 코드 확인 ({arguments.get('start_line', 1)}~{arguments.get('end_line', 200)}행)"
        elif name == "replace_in_file":
            reason = "기존 코드의 일부 수정"
        elif name == "create_or_overwrite_file":
            reason = "전체 코드 덮어쓰기" if arguments.get("allow_overwrite") is True else "파일 작성"
        elif name == "search_in_project":
            reason = f"프로젝트 검색: {str(arguments.get('query', ''))[:100]}"
        elif name == "get_repo_map":
            reason = "코드 구조 확인"
        elif name == "list_project_tree":
            reason = "프로젝트 파일 목록 확인"
        else:
            reason = "도구 실행"
    return f"{path} — {reason}"


def stream_coding_agent(
    messages: list[BaseMessage], workspace_root: str | Path, phase: Literal["plan", "act"],
    snapshot_manager: WorkspaceSnapshotManager, profile_key: str = DEFAULT_PROFILE, *, model=None, pinned_files=None,
):
    steps = []
    calls = {}
    content = ""
    final_message = None
    final_node = None
    for event in _run_graph_events(messages, workspace_root, phase, snapshot_manager, profile_key, model=model, pinned_files=pinned_files):
        if event["type"] == "done":
            verification = verify_modified_files(workspace_root, snapshot_manager.get_modified_files()) if phase == "act" else ""
            yield {"type": "final", "content": content, "steps_log": [dict(step) for step in steps],
                 "stopped": event["stopped"], "phase": phase, "message": final_message, "node": final_node,
                 "verification": verification}
            return
        message = event["message"]
        if isinstance(message, AIMessage):
            if not message.tool_calls:
                final_message = message
                final_node = event["node"]
                content = message.content if isinstance(message.content, str) else str(message.content)
            for index, call in enumerate(message.tool_calls):
                step = {"step": len(steps) + 1, "tool": call["name"],
                    "detail": _tool_detail(call["name"], call["args"]),
                    "context": _tool_context(call["name"], call["args"]), "ok": None, "summary": ""}
                steps.append(step)
                calls[call["id"]] = step
                start = {"type": "tool_start", "step": step["step"], "tool": step["tool"],
                         "detail": step["detail"], "context": step["context"]}
                if index == 0:
                    start.update(message=message, node=event["node"])
                yield start
        elif isinstance(message, ToolMessage):
            step = calls.pop(message.tool_call_id, None)
            if step is not None:
                result = str(message.content)
                step["ok"] = message.status != "error" and not _failed_tool_result(step["tool"], result)
                step["summary"] = result.splitlines()[0] if result.splitlines() else ""
                yield {"type": "tool_end", "step": step["step"], "tool": step["tool"],
                        "context": step["context"], "ok": step["ok"], "summary": step["summary"], "message": message, "node": event["node"]}


def run_coding_agent(
    messages: list[BaseMessage], workspace_root: str | Path, phase: Literal["plan", "act"],
    snapshot_manager: WorkspaceSnapshotManager, profile_key: str = DEFAULT_PROFILE, *, model=None, pinned_files=None,
):
    for event in stream_coding_agent(messages, workspace_root, phase, snapshot_manager, profile_key, model=model, pinned_files=pinned_files):
        if event.get("message") is not None:
            yield {"type": "message", "node": event["node"], "message": event["message"]}
        if event["type"] == "final":
            yield {"type": "done", "phase": phase, "stopped": event["stopped"]}