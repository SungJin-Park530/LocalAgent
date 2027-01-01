import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.state_store import StateStore


def test_document_previous_content_migrates_and_tracks_changes(tmp_path):
    db_path = tmp_path / "app_state.db"
    store = StateStore(db_path)
    store.save_chat({"rooms": {"room": {"messages": []}}})
    store.write_room_workspace("room", "document", "first", "user")
    with sqlite3.connect(db_path) as connection:
        connection.execute("ALTER TABLE room_workspace DROP COLUMN previous_content")
    store = StateStore(db_path)
    assert store.get_room_workspace("room")["document"]["previous_content"] == ""
    result = store.write_room_workspace("room", "document", " second", "agent", append=True)
    assert result["document"]["previous_content"] == "first"
    assert "previous_content" not in result["memory"]
    result = store.write_room_workspace("room", "document", "first second", "user")
    assert result["document"]["previous_content"] == "first"
    with pytest.raises(ValueError):
        store.write_room_workspace("room", "document", "lost", "user", expected_version=1)
    assert store.get_room_workspace("room")["document"]["previous_content"] == "first"


def test_room_workspace_isolated_versioned_and_deleted_with_room(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"one": {"messages": []}, "two": {"messages": []}}})
    assert store.get_room_workspace("one")["memory"]["content"] == ""
    store.write_room_workspace("one", "memory", "안녕", "user", expected_version=0)
    store.write_room_workspace("one", "memory", " 세계", "agent", append=True)
    store.write_room_workspace("one", "document", "문서", "user")
    memory = store.get_room_workspace("one")["memory"]
    assert (memory["content"], memory["updated_by"], memory["version"]) == ("안녕 세계", "agent", 2)
    assert store.get_room_workspace("two")["memory"]["content"] == ""
    with pytest.raises(ValueError, match="version conflict"):
        store.write_room_workspace("one", "memory", "overwrite", "user", expected_version=1)
    store.save_chat({"rooms": {"two": {"messages": []}}})
    with store._connect() as connection:
        assert connection.execute("SELECT count(*) FROM room_workspace").fetchone()[0] == 0
    with pytest.raises(KeyError):
        store.get_room_workspace("one")


def test_workspace_concurrent_appends_do_not_lose_updates(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"room": {"messages": []}}})
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda value: store.write_room_workspace("room", "memory", str(value) + ",", "agent", append=True), range(12)))
    assert sorted(result["memory"]["version"] for result in results) == list(range(1, 13))
    assert set(store.get_room_workspace("room")["memory"]["content"].strip(",").split(",")) == {str(value) for value in range(12)}


