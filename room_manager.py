# 채팅방 관리자 코드
import json
import os
import tempfile
from tools import ALL_SCHEMAS
from tools.browser import BROWSER_SCHEMAS
from tools.files import FILES_SCHEMAS
from tools.web_shopping import WEB_SCHEMAS
from tools import TOOL_REGISTRY
from config.settings import BASE_DIR, DEFAULT_PROFILE

ROOM_STATE_PATH = os.path.join(BASE_DIR, "data", "rooms.json")

TOOL_GROUP_SCHEMAS = {
    "browser": BROWSER_SCHEMAS,
    "files": FILES_SCHEMAS,
    "web": WEB_SCHEMAS,
}


def get_available_tool_keys() -> list[str]:
    available_keys = []
    for tool_key, schemas in TOOL_GROUP_SCHEMAS.items():
        if any(
            schema.get("function", {}).get("name") in TOOL_REGISTRY
            for schema in schemas
        ):
            available_keys.append(tool_key)
    return available_keys


def get_tool_schemas_for_prompt_tools(selected_tools: list[str]) -> list[dict]:
    schemas_by_name = {
        schema["function"]["name"]: schema
        for schema in ALL_SCHEMAS
        if schema.get("function", {}).get("name")
    }
    selected_schemas = [schemas_by_name["get_current_time"]]
    included_names = {"get_current_time"}

    for tool_key in selected_tools:
        for schema in TOOL_GROUP_SCHEMAS.get(tool_key, []):
            name = schema.get("function", {}).get("name")
            if name and name not in included_names:
                selected_schemas.append(schema)
                included_names.add(name)
    return selected_schemas

def get_default_room_context() -> dict:
    """새로운 대화방을 위한 기본 세션 컨텍스트 구조 반환"""
    return {}

def get_default_rooms() -> dict:
    """
    초기 실행 시 세션에 채워둘 기본 방 템플릿입니다.
    """
    return {
        "room_chat": {
            "name": "💬 기본 잡담방",
            "thread_id": "room_chat",
            "persona": "shiki",
            "selected_tools": [],
            "tools": get_tool_schemas_for_prompt_tools([]),
            "messages": [],
            "context": get_default_room_context()
        },
        "room_agent": {
            "name": "🛠️ 파일 작업방",
            "thread_id": "room_agent",
            "persona": "shiki",
            "selected_tools": ["files"],
            "tools": get_tool_schemas_for_prompt_tools(["files"]),
            "messages": [],
            "context": get_default_room_context()
        }
    }


def _normalize_room(room_id: str, room: dict) -> dict:
    selected_tools = [
        key for key in room.get("selected_tools", [])
        if isinstance(key, str) and key in TOOL_GROUP_SCHEMAS
    ]
    messages = room.get("messages", [])
    context = room.get("context", {})
    return {
        "name": str(room.get("name") or room_id),
        "thread_id": str(room.get("thread_id") or room_id),
        "model": room.get("model") if isinstance(room.get("model"), str) and room.get("model").strip() else DEFAULT_PROFILE,
        "persona": room.get("persona"),
        "custom_prompt": room.get("custom_prompt") if isinstance(room.get("custom_prompt"), str) else None,
        "selected_tools": selected_tools,
        "tools": get_tool_schemas_for_prompt_tools(selected_tools),
        "messages": messages if isinstance(messages, list) else [],
        "context": context if isinstance(context, dict) else get_default_room_context(),
    }


def load_room_state(path: str = ROOM_STATE_PATH) -> dict:
    """Load saved rooms, then add only default rooms missing from storage."""
    saved_state = {}
    try:
        with open(path, "r", encoding="utf-8") as state_file:
            raw_state = json.load(state_file)
        if isinstance(raw_state, dict) and isinstance(raw_state.get("rooms"), dict):
            saved_state = raw_state
    except FileNotFoundError:
        pass
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        print(f"[Rooms] Saved room state unavailable; using defaults: {error}")

    defaults = get_default_rooms()
    saved_rooms = saved_state.get("rooms", {})
    rooms = {
        room_id: _normalize_room(room_id, room)
        for room_id, room in saved_rooms.items()
        if isinstance(room_id, str) and isinstance(room, dict)
    }
    for room_id, default_room in defaults.items():
        if room_id not in rooms:
            rooms[room_id] = _normalize_room(room_id, default_room)

    active_room_id = saved_state.get("active_room_id")
    if active_room_id not in rooms:
        active_room_id = next(iter(rooms), None)
    return {"rooms": rooms, "active_room_id": active_room_id}


def save_room_state(
    rooms: dict,
    active_room_id: str | None,
    path: str = ROOM_STATE_PATH,
) -> None:
    """Persist room metadata and UI messages using an atomic UTF-8 JSON write."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {
        "version": 1,
        "active_room_id": active_room_id,
        "rooms": {
            room_id: _normalize_room(room_id, room)
            for room_id, room in rooms.items()
            if isinstance(room_id, str) and isinstance(room, dict)
        },
    }
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=os.path.dirname(path),
            prefix="rooms_",
            suffix=".tmp",
            delete=False,
        ) as state_file:
            temporary_path = state_file.name
            json.dump(payload, state_file, ensure_ascii=False, indent=2)
            state_file.flush()
            os.fsync(state_file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)