import pytest


@pytest.fixture(autouse=True)
def isolate_session_storage(tmp_path, monkeypatch):
    import backend.state_store
    import coding_manager
    import room_manager

    data_dir = tmp_path / "data"
    monkeypatch.setattr(backend.state_store, "DATA_DIR", data_dir)
    monkeypatch.setattr(coding_manager, "DATA_DIR", data_dir)
    monkeypatch.setattr(room_manager, "ROOM_STATE_PATH", str(data_dir / "app_state.db"))


@pytest.fixture(autouse=True)
def isolate_global_git_config(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))