import json
import os
import tempfile
import subprocess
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


def _default_models(model=DEFAULT_PROFILE):
    return {"plan_model": model, "act_model": model}


def _write_project_key(root: Path, data: dict) -> None:
    path = root / ".key.tomato"
    if path.is_symlink():
        raise ValueError("Project key cannot be a symbolic link")
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=root, prefix=".key-", suffix=".tmp", delete=False) as output:
            temporary_path = output.name
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary_path, path)
    finally:
        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)


def _load_project_key(root: Path) -> dict | None:
    path = root / ".key.tomato"
    if path.is_symlink():
        raise ValueError("Project key cannot be a symbolic link")
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    if not isinstance(data, dict) or not isinstance(data.get("workspace_id"), str) or not data["workspace_id"].strip():
        raise ValueError("Invalid project key")
    models = data.get("coding_model_config")
    if not isinstance(models, dict) or any(not isinstance(models.get(key), str) or not models[key].strip() for key in ("plan_model", "act_model")):
        raise ValueError("Invalid project model configuration")
    return data


def _ensure_global_gitignore() -> None:
    result = subprocess.run(["git", "config", "--global", "--path", "--get", "core.excludesfile"], capture_output=True, text=True, check=False)
    if result.returncode not in (0, 1):
        raise OSError(result.stderr.strip() or "Could not read global Git configuration")
    configured = result.stdout.strip()
    path = Path(configured).expanduser() if configured else Path.home() / ".gitignore_global"
    if not path.is_absolute():
        path = Path.home() / path
    path.parent.mkdir(parents=True, exist_ok=True)
    contents = path.read_text(encoding="utf-8") if path.exists() else ""
    if "*.tomato" not in contents.splitlines():
        with path.open("a", encoding="utf-8", newline="") as output:
            output.write(("\n" if contents and not contents.endswith(("\n", "\r")) else "") + "*.tomato\n")
    if not configured:
        result = subprocess.run(["git", "config", "--global", "core.excludesfile", str(path)], check=False, capture_output=True, text=True)
        if result.returncode:
            raise OSError(result.stderr.strip() or "Could not update global Git configuration")


def load_coding_state() -> dict:
    try:
        with _state_path().open(encoding="utf-8") as state_file:
            state = json.load(state_file)
    except FileNotFoundError:
        return {"version": 1, "active_workspace_id": None, "workspaces": {}}
    if not isinstance(state, dict) or state.get("version") != 1 or not isinstance(state.get("workspaces"), dict):
        raise ValueError("Invalid coding session state")
    for workspace in state["workspaces"].values():
        workspace.setdefault("connected", True)
        legacy_task = workspace.get("tasks", {}).get(workspace.get("active_task_id"), {})
        workspace.setdefault("coding_model_config", _default_models(legacy_task.get("selected_model", DEFAULT_PROFILE)))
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
    project = _load_project_key(root)
    workspace = state["workspaces"].get(project["workspace_id"]) if project else None
    if workspace and workspace.get("connected") and os.path.normcase(str(Path(workspace["root_path"]).expanduser().resolve())) != normalized:
        raise ValueError("Project key is already associated with another connected workspace")
    if workspace is None:
        workspace = next((item for item in state["workspaces"].values() if os.path.normcase(str(Path(item["root_path"]).expanduser().resolve())) == normalized), None)
    _ensure_global_gitignore()
    if workspace:
        workspace["root_path"] = str(root)
        workspace["connected"] = True
        if project:
            workspace["coding_model_config"] = project["coding_model_config"]
        else:
            project = {"workspace_id": workspace["id"], "project_name": root.name or root.anchor, "created_at": workspace["created_at"], "coding_model_config": workspace["coding_model_config"]}
        if project["workspace_id"] != workspace["id"]:
            project["workspace_id"] = workspace["id"]
        _write_project_key(root, project)
        state["active_workspace_id"] = workspace["id"]
        save_coding_state(state)
        return workspace
    timestamp = _now()
    task = _new_task("기본 작업")
    workspace = {
        "id": project["workspace_id"] if project else str(uuid4()), "name": root.name or root.anchor, "root_path": str(root),
        "connected": True, "coding_model_config": project["coding_model_config"] if project else _default_models(),
        "active_task_id": task["id"], "tasks": {task["id"]: task},
        "created_at": timestamp, "updated_at": timestamp,
    }
    if project is None:
        project = {"workspace_id": workspace["id"], "project_name": workspace["name"], "created_at": timestamp, "coding_model_config": workspace["coding_model_config"]}
        _write_project_key(root, project)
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
    state["workspaces"][workspace_id]["connected"] = False
    if state["active_workspace_id"] == workspace_id:
        state["active_workspace_id"] = next((key for key, workspace in state["workspaces"].items() if workspace.get("connected")), None)
    save_coding_state(state)


def update_model_config(workspace_id: str, models: dict) -> dict:
    state = load_coding_state()
    workspace = state["workspaces"][workspace_id]
    root = Path(workspace["root_path"])
    project = _load_project_key(root)
    if project is None or project["workspace_id"] != workspace_id:
        raise ValueError("Project key is missing or does not match this workspace")
    original = project.copy()
    updated = {**project, "coding_model_config": models}
    _write_project_key(root, updated)
    workspace["coding_model_config"] = models
    workspace["updated_at"] = _now()
    try:
        save_coding_state(state)
    except Exception:
        _write_project_key(root, original)
        raise
    return workspace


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
    allowed = {"title", "messages", "pending_plan", "pending_plan_model", "workflow_mode", "selected_model", "pinned_files"}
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