# 스트림릿 페이지 코드

import uuid
import streamlit as st
from config.settings import MODEL_PROFILES, DEFAULT_PROFILE
from engine import delete_room_checkpoint, run_agent_engine
from prompt_loader import get_available_custom_prompts, get_available_personas
from room_manager import (
    get_available_tool_keys,
    load_room_state,
    save_room_state,
    get_tool_schemas_for_prompt_tools,
)




def render_chat_page() -> None:
    # ==========================================
    # 1. 세션 상태 초기화
    # ==========================================
    if "rooms" not in st.session_state:
        restored_state = load_room_state()
        st.session_state.rooms = restored_state["rooms"]
        st.session_state.active_room_id = restored_state["active_room_id"]

    if "is_generating" not in st.session_state:
        st.session_state.is_generating = False

    # 방 목록 키 안전 조회
    room_keys = list(st.session_state.rooms.keys())

    # active_room_id 초기화 및 유효성 보정 (빈 딕셔너리일 때 [0] 접근 방지)
    if "active_room_id" not in st.session_state or st.session_state.active_room_id not in room_keys:
        st.session_state.active_room_id = room_keys[0] if room_keys else None

    # ==========================================
    # 2. 다이얼로그 모달
    # ==========================================
    @st.dialog("➕ 새 채팅방 만들기")
    def create_room_dialog():
        room_name = st.text_input("방 이름", placeholder="예: 만화 수다방, 코드 리뷰방")
        personas = get_available_personas()
        persona_labels = {persona["key"]: persona["display"] for persona in personas}
        no_persona = "선택 안 함 (중립 톤)"
        persona_options = [no_persona, *persona_labels]
        selected_persona_option = st.selectbox(
            "페르소나",
            options=persona_options,
            format_func=lambda key: no_persona if key == no_persona else persona_labels[key],
            key="new_room_persona",
        )
        custom_prompts = get_available_custom_prompts()
        custom_prompt_options = [None, *custom_prompts]
        selected_custom_prompt_option = st.selectbox(
            "커스텀 프롬프트",
            options=custom_prompt_options,
            format_func=lambda filename: "선택 안 함" if filename is None else filename,
            key="new_room_custom_prompt",
        )
        selected_tools = st.multiselect(
            "작업 도구",
            options=get_available_tool_keys(),
            key="new_room_prompt_tools",
        )

        col1, col2 = st.columns(2)
        with col1:
            if st.button("생성하기", type="primary", use_container_width=True):
                if not room_name.strip():
                    st.error("방 이름을 입력해주세요.")
                else:
                    new_room_id = f"room_{uuid.uuid4().hex[:8]}"
                    persona = (
                        None if selected_persona_option == no_persona
                        else selected_persona_option
                    )
                    st.session_state.rooms[new_room_id] = {
                        "name": room_name.strip(),
                        "thread_id": new_room_id,
                        "persona": persona,
                        "custom_prompt": selected_custom_prompt_option,
                        "selected_tools": selected_tools,
                        "tools": get_tool_schemas_for_prompt_tools(selected_tools),
                        "messages": [],
                        "context": {},
                    }
                    st.session_state.active_room_id = new_room_id
                    save_room_state(
                        st.session_state.rooms,
                        st.session_state.active_room_id,
                    )
                    st.rerun()

        with col2:
            if st.button("취소", use_container_width=True):
                st.rerun()

    @st.dialog("⚠️ 대화 내역 초기화")
    def confirm_clear_dialog(room_id: str):
        target_name = st.session_state.rooms[room_id]["name"]
        st.write(f"정말로 **{target_name}**의 대화 내역을 모두 삭제하시겠습니까?")
        st.caption("대화 기록만 삭제되며 방 설정은 유지됩니다.")

        col1, col2 = st.columns(2)
        with col1:
            if st.button("삭제 확인", type="primary", use_container_width=True):
                room = st.session_state.rooms[room_id]
                delete_room_checkpoint(str(room.get("thread_id") or room_id))
                st.session_state.rooms[room_id]["messages"] = []
                save_room_state(
                    st.session_state.rooms,
                    st.session_state.active_room_id,
                )
                st.rerun()
        with col2:
            if st.button("취소", use_container_width=True):
                st.rerun()

    @st.dialog("🗑️ 채팅방 삭제")
    def confirm_delete_room_dialog(room_id: str):
        target_name = st.session_state.rooms[room_id]["name"]
        st.write(f"정말로 **{target_name}**을(를) 완전히 삭제하시겠습니까?")
        st.caption("방에 포함된 모든 대화 기록과 설정이 사라지며 되돌릴 수 없습니다.")

        col1, col2 = st.columns(2)
        with col1:
            if st.button("삭제 확인", type="primary", use_container_width=True):
                room = st.session_state.rooms[room_id]
                delete_room_checkpoint(str(room.get("thread_id") or room_id))
                del st.session_state.rooms[room_id]
                
                remaining_keys = list(st.session_state.rooms.keys())
                st.session_state.active_room_id = remaining_keys[0] if remaining_keys else None
                save_room_state(
                    st.session_state.rooms,
                    st.session_state.active_room_id,
                )
                st.rerun()
                
        with col2:
            if st.button("취소", use_container_width=True):
                st.rerun()

    # ==========================================
    # 3. 사이드바 제어 패널
    # ==========================================
    with st.sidebar:
        if st.button("➕ 새 채팅방 만들기", use_container_width=True, disabled=st.session_state.is_generating):
            create_room_dialog()

        st.divider()

        room_keys = list(st.session_state.rooms.keys())

        # 방이 1개 이상 존재할 때만 방 선택 라디오 및 액션 노출
        if room_keys:
            # 안전한 인덱스 바인딩
            if st.session_state.active_room_id not in room_keys:
                st.session_state.active_room_id = room_keys[0]
                
            current_index = room_keys.index(st.session_state.active_room_id)

            selected_room = st.radio(
                "채팅방 목록",
                options=room_keys,
                index=current_index,
                format_func=lambda r_id: st.session_state.rooms[r_id]["name"],
                disabled=st.session_state.is_generating
            )

            if selected_room != st.session_state.active_room_id:
                st.session_state.active_room_id = selected_room
                save_room_state(
                    st.session_state.rooms,
                    st.session_state.active_room_id,
                )
                st.rerun()

            st.divider()

            # 모델 프로필 선택
            selectable_model_keys = [
                key for key, profile in MODEL_PROFILES.items()
                if not profile.get("internal")
            ]
            selected_model_key = st.selectbox(
                "사용할 모델",
                options=selectable_model_keys,
                index=selectable_model_keys.index(DEFAULT_PROFILE) if DEFAULT_PROFILE in selectable_model_keys else 0,
                format_func=lambda k: f"{k} ({MODEL_PROFILES[k].get('name')})",
                disabled=st.session_state.is_generating
            )

            desc = MODEL_PROFILES[selected_model_key].get("description", "")
            if desc:
                st.caption(f"💡 {desc}")

            st.divider()

            # 방 대화 비우기 & 방 자체 삭제
            col_clear, col_del = st.columns(2)
            with col_clear:
                if st.button("🧹 대화 비우기", use_container_width=True, disabled=st.session_state.is_generating):
                    confirm_clear_dialog(st.session_state.active_room_id)
            with col_del:
                if st.button("🗑️ 방 삭제", type="secondary", use_container_width=True, disabled=st.session_state.is_generating):
                    confirm_delete_room_dialog(st.session_state.active_room_id)
        else:
            st.info("생성된 채팅방이 없습니다.")

    # ==========================================
    # 4. 메인 채팅 영역
    # ==========================================

    # 방이 전혀 없을 때 (Empty State)
    if not st.session_state.rooms or not st.session_state.active_room_id:
        st.info("💬 활성화된 채팅방이 없습니다.")
        st.markdown(
            """
            좌측 사이드바의 **[➕ 새 채팅방 만들기]** 버튼을 눌러 원하는 프롬프트와 도구를 장착한 새 채팅방을 생성해 보세요!
            """
        )
        st.stop()  # 이후 채팅 렌더링 및 chat_input 실행 중단

    # 방이 존재하면 정상적으로 active_room 추출 후 기존 로직 진행
    active_room = st.session_state.rooms[st.session_state.active_room_id]

    # 1) 헤더 및 설정 팝오버 배치 (가로 2단 컬럼)
    col_title, col_settings = st.columns([0.85, 0.15])

    with col_title:
        st.subheader(active_room["name"])

    with col_settings:
        with st.popover("⚙️ 방 설정", use_container_width=True):
            st.markdown(f"#### ⚙️ `{active_room['name']}` 상세")
            st.caption("이 방의 페르소나와 작업 도구를 설정합니다.")
            st.divider()

            personas = get_available_personas()
            persona_labels = {persona["key"]: persona["display"] for persona in personas}
            no_persona = "선택 안 함 (중립 톤)"
            persona_options = [no_persona, *persona_labels]
            current_persona = active_room.get("persona")
            if current_persona not in persona_labels:
                current_persona = no_persona
            selected_persona_option = st.selectbox(
                "페르소나",
                options=persona_options,
                index=persona_options.index(current_persona),
                format_func=lambda key: no_persona if key == no_persona else persona_labels[key],
                disabled=st.session_state.is_generating,
                key=f"persona_{st.session_state.active_room_id}",
            )
            custom_prompts = get_available_custom_prompts()
            custom_prompt_options = [None, *custom_prompts]
            current_custom_prompt = active_room.get("custom_prompt")
            if current_custom_prompt not in custom_prompts:
                current_custom_prompt = None
            selected_custom_prompt_option = st.selectbox(
                "커스텀 프롬프트",
                options=custom_prompt_options,
                index=custom_prompt_options.index(current_custom_prompt),
                format_func=lambda filename: "선택 안 함" if filename is None else filename,
                disabled=st.session_state.is_generating,
                key=f"custom_prompt_{st.session_state.active_room_id}",
            )
            selected_tool_keys = get_available_tool_keys()
            selected_tools = st.multiselect(
                "작업 도구",
                options=selected_tool_keys,
                default=[
                    key for key in active_room.get("selected_tools", [])
                    if key in selected_tool_keys
                ],
                disabled=st.session_state.is_generating,
                key=f"tools_{st.session_state.active_room_id}",
            )
            active_room["persona"] = (
                None if selected_persona_option == no_persona
                else selected_persona_option
            )
            active_room["custom_prompt"] = selected_custom_prompt_option
            active_room["selected_tools"] = selected_tools
            active_room["tools"] = get_tool_schemas_for_prompt_tools(selected_tools)
            active_room.setdefault("thread_id", st.session_state.active_room_id)
            save_room_state(
                st.session_state.rooms,
                st.session_state.active_room_id,
            )

            st.divider()

            # 도구 목록 표시 (함수명 및 메타데이터 추출)
            tools_count = len(active_room["tools"])
            st.markdown(f"**🛠️ 장착된 도구 ({tools_count}개)**")
            if active_room["tools"]:
                for tool in active_room["tools"]:
                    func_info = tool.get("function", {})
                    func_name = func_info.get("name", "알 수 없는 도구")
                    func_desc = func_info.get("description", "설명 없음")
                    
                    # 도구명과 설명을 깔끔하게 리스트 형태로 렌더링
                    st.markdown(f"- **`{func_name}`**")
                    st.caption(f"  └ {func_desc}")
            else:
                st.caption("장착된 도구가 없습니다.")

    st.divider()

    # 대화 히스토리 출력
    for msg in active_room["messages"]:
        if msg.get("type") == "tool_result":
            with st.chat_message("assistant"):
                with st.expander(f"도구 결과: `{msg['name']}`", expanded=False):
                    st.text(msg["content"])
            continue

        with st.chat_message(msg["role"]):
            blocks = msg.get("blocks")
            if msg["role"] == "assistant" and isinstance(blocks, list):
                for block in blocks:
                    block_type = block.get("type")
                    if block_type == "think":
                        with st.expander("💭 추론 과정", expanded=False):
                            st.markdown(block.get("content", ""))
                    elif block_type == "tool":
                        tool_name = block.get("name", "도구")
                        with st.expander(f"🛠️ 도구 실행: `{tool_name}`", expanded=False):
                            if block.get("args"):
                                st.json(block["args"])
                            if block.get("result"):
                                st.text(block["result"])
                    elif block_type == "text":
                        st.markdown(block.get("content", ""))
            else:
                st.markdown(msg.get("content", ""))

    # 입력 인터페이스
    user_input = st.chat_input(
        "모델이 답변 중입니다..." if st.session_state.is_generating else "메시지를 입력하세요...",
        disabled=st.session_state.is_generating
    )

    if user_input:
        st.session_state.is_generating = True

        # 1. 사용자 메시지 기록 및 렌더링
        active_room["messages"].append({"role": "user", "content": user_input})
        with st.chat_message("user"):
            st.markdown(user_input)

        # 2. 모델 응답 스트림 수신
        with st.chat_message("assistant"):
            assistant_message = {"role": "assistant", "blocks": []}
            active_room["messages"].append(assistant_message)
            render_state = {
                "type": None,
                "block": None,
                "placeholder": None,
                "tool_result_placeholder": None,
            }

            def begin_block(block_type: str, block: dict) -> None:
                assistant_message["blocks"].append(block)
                render_state["type"] = block_type
                render_state["block"] = block
                render_state["placeholder"] = None
                render_state["tool_result_placeholder"] = None

                if block_type == "think":
                    with st.expander("💭 추론 과정", expanded=True):
                        render_state["placeholder"] = st.empty()
                elif block_type == "text":
                    render_state["placeholder"] = st.empty()
                elif block_type == "tool":
                    tool_name = block.get("name", "도구")
                    with st.expander(f"🛠️ 도구 실행: `{tool_name}`", expanded=True):
                        if block.get("args"):
                            st.json(block["args"])
                        render_state["tool_result_placeholder"] = st.empty()

            def append_stream_text(block_type: str, content: str) -> None:
                if not content:
                    return
                if render_state["type"] != block_type:
                    begin_block(block_type, {"type": block_type, "content": content})
                else:
                    render_state["block"]["content"] += content
                render_state["placeholder"].markdown(
                    render_state["block"]["content"]
                )

            try:
                # 컨텍스트 객체 확보 (키가 없을 경우 빈 딕셔너리로 초기화)
                room_context = active_room.setdefault("context", {})
                room_context["room_id"] = active_room.get(
                    "thread_id", st.session_state.active_room_id
                )

                generator = run_agent_engine(
                    user_message=user_input,
                    selected_persona=active_room.get("persona"),
                    selected_tools=active_room.get("selected_tools", []),
                    selected_custom_prompt=active_room.get("custom_prompt"),
                    profile_key=selected_model_key,
                    room_context=room_context  # <-- context 전달
                )

                for event in generator:
                    event_type = event["type"]
                    if event_type == "tool_start":
                        begin_block("tool", {
                            "type": "tool",
                            "name": event["name"],
                            "args": event.get("args", {}),
                            "result": "",
                        })
                    elif event["type"] == "tool_end":
                        current_block = render_state["block"]
                        if (
                            render_state["type"] != "tool"
                            or current_block.get("name") != event["name"]
                        ):
                            begin_block("tool", {
                                "type": "tool",
                                "name": event["name"],
                                "args": {},
                                "result": "",
                            })
                        current_block = render_state["block"]
                        current_block["result"] = event["result"]
                        render_state["tool_result_placeholder"].text(event["result"])
                    elif event_type in {"think", "thinking_chunk"}:
                        append_stream_text("think", event["content"])
                    elif event_type in {"text", "text_chunk"}:
                        append_stream_text("text", event["content"])
                    elif event_type == "thinking_limit_reached":
                        append_stream_text(
                            "think", f"\n\n[{event['content'].strip()}]"
                        )
            finally:
                st.session_state.is_generating = False
                save_room_state(
                    st.session_state.rooms,
                    st.session_state.active_room_id,
                )

        # 3. 완료 후 화면 리셋
        st.rerun()