def test_chat_roundtrip_and_unchanged_messages_are_not_rewritten(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    state = {"active_room_id": "one", "rooms": {"one": {"context": {"x": 1}, "messages": [{"role": "assistant", "blocks": [1], "tool_approval": {"id": "a"}}, {"legacy": True}]}}}
    store.save_chat(state)
    assert store.load_chat() == state
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("CREATE TABLE message_updates (msg_index INTEGER)")
        connection.execute("CREATE TABLE message_inserts (msg_index INTEGER)")
        connection.execute("CREATE TRIGGER track_message_update AFTER UPDATE ON chat_messages BEGIN INSERT INTO message_updates VALUES (NEW.msg_index); END")
        connection.execute("CREATE TRIGGER track_message_insert BEFORE INSERT ON chat_messages BEGIN INSERT INTO message_inserts VALUES (NEW.msg_index); END")
        ids = connection.execute("SELECT id FROM chat_messages ORDER BY msg_index").fetchall()
    state["rooms"]["one"]["messages"][1]["legacy"] = False
    store.save_chat(state)
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute("SELECT msg_index FROM message_updates").fetchall() == [(1,)]
        assert connection.execute("SELECT msg_index FROM message_inserts").fetchall() == [(1,)]
        assert connection.execute("SELECT id FROM chat_messages ORDER BY msg_index").fetchall() == ids
    assert store.load_chat() == state


def test_coding_roundtrip_and_cascade(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    state = {
        "version": 1, "active_workspace_id": "workspace", "extra": {"a": 1},
        "workspaces": {"workspace": {
            "id": "workspace", "active_task_id": "task", "created_at": "timestamp",
            "tasks": {"task": {
                "id": "task", "pending_plan": "plan", "pending_plan_model": "model",
                "workflow_mode": "auto_act", "pinned_files": ["a.py"], "selected_model": "model",
                "messages": [{"message": {"type": "ai", "data": {"tool_calls": [1]}}, "steps_log": [1], "diff": {"a": "b"}}],
            }},
        }},
    }
    store.save_coding(state)
    store.save_chat({"rooms": {"room": {"messages": [{"tool_approval": {"approved": False}}]}}})
    assert StateStore(store.db_path).load_coding() == state
    with store._connect() as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO chat_messages (room_id, msg_index, metadata_json) VALUES ('missing', 0, '{}')")
        connection.rollback()
        with connection:
            connection.execute("DELETE FROM coding_workspaces WHERE workspace_id='workspace'")
            connection.execute("DELETE FROM chat_rooms WHERE room_id='room'")
        for table in ("coding_tasks", "coding_messages", "chat_messages"):
            assert connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_normalized_columns_expose_application_values(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"room": {"name": "Room", "messages": [{"role": "assistant", "content": "Hello"}]}}})
    store.save_coding({"version": 1, "workspaces": {"workspace": {"name": "Project", "connected": True, "tasks": {"task": {"title": "Task", "messages": [{"role": "user", "content": "Question"}]}}}}})
    with store._connect() as connection:
        assert connection.execute("SELECT project_name, connected FROM coding_workspaces WHERE workspace_id='workspace'").fetchone() == ("Project", 1)
        assert connection.execute("SELECT role, content FROM chat_messages WHERE room_id='room'").fetchone() == ("assistant", "Hello")
        assert connection.execute("SELECT role, content FROM coding_messages WHERE task_id='task'").fetchone() == ("user", "Question")


def test_feedback_columns_migrate_existing_database(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    store.save_chat({"rooms": {"room": {"messages": [{"role": "assistant", "content": "saved"}]}}})
    store.save_coding({"version": 1, "workspaces": {"w": {"tasks": {"t": {"messages": [{"role": "assistant", "content": "code"}]}}}}})
    with sqlite3.connect(store.db_path) as connection:
        for table in ("chat_messages", "coding_messages"):
            connection.execute(f"ALTER TABLE {table} DROP COLUMN feedback")
    upgraded = StateStore(store.db_path)
    for domain, state in (("chat", upgraded.load_chat()), ("coding", upgraded.load_coding())):
        upgraded.add_message_info(state, domain)
        messages = state["rooms"]["room"]["messages"] if domain == "chat" else state["workspaces"]["w"]["tasks"]["t"]["messages"]
        assert messages[0]["id"].startswith(f"{domain}-")
        assert messages[0]["feedback"] is None
    StateStore(store.db_path)


def test_migration_is_atomic_once_only_and_preserves_sources(tmp_path):
    chat = {"active_room_id": "r", "rooms": {"r": {"thread_id": "thread", "context": {"x": 1}, "messages": [{"blocks": [1], "tool_approval": {"id": "a"}, "old": True}]}}}
    coding = {"version": 1, "active_workspace_id": "w", "workspaces": {"w": {"tasks": {"t": {"pending_plan": "plan", "messages": [{"steps_log": [1], "diff": "patch"}]}}}}}
    chat_path = tmp_path / "rooms.json"
    coding_path = tmp_path / "coding_sessions.json"
    chat_text = json.dumps(chat)
    coding_text = json.dumps(coding)
    chat_path.write_text(chat_text, encoding="utf-8")
    coding_path.write_text("{broken", encoding="utf-8")
    db_path = tmp_path / "app_state.db"
    with pytest.raises(ValueError):
        StateStore(db_path)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT count(*) FROM metadata").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM chat_rooms").fetchone()[0] == 0
    coding_path.write_text(coding_text, encoding="utf-8")
    store = StateStore(db_path)
    assert store.load_chat() == chat
    assert store.load_coding() == coding
    assert chat_path.read_text(encoding="utf-8") == chat_text
    assert coding_path.read_text(encoding="utf-8") == coding_text
    store.save_chat({"active_room_id": None, "rooms": {}})
    store.save_coding({"version": 1, "active_workspace_id": None, "workspaces": {}})
    assert StateStore(db_path).load_chat()["rooms"] == {}
    assert StateStore(db_path).load_coding()["workspaces"] == {}


