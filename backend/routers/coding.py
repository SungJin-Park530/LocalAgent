import ast
from pathlib import Path
from threading import Lock
from typing import Literal

import anyio
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, message_to_dict, messages_from_dict
from pydantic import BaseModel, Field

import coding_manager
from backend.runtime import cancellation_registry, coding_runtime, coding_state_lock
from backend.sse import format_sse_event
from coding_engine import stream_coding_agent
from tools.coding_workspace import ASSET_EXTENSIONS, is_binary_or_asset, list_project_tree, read_text_safe, resolve_safe_path, write_text_safe


router = APIRouter(prefix="/api/coding", tags=["coding"])


class WorkspaceCreate(BaseModel):
    root_path: str = Field(min_length=1)


class TaskCreate(BaseModel):
    title: str = Field(default="새 작업", min_length=1)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1)
    pinned_files: list[str] | None = None
    workflow_mode: Literal["plan_act", "auto_act"] | None = None
    selected_model: str | None = Field(default=None, min_length=1)


class FileWrite(BaseModel):
    path: str = Field(min_length=1)
    content: str


class RunRequest(BaseModel):
    prompt: str = Field(min_length=1)
    phase: Literal["plan", "act"]
    approve_plan: bool = False


def _workspace(workspace_id: str) -> dict:
    with coding_state_lock:
        workspace = coding_manager.load_coding_state()["workspaces"].get(workspace_id)
    if workspace is None:
        raise HTTPException(404, "Workspace not found")
    return workspace


def _task(workspace: dict, task_id: str) -> dict:
    task = workspace["tasks"].get(task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    return task


def _workspace_lock(workspace_id: str):
    lock = coding_runtime.get_workspace_lock(workspace_id)
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "Workspace is busy")
    return lock


def _saved_messages(messages: list) -> list[dict]:
    return [
        {"role": {"human": "user", "ai": "assistant"}.get(message.type, message.type),
         "content": message.content, "message": message_to_dict(message),
         **({"steps_log": message.response_metadata["steps_log"]}
            if isinstance(message, AIMessage) and "steps_log" in message.response_metadata else {})}
        for message in messages
    ]


def _close_pending_calls(messages: list) -> None:
    pending = {}
    for message in messages:
        if isinstance(message, AIMessage):
            pending.update({call["id"]: call["name"] for call in message.tool_calls})
        elif isinstance(message, ToolMessage):
            pending.pop(message.tool_call_id, None)
    for call_id, name in pending.items():
        messages.append(ToolMessage(content="[Error] Execution interrupted", name=name, tool_call_id=call_id, status="error"))


class CodingStream:
    def __init__(self, iterator, cancel_event, close_unstarted):
        self.iterator = iterator
        self.cancel_event = cancel_event
        self.close_unstarted = close_unstarted
        self.started = False
        self.closed = False
        self.lock = Lock()

    def __iter__(self):
        return self

    def __next__(self):
        with self.lock:
            self.started = True
            return next(self.iterator)

    def close(self):
        with self.lock:
            if not self.closed:
                self.closed = True
                if self.started:
                    self.iterator.close()
                else:
                    self.close_unstarted()


class CodingStreamingResponse(StreamingResponse):
    def __init__(self, stream):
        self.stream = stream
        super().__init__(stream, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.stream.cancel_event.set()
            with anyio.CancelScope(shield=True):
                await anyio.to_thread.run_sync(self.stream.close)


@router.get("/state")
def get_state():
    with coding_state_lock:
        return coding_manager.load_coding_state()


@router.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceCreate):
    try:
        with coding_state_lock:
            return coding_manager.add_or_select_workspace(body.root_path)
    except (ValueError, OSError) as error:
        raise HTTPException(400, str(error)) from error


@router.delete("/workspaces/{workspace_id}")
def delete_workspace(workspace_id: str):
    lock = _workspace_lock(workspace_id)
    try:
        with coding_state_lock:
            _workspace(workspace_id)
            coding_manager.remove_workspace(workspace_id)
            coding_runtime.discard(workspace_id)
        return {"deleted": workspace_id}
    finally:
        lock.release()


