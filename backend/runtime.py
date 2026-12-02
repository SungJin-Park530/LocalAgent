from pathlib import Path
from threading import Event, Lock, RLock

from tools.coding_workspace import WorkspaceSnapshotManager, read_text_safe


class TaskCancellationRegistry:
    def __init__(self):
        self._events: dict[str, Event] = {}
        self._lock = Lock()

    def register(self, key: str) -> Event:
        with self._lock:
            if key in self._events:
                raise ValueError("An execution is already running")
            event = Event()
            self._events[key] = event
            return event

    def get(self, key: str) -> Event | None:
        with self._lock:
            return self._events.get(key)

    def release(self, key: str, event: Event) -> None:
        with self._lock:
            if self._events.get(key) is event:
                del self._events[key]


class CodingRuntimeManager:
    def __init__(self):
        self._managers: dict[str, WorkspaceSnapshotManager] = {}
        self._locks: dict[str, Lock] = {}
        self._lock = RLock()

    def get_workspace_lock(self, workspace_id: str):
        with self._lock:
            return self._locks.setdefault(workspace_id, Lock())

    def get_snapshot_manager(self, workspace_id: str, root_path: str) -> WorkspaceSnapshotManager:
        with self._lock:
            root = Path(root_path).resolve()
            manager = self._managers.get(workspace_id)
            if manager is not None and manager.workspace_root != root:
                raise ValueError("Workspace root has changed")
            if manager is None:
                manager = WorkspaceSnapshotManager(root)
                self._managers[workspace_id] = manager
            return manager

    def get_file_diffs(self, workspace_id: str) -> list[dict[str, str]]:
        with self._lock:
            manager = self._managers.get(workspace_id)
            if manager is None:
                return []
            changes = []
            for relative in manager.get_modified_files():
                snapshot = manager._snapshots[Path(relative)]
                path = manager.workspace_root / relative
                modified = read_text_safe(manager.workspace_root, relative).content if path.exists() else ""
                changes.append({"file_path": relative, "original": snapshot.content, "modified": modified})
            return changes

    def discard(self, workspace_id: str) -> None:
        with self._lock:
            self._managers.pop(workspace_id, None)


coding_runtime = CodingRuntimeManager()
cancellation_registry = TaskCancellationRegistry()
coding_state_lock = RLock()
room_state_lock = RLock()