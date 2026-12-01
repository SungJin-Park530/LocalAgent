import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from config.settings import DATA_DIR, DEFAULT_PROFILE


def _state_path():
    return Path(DATA_DIR) / "coding_sessions.json"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _new_task(title):
    timestamp = _now()
    return {
        "id": str(uuid4()), "title": title, "messages": [],
        "pending_plan": None, "workflow_mode": "plan_act", "pinned_files": [],
        "selected_model": DEFAULT_PROFILE, "created_at": timestamp,
        "updated_at": timestamp,
    }


def load_coding_state() -> dict:
    try:
        with _state_path().open(encoding="utf-8") as state_file:
            state = json.load(state_file)
    except FileNotFoundError:
        return {"version": 1, "active_workspace_id": None, "workspaces": {}}
    if not isinstance(state, dict) or state.get("version") != 1 or not isinstance(state.get("workspaces"), dict):
        raise ValueError("Invalid coding session state")
    for workspace in state["workspaces"].values():
        for task in workspace.get("tasks", {}).values():
            task.setdefault("pinned_files", [])
    return state


def save_coding_state(state: dict) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix="coding_", suffix=".tmp", delete=False) as state_file:
            temporary_path = state_file.name
            json.dump(state, state_file, ensure_ascii=False, indent=2)
            state_file.flush()
            os.fsync(state_file.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)


def add_or_select_workspace(root_path: str) -> dict:
    root = Path(root_path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("Workspace must be an existing directory")
    state = load_coding_state()
    normalized = os.path.normcase(str(root))
    for workspace in state["workspaces"].values():
        if os.path.normcase(str(Path(workspace["root_path"]).expanduser().resolve())) == normalized:
            state["active_workspace_id"] = workspace["id"]
            save_coding_state(state)
            return workspace
    timestamp = _now()
    task = _new_task("기본 작업")
    workspace = {
        "id": str(uuid4()), "name": root.name or root.anchor, "root_path": str(root),
        "active_task_id": task["id"], "tasks": {task["id"]: task},
        "created_at": timestamp, "updated_at": timestamp,
    }
    state["workspaces"][workspace["id"]] = workspace
    state["active_workspace_id"] = workspace["id"]
    save_coding_state(state)
    return workspace


def select_workspace(workspace_id: str) -> None:
    state = load_coding_state()
    if workspace_id not in state["workspaces"]:
        raise KeyError(workspace_id)
    state["active_workspace_id"] = workspace_id
    save_coding_state(state)


def remove_workspace(workspace_id: str) -> None:
    state = load_coding_state()
    del state["workspaces"][workspace_id]
    if state["active_workspace_id"] == workspace_id:
        state["active_workspace_id"] = next(iter(state["workspaces"]), None)
    save_coding_state(state)


def create_task(workspace_id: str, title: str = "새 작업") -> dict:
    state = load_coding_state()
    workspace = state["workspaces"][workspace_id]
    task = _new_task(title)
    workspace["tasks"][task["id"]] = task
    workspace["active_task_id"] = task["id"]
    workspace["updated_at"] = _now()
    save_coding_state(state)
    return task


def select_task(workspace_id: str, task_id: str) -> None:
    state = load_coding_state()
    workspace = state["workspaces"][workspace_id]
    if task_id not in workspace["tasks"]:
        raise KeyError(task_id)
    workspace["active_task_id"] = task_id
    workspace["updated_at"] = _now()
    save_coding_state(state)


def delete_task(workspace_id: str, task_id: str) -> None:
    state = load_coding_state()
    workspace = state["workspaces"][workspace_id]
    del workspace["tasks"][task_id]
    if not workspace["tasks"]:
        task = _new_task("기본 작업")
        workspace["tasks"][task["id"]] = task
    if workspace["active_task_id"] == task_id:
        workspace["active_task_id"] = next(iter(workspace["tasks"]))
    workspace["updated_at"] = _now()
    save_coding_state(state)


def update_task_state(workspace_id: str, task_id: str, **updates) -> None:
    allowed = {"title", "messages", "pending_plan", "workflow_mode", "selected_model", "pinned_files"}
    if set(updates) - allowed:
        raise ValueError("Unsupported task fields")
    if "workflow_mode" in updates and updates["workflow_mode"] not in {"plan_act", "auto_act"}:
        raise ValueError("Invalid workflow mode")
    if "pinned_files" in updates and (not isinstance(updates["pinned_files"], list) or
            any(not isinstance(path, str) for path in updates["pinned_files"])):
        raise ValueError("Pinned files must be a list of paths")
    state = load_coding_state()
    workspace = state["workspaces"][workspace_id]
    task = workspace["tasks"][task_id]
    task.update(updates)
    task["updated_at"] = workspace["updated_at"] = _now()
    save_coding_state(state)