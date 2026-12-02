from pathlib import Path

import streamlit as st
import ollama
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, message_to_dict, messages_from_dict

import coding_manager
from coding_engine import stream_coding_agent
from config.settings import CODING_MODEL_CANDIDATES, DEFAULT_PROFILE, MODEL_PROFILES
from tools.coding_workspace import WorkspaceSnapshotManager, is_binary_or_asset, list_project_tree, resolve_safe_path


PLAN_WORKFLOW = "🧭 계획 먼저 수립 (Plan → Act)"
AUTO_WORKFLOW = "⚡ 즉시 수정 실행 (Auto Act)"
WORKFLOW_LABELS = {"plan_act": PLAN_WORKFLOW, "auto_act": AUTO_WORKFLOW}
INTERRUPT_MESSAGE = "[⏹️ 사용자 요청으로 작업이 중단되었습니다.]"
INTERRUPT_WARNING = "일부 파일이 수정되었을 수 있습니다. 사이드바의 [이번 턴 변경사항 되돌리기]로 원상복구할 수 있습니다."


def _query_installed_models():
    try:
        response = ollama.Client(timeout=1.0).list()
        return sorted({item.model for item in response.models if item.model})
    except Exception:
        return []


list_installed_models = st.cache_data(ttl=30, show_spinner=False)(_query_installed_models)


def _save_task(workspace_id, task, messages):
    coding_manager.update_task_state(
        workspace_id, task["id"], title=task["title"],
        messages=[{
            "role": {"human": "user", "ai": "assistant"}.get(message.type, message.type),
            "content": message.content, "message": message_to_dict(message),
            **({"steps_log": message.response_metadata["steps_log"]}
               if isinstance(message, AIMessage) and "steps_log" in message.response_metadata else {}),
        } for message in messages],
        pending_plan=task["pending_plan"], workflow_mode=task["workflow_mode"],
        selected_model=task["selected_model"], pinned_files=task.get("pinned_files", []),
    )


def _close_pending_calls(messages):
    pending_calls = {}
    for previous in messages:
        if isinstance(previous, AIMessage):
            pending_calls.update({call["id"]: call["name"] for call in previous.tool_calls})
        elif isinstance(previous, ToolMessage):
            pending_calls.pop(previous.tool_call_id, None)
    for call_id, name in pending_calls.items():
        messages.append(ToolMessage(
            content="[Error] 실행 중단으로 도구 호출이 취소되었습니다.",
            name=name, tool_call_id=call_id, status="error",
        ))


def _render_step(step):
    result = "⏳" if step.get("ok") is None else "✅" if step["ok"] else "❌"
    detail = step.get("detail", "")
    summary = step.get("summary", "")
    st.markdown(f"{result} **{step['step']}. {step['tool']}** · {detail}" + (f"  \n{summary}" if summary else ""))


def _recover_interrupted(state):
    context = st.session_state.get("coding_running_context")
    if not context:
        return False
    workspace = state["workspaces"].get(context["workspace_id"])
    task = workspace and workspace["tasks"].get(context["task_id"])
    if task is None:
        st.session_state.pop("coding_running_context", None)
        return False
    messages = context["messages"]
    _close_pending_calls(messages)
    messages.append(AIMessage(content=INTERRUPT_MESSAGE, response_metadata={"steps_log": context["accumulated_steps"]}))
    task["pending_plan"] = None
    _save_task(context["workspace_id"], task, messages)
    st.session_state.pop("coding_running_context", None)
    manager = st.session_state.get("coding_snapshot_managers", {}).get(workspace["root_path"])
    try:
        return bool(manager and manager.get_unified_diff())
    except (OSError, RuntimeError, ValueError):
        return context["phase"] == "act"


