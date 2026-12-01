import pytest

import coding_manager


@pytest.fixture(autouse=True)
def isolate_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(coding_manager, "DATA_DIR", tmp_path / "data")


def test_workspace_registration_reuses_normalized_path(tmp_path):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    duplicate = coding_manager.add_or_select_workspace(str(tmp_path / "."))
    state = coding_manager.load_coding_state()
    assert workspace["id"] == duplicate["id"] == state["active_workspace_id"]
    assert len(state["workspaces"]) == 1
    assert next(iter(workspace["tasks"].values()))["title"] == "기본 작업"


def test_tasks_are_independent_and_survive_reload(tmp_path):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    workspace_id = workspace["id"]
    first_id = workspace["active_task_id"]
    second = coding_manager.create_task(workspace_id)
    coding_manager.update_task_state(workspace_id, first_id, messages=[{"role": "user", "content": "첫 질문"}], pending_plan="첫 계획")
    coding_manager.update_task_state(workspace_id, second["id"], messages=[{"role": "user", "content": "둘째 질문"}], workflow_mode="auto_act", selected_model="model")
    state = coding_manager.load_coding_state()
    restored = state["workspaces"][workspace_id]
    assert restored["active_task_id"] == second["id"]
    assert restored["tasks"][first_id]["pending_plan"] == "첫 계획"
    assert restored["tasks"][first_id]["messages"][0]["content"] == "첫 질문"
    assert restored["tasks"][second["id"]]["pending_plan"] is None
    assert restored["tasks"][second["id"]]["messages"][0]["content"] == "둘째 질문"
    assert restored["tasks"][second["id"]]["workflow_mode"] == "auto_act"
    assert restored["tasks"][second["id"]]["selected_model"] == "model"


def test_deleting_last_task_recreates_default_and_removal_preserves_folder(tmp_path):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    coding_manager.delete_task(workspace["id"], workspace["active_task_id"])
    state = coding_manager.load_coding_state()
    remaining = state["workspaces"][workspace["id"]]
    assert remaining["tasks"][remaining["active_task_id"]]["title"] == "기본 작업"
    coding_manager.remove_workspace(workspace["id"])
    assert tmp_path.is_dir()
    assert coding_manager.load_coding_state()["active_workspace_id"] is None


def test_invalid_state_is_not_silently_overwritten(tmp_path):
    state_path = tmp_path / "data" / "coding_sessions.json"
    state_path.parent.mkdir()
    state_path.write_text("{invalid", encoding="utf-8")
    with pytest.raises(ValueError):
        coding_manager.add_or_select_workspace(str(tmp_path))
    assert state_path.read_text(encoding="utf-8") == "{invalid"


def test_failed_serialization_preserves_previous_state(tmp_path):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    before = coding_manager.load_coding_state()
    with pytest.raises(TypeError):
        coding_manager.update_task_state(workspace["id"], workspace["active_task_id"], messages=[object()])
    assert coding_manager.load_coding_state() == before
    assert not list((tmp_path / "data").glob("*.tmp"))


def test_pinned_files_roundtrip_and_legacy_default(tmp_path):
    workspace = coding_manager.add_or_select_workspace(str(tmp_path))
    task_id = workspace["active_task_id"]
    assert workspace["tasks"][task_id]["pinned_files"] == []
    coding_manager.update_task_state(workspace["id"], task_id, pinned_files=["src/main.py"])
    state = coding_manager.load_coding_state()
    task = state["workspaces"][workspace["id"]]["tasks"][task_id]
    assert task["pinned_files"] == ["src/main.py"]
    del task["pinned_files"]
    coding_manager.save_coding_state(state)
    assert coding_manager.load_coding_state()["workspaces"][workspace["id"]]["tasks"][task_id]["pinned_files"] == []