@pytest.mark.parametrize("empty", ["{}", '{"rooms": {}}'])
def test_empty_migration_is_marked(tmp_path, empty):
    path = tmp_path / "rooms.json"
    path.write_text(empty, encoding="utf-8")
    db_path = tmp_path / "app_state.db"
    StateStore(db_path)
    path.write_text('{"rooms": {"later": {"messages": []}}}', encoding="utf-8")
    assert StateStore(db_path).load_chat()["rooms"] == {}


def test_serialization_failure_rolls_back_all_changes(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    before = {"version": 1, "workspaces": {"w": {"tasks": {"t": {"messages": [{"content": "original"}]}}}}}
    store.save_coding(before)
    after = {"version": 1, "workspaces": {"w": {"tasks": {"t": {"messages": [{"content": "changed"}, object()]}}}}}
    with pytest.raises(TypeError):
        store.save_coding(after)
    assert store.load_coding() == before


def test_coding_message_upserts_only_changed_rows(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    state = {"version": 1, "workspaces": {"w": {"tasks": {"t": {"messages": [{"content": "first"}, {"content": "second"}]}}}}}
    store.save_coding(state)
    with sqlite3.connect(store.db_path) as connection:
        connection.execute("CREATE TABLE message_inserts (msg_index INTEGER)")
        connection.execute("CREATE TRIGGER track_message_insert BEFORE INSERT ON coding_messages BEGIN INSERT INTO message_inserts VALUES (NEW.msg_index); END")
        ids = connection.execute("SELECT id FROM coding_messages ORDER BY msg_index").fetchall()
    state["workspaces"]["w"]["tasks"]["t"]["messages"].append({"content": "third"})
    store.save_coding(state)
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute("SELECT msg_index FROM message_inserts").fetchall() == [(2,)]
        assert connection.execute("SELECT id FROM coding_messages ORDER BY msg_index LIMIT 2").fetchall() == ids
    assert store.load_coding() == state
    state["workspaces"]["w"]["tasks"]["t"]["messages"][0]["content"] = "updated"
    store.save_coding(state)
    with sqlite3.connect(store.db_path) as connection:
        assert connection.execute("SELECT id FROM coding_messages ORDER BY msg_index LIMIT 2").fetchall() == ids
    assert store.load_coding() == state


def test_schema_columns_keys_and_constraints(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    expected = {
        "chat_rooms": {"room_id", "name", "model", "persona", "custom_prompt", "selected_tools_json", "created_at", "updated_at", "position", "extra_json"},
        "chat_messages": {"id", "room_id", "msg_index", "role", "content", "metadata_json", "created_at", "feedback"},
        "coding_workspaces": {"workspace_id", "project_name", "root_path", "connected", "active_task_id", "coding_model_config_json", "created_at", "updated_at", "position", "extra_json"},
        "coding_tasks": {"task_id", "workspace_id", "title", "created_at", "updated_at", "position", "extra_json"},
        "coding_messages": {"id", "task_id", "msg_index", "role", "content", "steps_json", "created_at", "metadata_json", "feedback"},
    }
    primary_keys = {"chat_rooms": "room_id", "chat_messages": "id", "coding_workspaces": "workspace_id", "coding_tasks": "task_id", "coding_messages": "id"}
    foreign_keys = {"chat_messages": ("chat_rooms", "room_id", "room_id"), "coding_tasks": ("coding_workspaces", "workspace_id", "workspace_id"), "coding_messages": ("coding_tasks", "task_id", "task_id")}
    with store._connect() as connection:
        for table, columns in expected.items():
            info = connection.execute(f"PRAGMA table_info({table})").fetchall()
            assert {row[1] for row in info} == columns
            assert [row[1] for row in info if row[5]] == [primary_keys[table]]
        for table, (parent, source, target) in foreign_keys.items():
            assert any(row[2:5] == (parent, source, target) and row[6] == "CASCADE" for row in connection.execute(f"PRAGMA foreign_key_list({table})"))
        for table, scope in (("chat_messages", "room_id"), ("coding_messages", "task_id")):
            indexes = connection.execute(f"PRAGMA index_list({table})").fetchall()
            assert any(index[2] and [row[2] for row in connection.execute(f"PRAGMA index_info({index[1]})")] == [scope, "msg_index"] for index in indexes)
            sql = connection.execute("SELECT sql FROM sqlite_master WHERE name=?", (table,)).fetchone()[0]
            assert "AUTOINCREMENT" in sql.upper()


def test_image_settings_upgrade_adds_tagger_model_without_losing_values(tmp_path):
    db_path = tmp_path / "app_state.db"
    with sqlite3.connect(db_path) as connection:
        connection.execute("CREATE TABLE image_settings (id INTEGER PRIMARY KEY, comfyui_url TEXT NOT NULL, comfyui_root_path TEXT NOT NULL, train_python_path TEXT NOT NULL, prompt_llm_model TEXT NOT NULL)")
        connection.execute("INSERT INTO image_settings VALUES (1, 'http://localhost:8188', 'root', 'python.exe', 'text-model')")
        connection.execute("CREATE TABLE chat_rooms (id TEXT PRIMARY KEY)")
    StateStore(db_path)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT prompt_llm_model, tagger_model FROM image_settings WHERE id=1").fetchone() == ("text-model", "")


def test_saved_columns_roundtrip_types_absence_and_order(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    chat = {"rooms": {"z": {"name": "Room", "model": 17, "persona": None, "selected_tools": ["files"], "extra": [False], "messages": [{"role": None, "content": {"parts": [1, False, None]}, "created_at": 0, "other": {"x": 1}}, {"content": "", "role": [1]}, {}]}, "a": {"name": "Other"}}}
    coding = {"version": 1, "workspaces": {"w": {"project_name": "Project", "root_path": "C:/project", "connected": True, "coding_model_config": {"act": "model"}, "tasks": {"t": {"title": "Task", "messages": [{"role": False, "content": ["hi"], "steps_log": [{"step": 1}], "steps": "separate", "other": 2}, {}]}, "empty": {}}}}}
    store.save_chat(chat)
    store.save_coding(coding)
    assert store.load_chat() == chat
    assert store.load_coding() == coding
    assert list(store.load_chat()["rooms"]) == ["z", "a"]
    assert list(store.load_coding()["workspaces"]["w"]["tasks"]) == ["t", "empty"]
    with store._connect() as connection:
        room = connection.execute("SELECT name, model, persona, selected_tools_json FROM chat_rooms WHERE room_id='z'").fetchone()
        assert room == ("Room", "17", "null", '["files"]')
        role, content, metadata = connection.execute("SELECT role, content, metadata_json FROM chat_messages WHERE room_id='z' AND msg_index=0").fetchone()
        assert json.loads(role) is None
        assert json.loads(content) == {"parts": [1, False, None]}
        assert json.loads(metadata)["extra"] == {"other": {"x": 1}}
        assert connection.execute("SELECT role, content FROM chat_messages WHERE room_id='z' AND msg_index=2").fetchone() == (None, None)
        assert connection.execute("SELECT project_name, root_path, connected FROM coding_workspaces WHERE workspace_id='w'").fetchone() == ("Project", "C:/project", 1)
        assert json.loads(connection.execute("SELECT coding_model_config_json FROM coding_workspaces WHERE workspace_id='w'").fetchone()[0]) == {"act": "model"}
        role, content, steps, metadata = connection.execute("SELECT role, content, steps_json, metadata_json FROM coding_messages WHERE task_id='t' AND msg_index=0").fetchone()
        assert json.loads(role) is False
        assert json.loads(content) == ["hi"]
        assert json.loads(steps) == [{"step": 1}]
        assert json.loads(metadata)["extra"] == {"steps": "separate", "other": 2}
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO chat_messages (room_id, msg_index, metadata_json) VALUES ('z', 0, '{}')")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO coding_messages (task_id, msg_index, metadata_json) VALUES ('t', 0, '{}')")


def test_absent_collections_are_not_invented(tmp_path):
    store = StateStore(tmp_path / "app_state.db")
    chat = {"other": 1, "rooms": {"r": {"name": None}}}
    coding = {"workspaces": {"w": {"tasks": {"t": {"title": None}}}}}
    store.save_chat(chat)
    store.save_coding(coding)
    assert store.load_chat() == chat
    assert store.load_coding() == coding
    store.save_chat({"other": 1})
    store.save_coding({"other": 2})
    assert store.load_chat() == {"other": 1}
    assert store.load_coding() == {"other": 2}


@pytest.mark.parametrize("value", [None, 0, 1, 1.5, "1", {"nested": True}, [False]])
def test_connected_non_boolean_types_roundtrip(tmp_path, value):
    store = StateStore(tmp_path / "app_state.db")
    state = {"workspaces": {"w": {"connected": value}}}
    store.save_coding(state)
    restored = store.load_coding()["workspaces"]["w"]["connected"]
    assert restored == value
    assert type(restored) is type(value)


def make_old_schema(db_path, duplicate=False):
    with sqlite3.connect(db_path) as connection:
        connection.executescript("""
            CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE chat_rooms (id TEXT PRIMARY KEY, position INTEGER NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE chat_messages (room_id TEXT NOT NULL REFERENCES chat_rooms(id) ON DELETE CASCADE, position INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (room_id, position));
            CREATE TABLE coding_workspaces (id TEXT PRIMARY KEY, position INTEGER NOT NULL, payload TEXT NOT NULL);
            CREATE TABLE coding_tasks (workspace_id TEXT NOT NULL REFERENCES coding_workspaces(id) ON DELETE CASCADE, id TEXT NOT NULL, position INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (workspace_id, id));
            CREATE TABLE coding_messages (workspace_id TEXT NOT NULL, task_id TEXT NOT NULL, position INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY (workspace_id, task_id, position), FOREIGN KEY (workspace_id, task_id) REFERENCES coding_tasks(workspace_id, id) ON DELETE CASCADE);
            INSERT INTO metadata VALUES ('migration_chat_v1', 'true'), ('migration_coding_v1', 'true'), ('chat_state', '{"active_room_id":"r"}'), ('coding_state', '{"version":1}');
            INSERT INTO chat_rooms VALUES ('r', 0, '{"name":"Old","custom":true}');
            INSERT INTO chat_messages VALUES ('r', 0, '{"content":{"x":1}}');
            INSERT INTO coding_workspaces VALUES ('w', 0, '{"project_name":"Project"}');
            INSERT INTO coding_tasks VALUES ('w', 't', 0, '{"title":"Task"}');
            INSERT INTO coding_messages VALUES ('w', 't', 0, '{"steps_log":[1]}');
        """)
        if duplicate:
            connection.execute("INSERT INTO coding_workspaces VALUES ('w2', 1, '{}')")
            connection.execute("INSERT INTO coding_tasks VALUES ('w2', 't', 0, '{}')")


def test_payload_schema_migration(tmp_path):
    db_path = tmp_path / "app_state.db"
    make_old_schema(db_path)
    store = StateStore(db_path)
    assert store.load_chat() == {"active_room_id": "r", "rooms": {"r": {"name": "Old", "custom": True, "messages": [{"content": {"x": 1}}]}}}
    assert store.load_coding() == {"version": 1, "workspaces": {"w": {"project_name": "Project", "tasks": {"t": {"title": "Task", "messages": [{"steps_log": [1]}]}}}}}
    assert StateStore(db_path).load_chat() == store.load_chat()
    with sqlite3.connect(db_path) as connection:
        assert "payload" not in {row[1] for row in connection.execute("PRAGMA table_info(chat_rooms)")}
        assert connection.execute("SELECT name FROM chat_rooms WHERE room_id='r'").fetchone() == ("Old",)


def test_payload_migration_duplicate_tasks_rolls_back(tmp_path):
    db_path = tmp_path / "app_state.db"
    make_old_schema(db_path, duplicate=True)
    with pytest.raises(ValueError, match="Duplicate task_id"):
        StateStore(db_path)
    with sqlite3.connect(db_path) as connection:
        assert "payload" in {row[1] for row in connection.execute("PRAGMA table_info(chat_rooms)")}
        assert connection.execute("SELECT count(*) FROM coding_tasks").fetchone() == (2,)
        assert connection.execute("SELECT payload FROM chat_messages").fetchone() == ('{"content":{"x":1}}',)