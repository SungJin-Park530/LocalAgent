from threading import Lock
from uuid import uuid4
from typing import Literal

import anyio
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import room_manager
from backend.runtime import cancellation_registry, room_state_lock
from backend.sse import format_sse_event
from backend.state_store import StateStore
from backend.vram import yield_comfy_vram
from config.settings import DEFAULT_PROFILE, MODEL_PROFILES
from engine import delete_room_checkpoint, run_agent_engine
from prompt_loader import get_available_custom_prompts, get_available_personas


router = APIRouter(prefix="/api/chat", tags=["chat"])


class RoomCreate(BaseModel):
    name: str
    model: str = DEFAULT_PROFILE
    persona: str | None = None
    custom_prompt: str | None = None
    selected_tools: list[str] = Field(default_factory=list)


class RoomUpdate(BaseModel):
    name: str | None = None
    model: str | None = None
    persona: str | None = None
    custom_prompt: str | None = None
    selected_tools: list[str] | None = None


class ChatInput(BaseModel):
    message: str
    profile_key: str | None = None


class ToolApprovalInput(BaseModel):
    action: Literal["approve", "decline"]


class WorkspaceUpdate(BaseModel):
    content: str
    expected_version: int = Field(ge=0)


def _room(state: dict, room_id: str) -> dict:
    room = state["rooms"].get(room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return room


def _ensure_idle(room_id: str) -> None:
    if cancellation_registry.get("chat:" + room_id) is not None:
        raise HTTPException(status_code=409, detail="Room is generating")


def _validate_tools(selected_tools: list[str]) -> None:
    if any(tool not in room_manager.TOOL_GROUP_SCHEMAS for tool in selected_tools):
        raise HTTPException(status_code=422, detail="Unknown tool group")


def _save(state: dict) -> None:
    room_manager.save_room_state(state["rooms"], state["active_room_id"])


@router.get("/options")
def room_options():
    return {
        "default_model": DEFAULT_PROFILE,
        "model_profiles": [{"key": key, "name": profile["name"]} for key, profile in MODEL_PROFILES.items()],
        "personas": get_available_personas(),
        "custom_prompts": get_available_custom_prompts(),
    }


@router.get("/rooms")
def list_rooms():
    with room_state_lock:
        return StateStore(room_manager.ROOM_STATE_PATH).add_message_info(room_manager.load_room_state(), "chat")


@router.get("/rooms/{room_id}")
def get_room(room_id: str):
    with room_state_lock:
        state = StateStore(room_manager.ROOM_STATE_PATH).add_message_info(room_manager.load_room_state(), "chat")
        return _room(state, room_id)


@router.get("/rooms/{room_id}/workspace")
def get_workspace(room_id: str):
    try:
        return StateStore(room_manager.ROOM_STATE_PATH).get_room_workspace(room_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Room not found")


@router.put("/rooms/{room_id}/workspace/{kind}")
def update_workspace(room_id: str, kind: Literal["memory", "document"], data: WorkspaceUpdate):
    try:
        return StateStore(room_manager.ROOM_STATE_PATH).write_room_workspace(room_id, kind, data.content, "user", expected_version=data.expected_version)
    except KeyError:
        raise HTTPException(status_code=404, detail="Room not found")
    except ValueError:
        raise HTTPException(status_code=409, detail="Workspace version conflict")


@router.post("/rooms", status_code=201)
def create_room(data: RoomCreate):
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Room name is required")
    if not data.model.strip():
        raise HTTPException(status_code=422, detail="Model is required")
    _validate_tools(data.selected_tools)
    with room_state_lock:
        state = room_manager.load_room_state()
        room_id = "room_" + uuid4().hex
        room = {
            "name": name,
            "thread_id": room_id,
            "model": data.model.strip(),
            "persona": data.persona,
            "custom_prompt": data.custom_prompt,
            "selected_tools": data.selected_tools,
            "tools": room_manager.get_tool_schemas_for_prompt_tools(data.selected_tools),
            "messages": [],
            "context": room_manager.get_default_room_context(),
        }
        state["rooms"][room_id] = room
        state["active_room_id"] = room_id
        _save(state)
        return {"room_id": room_id, "room": room}


@router.patch("/rooms/{room_id}")
def update_room(room_id: str, data: RoomUpdate):
    updates = data.model_dump(exclude_unset=True)
    if "name" in updates:
        if updates["name"] is None or not updates["name"].strip():
            raise HTTPException(status_code=422, detail="Room name is required")
        updates["name"] = updates["name"].strip()
    if "selected_tools" in updates:
        if updates["selected_tools"] is None:
            raise HTTPException(status_code=422, detail="Tool groups cannot be null")
        _validate_tools(updates["selected_tools"])
    if "model" in updates:
        if updates["model"] is None or not updates["model"].strip():
            raise HTTPException(status_code=422, detail="Model is required")
        updates["model"] = updates["model"].strip()
    with room_state_lock:
        state = room_manager.load_room_state()
        room = _room(state, room_id)
        _ensure_idle(room_id)
        room.update(updates)
        if "selected_tools" in updates:
            room["tools"] = room_manager.get_tool_schemas_for_prompt_tools(room["selected_tools"])
        _save(state)
        return room


@router.delete("/rooms/{room_id}")
def delete_room(room_id: str):
    with room_state_lock:
        state = room_manager.load_room_state()
        room = _room(state, room_id)
        _ensure_idle(room_id)
        if room_id in room_manager.get_default_rooms():
            raise HTTPException(status_code=409, detail="Default rooms cannot be deleted")
        delete_room_checkpoint(str(room.get("thread_id") or room_id))
        del state["rooms"][room_id]
        if state["active_room_id"] == room_id:
            state["active_room_id"] = next(iter(state["rooms"]), None)
        _save(state)
        return {"room_id": room_id, "deleted": True}


class ChatStream:
    def __init__(self, room_id, room, message_index, message, profile_key, cancel_event):
        self.room_id = room_id
        self.room = room
        self.message_index = message_index
        self.message = message
        self.profile_key = profile_key
        self.cancel_event = cancel_event
        self.key = "chat:" + room_id
        self.blocks = []
        self.pending_tools = []
        self.tool_approval = None
        self.memory_updated = False
        self.document_updated = False
        self.generator = None
        self.closed = False
        self.lock = Lock()

    def __iter__(self):
        return self

    def _append_text(self, block_type, content):
        if not content:
            return
        if self.blocks and self.blocks[-1]["type"] == block_type:
            self.blocks[-1]["content"] += content
        else:
            self.blocks.append({"type": block_type, "content": content})

    def _record(self, event):
        event_type = event.get("type")
        if event_type == "tool_start":
            block = {"type": "tool", "name": event["name"], "args": event.get("args", {}), "result": ""}
            self.blocks.append(block)
            self.pending_tools.append(block)
        elif event_type == "tool_end":
            block = next((item for item in self.pending_tools if item["name"] == event["name"]), None)
            if block is None:
                block = {"type": "tool", "name": event["name"], "args": {}, "result": ""}
                self.blocks.append(block)
            else:
                self.pending_tools.remove(block)
            block["result"] = event.get("result", "")
        elif event_type in {"think", "thinking_chunk"}:
            self._append_text("think", event.get("content", ""))
        elif event_type in {"text", "text_chunk"}:
            self._append_text("text", event.get("content", ""))
        elif event_type == "thinking_limit_reached":
            self._append_text("think", "\n\n[" + event.get("content", "").strip() + "]")
        elif event_type == "tool_approval":
            approval = event.get("tool_approval", {})
            required = approval.get("required_tools")
            labels = approval.get("required_tool_labels")
            if (isinstance(required, list) and required and all(isinstance(tool, str) and tool in room_manager.TOOL_GROUP_SCHEMAS for tool in required)
                    and isinstance(labels, list) and len(labels) == len(required) and all(isinstance(label, str) for label in labels)):
                self.tool_approval = {"status": "pending", "required_tools": required, "required_tool_labels": labels, "original_prompt": self.message}
        elif event_type == "workspace_updated":
            self.memory_updated = self.memory_updated or bool(event.get("memory_updated"))
            self.document_updated = self.document_updated or bool(event.get("document_updated"))

    def _finish(self):
        if self.closed:
            return
        self.closed = True
        try:
            try:
                if self.generator is not None and hasattr(self.generator, "close"):
                    self.generator.close()
            finally:
                with room_state_lock:
                    state = room_manager.load_room_state()
                    room = _room(state, self.room_id)
                    response = {"role": "assistant", "blocks": self.blocks}
                    if self.memory_updated or self.document_updated:
                        response["memory_updated"] = self.memory_updated
                        response["document_updated"] = self.document_updated
                    if self.tool_approval and not self.cancel_event.is_set():
                        response["tool_approval"] = self.tool_approval
                    room["messages"][self.message_index] = response
                    room["context"] = self.room["context"]
                    _save(state)
        finally:
            with room_state_lock:
                cancellation_registry.release(self.key, self.cancel_event)

    def close(self):
        with self.lock:
            self._finish()

    def __next__(self):
        with self.lock:
            if self.closed:
                raise StopIteration
            try:
                if self.cancel_event.is_set():
                    self._finish()
                    return format_sse_event("cancelled", {})
                if self.generator is None:
                    self.generator = run_agent_engine(
                        user_message=self.message,
                        selected_persona=self.room.get("persona"),
                        selected_tools=self.room.get("selected_tools", []),
                        selected_custom_prompt=self.room.get("custom_prompt"),
                        profile_key=self.profile_key,
                        room_context=self.room["context"],
                        workspace_room_id=self.room_id,
                    )
                try:
                    event = next(self.generator)
                except StopIteration:
                    cancelled = self.cancel_event.is_set()
                    self._finish()
                    return format_sse_event("cancelled" if cancelled else "done", {})
                self._record(event)
                return format_sse_event(event["type"], event)
            except Exception as error:
                self._finish()
                return format_sse_event("error", {"detail": str(error)})


class ChatStreamingResponse(StreamingResponse):
    def __init__(self, stream: ChatStream):
        self.chat_stream = stream
        super().__init__(stream, media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.chat_stream.cancel_event.set()
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(self.chat_stream.close)


@router.post("/rooms/{room_id}/stream")
def stream_room(room_id: str, data: ChatInput):
    if not data.message.strip():
        raise HTTPException(status_code=422, detail="Message is required")
    key = "chat:" + room_id
    with room_state_lock:
        state = room_manager.load_room_state()
        room = _room(state, room_id)
        try:
            cancel_event = cancellation_registry.register(key)
        except ValueError:
            raise HTTPException(status_code=409, detail="Room is generating")
        try:
            room["context"]["room_id"] = room.get("thread_id") or room_id
            for message in room["messages"]:
                approval = message.get("tool_approval") if isinstance(message, dict) else None
                if isinstance(approval, dict) and approval.get("status") == "pending":
                    approval["status"] = "expired"
            room["messages"].append({"role": "user", "content": data.message})
            room["messages"].append({"role": "assistant", "blocks": []})
            message_index = len(room["messages"]) - 1
            _save(state)
            stream = ChatStream(room_id, room, message_index, data.message, data.profile_key or room["model"], cancel_event)
            response = ChatStreamingResponse(stream)
        except BaseException:
            cancellation_registry.release(key, cancel_event)
            raise
    yield_comfy_vram()
    return response


@router.post("/rooms/{room_id}/messages/{message_index}/tool-approval")
def decide_tool_approval(room_id: str, message_index: int, data: ToolApprovalInput):
    key = "chat:" + room_id
    with room_state_lock:
        state = room_manager.load_room_state()
        room = _room(state, room_id)
        _ensure_idle(room_id)
        if message_index < 0 or message_index >= len(room["messages"]):
            raise HTTPException(status_code=404, detail="Message not found")
        message = room["messages"][message_index]
        approval = message.get("tool_approval") if isinstance(message, dict) and message.get("role") == "assistant" else None
        if message_index != len(room["messages"]) - 1 or not isinstance(approval, dict) or approval.get("status") != "pending":
            raise HTTPException(status_code=409, detail="Approval is no longer pending")
        if data.action == "decline":
            approval["status"] = "declined"
            _save(state)
            return room
        raise HTTPException(status_code=409, detail="General chat tools are no longer available")


@router.post("/rooms/{room_id}/cancel")
def cancel_room(room_id: str):
    with room_state_lock:
        _room(room_manager.load_room_state(), room_id)
        event = cancellation_registry.get("chat:" + room_id)
        if event is None:
            raise HTTPException(status_code=409, detail="Room is not generating")
        event.set()
        return {"room_id": room_id, "cancelled": True}