@router.post("/workspaces/{workspace_id}/tasks", status_code=201)
def create_task(workspace_id: str, body: TaskCreate):
    with coding_state_lock:
        _workspace(workspace_id)
        return coding_manager.create_task(workspace_id, body.title)


@router.patch("/workspaces/{workspace_id}/tasks/{task_id}")
def update_task(workspace_id: str, task_id: str, body: TaskUpdate):
    lock = _workspace_lock(workspace_id)
    try:
        with coding_state_lock:
            workspace = _workspace(workspace_id)
            _task(workspace, task_id)
            updates = body.model_dump(exclude_unset=True)
            if any(value is None for value in updates.values()):
                raise HTTPException(422, "Task fields cannot be null")
            for path in updates.get("pinned_files", []):
                try:
                    if not path or Path(path).is_absolute():
                        raise ValueError("Pinned files must use relative paths")
                    target = resolve_safe_path(workspace["root_path"], path)
                    if not target.is_file() or is_binary_or_asset(target):
                        raise ValueError("Pinned file must be an existing text file")
                except (OSError, ValueError, PermissionError) as error:
                    raise HTTPException(400, str(error)) from error
            coding_manager.update_task_state(workspace_id, task_id, **updates)
            return _task(_workspace(workspace_id), task_id)
    finally:
        lock.release()


@router.delete("/workspaces/{workspace_id}/tasks/{task_id}")
def delete_task(workspace_id: str, task_id: str):
    lock = _workspace_lock(workspace_id)
    try:
        with coding_state_lock:
            _task(_workspace(workspace_id), task_id)
            coding_manager.delete_task(workspace_id, task_id)
        return {"deleted": task_id}
    finally:
        lock.release()


@router.get("/workspaces/{workspace_id}/tree")
def get_tree(workspace_id: str):
    workspace = _workspace(workspace_id)
    try:
        return {"tree": list_project_tree(workspace["root_path"])}
    except (OSError, ValueError) as error:
        raise HTTPException(400, str(error)) from error


@router.get("/workspaces/{workspace_id}/file")
def get_file(workspace_id: str, path: str = Query(min_length=1)):
    workspace = _workspace(workspace_id)
    try:
        text = read_text_safe(workspace["root_path"], path)
        if text.encoding is None:
            raise ValueError("File is binary or an asset")
        return {"path": path, "content": text.content, "line_count": len(text.content.splitlines())}
    except FileNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    except (OSError, ValueError, PermissionError) as error:
        raise HTTPException(400, str(error)) from error


@router.put("/workspaces/{workspace_id}/file")
def put_file(workspace_id: str, body: FileWrite):
    lock = _workspace_lock(workspace_id)
    try:
        workspace = _workspace(workspace_id)
        root = workspace["root_path"]
        try:
            target = resolve_safe_path(root, body.path)
            if target.suffix.lower() in ASSET_EXTENSIONS:
                raise ValueError("File is binary or an asset")
            if target.suffix.lower() == ".py":
                ast.parse(body.content, filename=body.path)
            if not target.parent.is_dir():
                raise ValueError("Parent directory does not exist")
            if target.exists() and is_binary_or_asset(target):
                raise ValueError("File is binary or an asset")
            manager = coding_runtime.get_snapshot_manager(workspace_id, root)
            manager.begin_turn()
            manager.capture_before_write(body.path)
            write_text_safe(root, body.path, body.content)
            return {"path": body.path, "line_count": len(body.content.splitlines())}
        except (OSError, ValueError, PermissionError, SyntaxError, UnicodeError) as error:
            raise HTTPException(400, str(error)) from error
    finally:
        lock.release()


@router.get("/workspaces/{workspace_id}/diff")
def get_diff(workspace_id: str):
    lock = _workspace_lock(workspace_id)
    try:
        workspace = _workspace(workspace_id)
        manager = coding_runtime.get_snapshot_manager(workspace_id, workspace["root_path"])
        return {"unified_diff": manager.get_unified_diff(), "files": coding_runtime.get_file_diffs(workspace_id)}
    finally:
        lock.release()