def _run_turn(workspace_root, workspace_id, task, messages, snapshot_manager, phase, message, *, approval=False):
    messages.append(HumanMessage(content=message))
    task["pending_plan"] = None
    if not approval and task["title"] == "새 작업":
        task["title"] = " ".join(message.split())[:25]
    _save_task(workspace_id, task, messages)
    context = {
        "workspace_id": workspace_id, "task_id": task["id"], "phase": phase,
        "accumulated_steps": [], "messages": messages,
    }
    st.session_state["coding_running_context"] = context
    completed = False
    steps = context["accumulated_steps"]
    st.button("⏹️ 작업 중단", key="coding_interrupt")
    try:
        with st.status("🤖 코딩 에이전트 실행 중...", expanded=True) as status:
            for event in stream_coding_agent(messages, workspace_root, phase, snapshot_manager, task["selected_model"], pinned_files=task.get("pinned_files", [])):
                if event["type"] == "final":
                    st.empty()
                if event.get("message") is not None:
                    messages.append(event["message"])
                if event["type"] == "tool_start":
                    step = {"step": event["step"], "tool": event["tool"], "detail": event["detail"], "ok": None, "summary": ""}
                    steps.append(step)
                    _render_step(step)
                elif event["type"] == "tool_end":
                    step = next(item for item in steps if item["step"] == event["step"])
                    step.update(ok=event["ok"], summary=event["summary"])
                    _render_step(step)
                elif event["type"] == "final":
                    steps[:] = event["steps_log"]
                    completed = not event["stopped"]
                    if messages and isinstance(messages[-1], AIMessage):
                        messages[-1].response_metadata["steps_log"] = list(steps)
                        if event.get("verification"):
                            messages[-1].response_metadata["verification"] = event["verification"]
                    if phase == "plan" and completed and messages and isinstance(messages[-1], AIMessage):
                        result = messages[-1]
                        if isinstance(result.content, str) and result.content and not result.tool_calls:
                            task["pending_plan"] = result.content
                    _save_task(workspace_id, task, messages)
                    st.session_state.pop("coding_running_context", None)
                    status.update(label=f"✅ 작업 완료 ({len(steps)}단계 실행)" if completed else f"작업 중단 ({len(steps)}단계 실행)",
                                  state="complete" if completed else "error", expanded=False)
    except Exception as error:
        _close_pending_calls(messages)
        messages.append(AIMessage(content=f"코딩 에이전트를 실행하지 못했습니다: {type(error).__name__}: {error}",
                                  response_metadata={"steps_log": list(steps)}))
        _save_task(workspace_id, task, messages)
        st.session_state.pop("coding_running_context", None)
    st.rerun()


