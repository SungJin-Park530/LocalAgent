import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import coding_manager
    import room_manager
    from backend.main import app
    from backend.routers import chat, coding

    monkeypatch.setattr(coding_manager, "DATA_DIR", str(tmp_path / "data"))
    room_path = str(tmp_path / "data" / "app_state.db")
    load_rooms = room_manager.load_room_state
    save_rooms = room_manager.save_room_state
    monkeypatch.setattr(room_manager, "load_room_state", lambda: load_rooms(room_path))
    monkeypatch.setattr(room_manager, "save_room_state", lambda rooms, active: save_rooms(rooms, active, room_path))
    monkeypatch.setattr(chat, "delete_room_checkpoint", lambda thread_id: None)
    monkeypatch.setattr(chat, "yield_comfy_vram", lambda: {"success": True, "status": "unloaded"})
    monkeypatch.setattr(coding, "yield_comfy_vram", lambda: {"success": True, "status": "unloaded"})
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def create_workspace():
    def create(client, tmp_path):
        root = tmp_path / "workspace"
        root.mkdir()
        response = client.post("/api/coding/workspaces", json={"root_path": str(root)})
        assert response.status_code == 201
        return root, response.json()["id"]

    return create


@pytest.fixture
def parse_events():
    import json

    def parse(response):
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

    return parse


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