@router.post("/workspaces/{workspace_id}/undo")
def undo(workspace_id: str):
    lock = _workspace_lock(workspace_id)
    try:
        workspace = _workspace(workspace_id)
        manager = coding_runtime.get_snapshot_manager(workspace_id, workspace["root_path"])
        return {"restored": manager.undo_last_turn()}
    finally:
        lock.release()


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: str):
    event = cancellation_registry.get("coding:" + task_id)
    if event is None:
        raise HTTPException(404, "Task is not running")
    event.set()
    return {"cancel_requested": True}


@router.post("/workspaces/{workspace_id}/tasks/{task_id}/run")
def run_task(workspace_id: str, task_id: str, body: RunRequest):
    lock = _workspace_lock(workspace_id)
    key = "coding:" + task_id
    try:
        with coding_state_lock:
            workspace = _workspace(workspace_id)
            task = _task(workspace, task_id)
            if body.approve_plan and (body.phase != "act" or not task.get("pending_plan")):
                raise HTTPException(400, "Approval requires an existing plan and act phase")
            messages = messages_from_dict([item.get("message", item) for item in task["messages"]])
            messages.append(HumanMessage(content=body.prompt))
            manager = coding_runtime.get_snapshot_manager(workspace_id, workspace["root_path"])
            event = cancellation_registry.register(key)
            try:
                coding_manager.update_task_state(workspace_id, task_id, messages=_saved_messages(messages), pending_plan=None)
            except BaseException:
                cancellation_registry.release(key, event)
                raise
    except BaseException:
        lock.release()
        raise

    def finish(completed, steps, pending_plan):
        try:
            if not completed:
                _close_pending_calls(messages)
                messages.append(AIMessage(content="[Execution interrupted]", response_metadata={"steps_log": list(steps)}))
            with coding_state_lock:
                coding_manager.update_task_state(workspace_id, task_id, messages=_saved_messages(messages), pending_plan=pending_plan)
        finally:
            cancellation_registry.release(key, event)
            lock.release()

    def generate():
        steps = []
        pending_plan = None
        completed = False
        iterator = None
        try:
            iterator = iter(stream_coding_agent(messages, workspace["root_path"], body.phase, manager,
                                               task["selected_model"], pinned_files=task.get("pinned_files", [])))
            while not event.is_set():
                try:
                    item = next(iterator)
                except StopIteration:
                    break
                message = item.get("message")
                if message is not None:
                    messages.append(message)
                kind = item["type"]
                if kind == "tool_start":
                    steps.append({"step": item["step"], "tool": item["tool"], "detail": item.get("detail", ""), "ok": None, "summary": ""})
                elif kind == "tool_end":
                    step = next((entry for entry in steps if entry["step"] == item["step"]), None)
                    if step is not None:
                        step.update(ok=item.get("ok"), summary=item.get("summary", ""))
                elif kind == "final":
                    steps = item.get("steps_log", steps)
                    completed = not item.get("stopped", False)
                    if messages and isinstance(messages[-1], AIMessage):
                        messages[-1].response_metadata["steps_log"] = list(steps)
                        if item.get("verification"):
                            messages[-1].response_metadata["verification"] = item["verification"]
                    if body.phase == "plan" and completed and isinstance(message, AIMessage) and not message.tool_calls and isinstance(message.content, str):
                        pending_plan = message.content or None
                if event.is_set():
                    completed = False
                    pending_plan = None
                    break
                yield format_sse_event(kind, {name: value for name, value in item.items() if name != "type"})
            if event.is_set():
                yield format_sse_event("cancelled", {"task_id": task_id})
        except Exception as error:
            yield format_sse_event("error", {"message": str(error)})
        finally:
            try:
                if iterator is not None and hasattr(iterator, "close"):
                    iterator.close()
            finally:
                finish(completed, steps, pending_plan)

    return CodingStreamingResponse(CodingStream(generate(), event, lambda: finish(False, [], None)))