def render_coding_page() -> None:
    try:
        state = coding_manager.load_coding_state()
    except (OSError, UnicodeError, ValueError) as error:
        st.error(f"코딩 세션을 불러올 수 없습니다: {error}")
        return

    had_running_context = bool(st.session_state.get("coding_running_context"))
    interrupted_changes = _recover_interrupted(state)
    if interrupted_changes:
        st.warning(INTERRUPT_WARNING)
    if had_running_context:
        state = coding_manager.load_coding_state()

    model_keys = list(MODEL_PROFILES) + [f"coder:{name}" for name in CODING_MODEL_CANDIDATES]
    model_keys += [f"ollama:{name}" for name in list_installed_models()]
    default_model = DEFAULT_PROFILE if DEFAULT_PROFILE in model_keys else next(iter(model_keys), "")
    st.session_state.setdefault("coding_snapshot_managers", {})
    workspace_valid = False

    with st.sidebar:
        st.divider()
        st.subheader("📁 워크스페이스 설정")
        workspaces = state["workspaces"]
        active_id = state.get("active_workspace_id")
        if workspaces:
            workspace_ids = list(workspaces)
            if active_id not in workspaces:
                active_id = workspace_ids[0]
                coding_manager.select_workspace(active_id)
            selected = st.selectbox(
                "프로젝트", workspace_ids, index=workspace_ids.index(active_id),
                format_func=lambda key: f"{workspaces[key]['name']} ({workspaces[key]['root_path']})",
                key=f"coding_project_{active_id}",
            )
            if selected != active_id:
                coding_manager.select_workspace(selected)
                st.rerun()
                return
            if st.button("프로젝트 연결 해제", use_container_width=True):
                coding_manager.remove_workspace(active_id)
                st.rerun()
                return

        workspace_input = st.text_input("새 프로젝트 폴더 경로", placeholder=r"F:\MyProject", key="coding_workspace_input")
        if st.button("+ 새 프로젝트 폴더 연결", use_container_width=True):
            try:
                if not workspace_input.strip():
                    raise ValueError("폴더 경로를 입력해 주세요.")
                coding_manager.add_or_select_workspace(workspace_input.strip())
            except (OSError, RuntimeError, ValueError) as error:
                st.error(f"작업 폴더를 적용할 수 없습니다: {error}")
            else:
                st.rerun()
                return

        if active_id in workspaces:
            workspace = workspaces[active_id]
            workspace_root = workspace["root_path"]
            workspace_valid = Path(workspace_root).is_dir()
            if not workspace_valid:
                st.error("설정된 작업 폴더를 찾을 수 없습니다. 다른 폴더를 연결해 주세요.")
            else:
                tasks = workspace["tasks"]
                task_ids = list(tasks)
                task_id = workspace["active_task_id"]
                selected_task = st.selectbox(
                    "작업 태스크", task_ids, index=task_ids.index(task_id),
                    format_func=lambda key: tasks[key]["title"], key=f"coding_task_{active_id}_{task_id}",
                )
                if selected_task != task_id:
                    coding_manager.select_task(active_id, selected_task)
                    st.rerun()
                    return
                if st.button("+ 새 작업 태스크", use_container_width=True):
                    coding_manager.create_task(active_id)
                    st.rerun()
                    return
                if st.button("현재 작업 태스크 삭제", use_container_width=True):
                    coding_manager.delete_task(active_id, task_id)
                    st.rerun()
                    return

                task = tasks[task_id]
                messages = messages_from_dict([item.get("message", item) for item in task["messages"]])
                with st.expander("📌 고정 파일 (Pinned Files)", expanded=True):
                    pinned_input = st.text_input("고정할 파일의 상대 경로", key=f"coding_pin_input_{task_id}")
                    if st.button("파일 고정", key=f"coding_pin_add_{task_id}"):
                        try:
                            if not isinstance(pinned_input, str) or not pinned_input.strip() or Path(pinned_input).is_absolute():
                                raise ValueError("워크스페이스 기준 상대 경로를 입력해 주세요.")
                            path = resolve_safe_path(workspace_root, pinned_input.strip())
                            if not path.is_file() or is_binary_or_asset(path):
                                raise ValueError("존재하는 텍스트 파일을 지정해 주세요.")
                            relative = path.relative_to(Path(workspace_root).resolve()).as_posix()
                            if relative not in task["pinned_files"]:
                                task["pinned_files"].append(relative)
                                _save_task(active_id, task, messages)
                                st.rerun()
                                return
                        except (OSError, RuntimeError, ValueError, PermissionError) as error:
                            st.error(f"파일을 고정할 수 없습니다: {error}")
                    for pinned in task["pinned_files"]:
                        if st.button(f"고정 해제: {pinned}", key=f"coding_pin_remove_{task_id}_{pinned}"):
                            task["pinned_files"].remove(pinned)
                            _save_task(active_id, task, messages)
                            st.rerun()
                            return
                if task["selected_model"].startswith("ollama:") and task["selected_model"] not in model_keys:
                    model_keys.append(task["selected_model"])
                selected_model = task["selected_model"] if task["selected_model"] in model_keys else default_model
                if model_keys:
                    selected_model = st.selectbox(
                        "코딩 모델", model_keys, index=model_keys.index(selected_model),
                        format_func=lambda key: f"{key} ({MODEL_PROFILES[key].get('name', '')})" if key in MODEL_PROFILES else key,
                        key=f"coding_model_{task_id}",
                    )
                else:
                    st.warning("사용 가능한 모델 프로필이 없습니다.")
                workflow = st.radio(
                    "워크플로우", list(WORKFLOW_LABELS),
                    index=list(WORKFLOW_LABELS).index(task["workflow_mode"]),
                    format_func=WORKFLOW_LABELS.get, key=f"coding_workflow_{task_id}",
                )
                if selected_model != task["selected_model"] or workflow != task["workflow_mode"]:
                    task["selected_model"] = selected_model
                    task["workflow_mode"] = workflow
                    _save_task(active_id, task, messages)

                managers = st.session_state.coding_snapshot_managers
                if workspace_root not in managers:
                    managers[workspace_root] = WorkspaceSnapshotManager(workspace_root)
                snapshot_manager = managers[workspace_root]
                st.caption(f"현재 프로젝트: {workspace['name']}")
                with st.expander("프로젝트 구조", expanded=True):
                    try:
                        st.code(list_project_tree(workspace_root), language=None)
                    except (OSError, RuntimeError, ValueError) as error:
                        st.error(f"프로젝트 구조를 읽을 수 없습니다: {error}")
                try:
                    diff_text = snapshot_manager.get_unified_diff()
                    if st.button("↩️ 이번 턴 변경사항 되돌리기 (Undo)", disabled=not diff_text, use_container_width=True) and diff_text:
                        restored = snapshot_manager.undo_last_turn()
                        st.success("복원된 파일: " + ", ".join(restored))
                        diff_text = snapshot_manager.get_unified_diff()
                    with st.expander("📝 현재 턴 변경 Diff 보기"):
                        if diff_text:
                            st.code(diff_text, language="diff")
                        else:
                            st.caption("현재 턴의 변경사항이 없습니다.")
                except (OSError, RuntimeError, ValueError) as error:
                    st.error(f"변경사항을 확인하거나 되돌릴 수 없습니다: {error}")

    st.title("💻 로컬 sLLM 코딩 워크스페이스")
    if not workspace_valid:
        st.info("사이드바에서 작업할 프로젝트 폴더를 먼저 지정해 주세요.")
        return

    st.success(f"연결된 샌드박스: {workspace_root}")
    if st.button("대화 초기화"):
        messages.clear()
        task["pending_plan"] = None
        _save_task(active_id, task, messages)
        st.rerun()
        return

    for message in messages:
        if isinstance(message, HumanMessage):
            with st.chat_message("user"):
                st.markdown(message.content)
        elif isinstance(message, AIMessage):
            with st.chat_message("assistant"):
                steps_log = message.response_metadata.get("steps_log")
                if steps_log:
                    with st.status(f"작업 단계 ({len(steps_log)}단계)", state="complete", expanded=False):
                        for step in steps_log:
                            _render_step(step)
                if message.content:
                    st.markdown(message.content)
                if message.response_metadata.get("verification"):
                    st.markdown(message.response_metadata["verification"])
                for call in message.tool_calls:
                    st.caption(f"도구 호출: {call['name']}")
        elif isinstance(message, ToolMessage):
            with st.expander(f"도구 결과: {message.name}"):
                st.text(message.content)

    if task["pending_plan"] and st.button("✅ 계획 승인 및 코드 수정 실행", type="primary"):
        _run_turn(workspace_root, active_id, task, messages, snapshot_manager, "act", "위 계획을 승인합니다. 계획에 따라 코드를 수정해 주세요.", approval=True)
        return

    user_input = st.chat_input("코딩 작업을 입력하세요", disabled=not bool(model_keys))
    if isinstance(user_input, str) and user_input.strip():
        phase = "act" if workflow == "auto_act" else "plan"
        _run_turn(workspace_root, active_id, task, messages, snapshot_manager, phase, user_input)