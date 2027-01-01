import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from config.settings import DATA_DIR
from backend.image_defaults import DEFAULT_NEGATIVE_PROMPT, DEFAULT_POSITIVE_PREFIX


class StateStore:
    ROOM_FIELDS = {"name": "name", "model": "model", "persona": "persona", "custom_prompt": "custom_prompt", "selected_tools": "selected_tools_json", "created_at": "created_at", "updated_at": "updated_at"}
    WORKSPACE_FIELDS = {"name": "project_name", "root_path": "root_path", "connected": "connected", "active_task_id": "active_task_id", "coding_model_config": "coding_model_config_json", "created_at": "created_at", "updated_at": "updated_at"}
    TASK_FIELDS = {"title": "title", "created_at": "created_at", "updated_at": "updated_at"}
    CHAT_MESSAGE_FIELDS = {"role": "role", "content": "content", "created_at": "created_at"}
    CODING_MESSAGE_FIELDS = {**CHAT_MESSAGE_FIELDS, "steps_log": "steps_json"}

    def __init__(self, db_path=None):
        self.db_path = Path(db_path) if db_path is not None else Path(DATA_DIR) / "app_state.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            if not connection.execute("PRAGMA table_info(chat_rooms)").fetchone():
                self._create_schema(connection)
                connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._upgrade_schema(connection)
                self._create_schema(connection)
                self._seed_image_presets(connection)
                self._migrate(connection)
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(str(self.db_path), timeout=30)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
            yield connection
        finally:
            connection.close()

    @staticmethod
    def _create_schema(connection):
        statements = [
            "CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS chat_rooms (room_id TEXT PRIMARY KEY, name TEXT, model TEXT, persona TEXT, custom_prompt TEXT, selected_tools_json TEXT, created_at TEXT, updated_at TEXT, position INTEGER NOT NULL, extra_json TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS room_workspace (room_id TEXT NOT NULL REFERENCES chat_rooms(room_id) ON DELETE CASCADE, kind TEXT NOT NULL CHECK (kind IN ('memory', 'document')), content TEXT NOT NULL DEFAULT '', previous_content TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT 'user' CHECK (updated_by IN ('user', 'agent')), updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, version INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (room_id, kind))",
            "CREATE TABLE IF NOT EXISTS chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, room_id TEXT NOT NULL REFERENCES chat_rooms(room_id) ON DELETE CASCADE, msg_index INTEGER NOT NULL, role TEXT, content TEXT, metadata_json TEXT NOT NULL, created_at TEXT, feedback INTEGER DEFAULT NULL, UNIQUE (room_id, msg_index))",
            "CREATE TABLE IF NOT EXISTS coding_workspaces (workspace_id TEXT PRIMARY KEY, project_name TEXT, root_path TEXT, connected INTEGER, active_task_id TEXT, coding_model_config_json TEXT, created_at TEXT, updated_at TEXT, position INTEGER NOT NULL, extra_json TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS coding_tasks (task_id TEXT PRIMARY KEY, workspace_id TEXT NOT NULL REFERENCES coding_workspaces(workspace_id) ON DELETE CASCADE, title TEXT, created_at TEXT, updated_at TEXT, position INTEGER NOT NULL, extra_json TEXT NOT NULL)",
            "CREATE TABLE IF NOT EXISTS coding_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL REFERENCES coding_tasks(task_id) ON DELETE CASCADE, msg_index INTEGER NOT NULL, role TEXT, content TEXT, steps_json TEXT, created_at TEXT, metadata_json TEXT NOT NULL, feedback INTEGER DEFAULT NULL, UNIQUE (task_id, msg_index))",
            "CREATE TABLE IF NOT EXISTS image_settings (id INTEGER PRIMARY KEY CHECK (id = 1), comfyui_url TEXT NOT NULL DEFAULT 'http://127.0.0.1:8188', comfyui_root_path TEXT NOT NULL DEFAULT '', train_python_path TEXT NOT NULL DEFAULT '', prompt_llm_model TEXT NOT NULL DEFAULT '', tagger_model TEXT NOT NULL DEFAULT '', ui_mode TEXT NOT NULL DEFAULT 'easy' CHECK (ui_mode IN ('easy', 'advanced')), default_gen_preset TEXT NOT NULL DEFAULT 'balanced', default_train_preset TEXT NOT NULL DEFAULT 'standard', updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)",
            "CREATE TABLE IF NOT EXISTS image_generations (id INTEGER PRIMARY KEY AUTOINCREMENT, mode TEXT NOT NULL CHECK (mode IN ('txt2img', 'img2img')), prompt TEXT NOT NULL, negative_prompt TEXT NOT NULL DEFAULT '', base_prompt TEXT NOT NULL DEFAULT '', base_negative_prompt TEXT NOT NULL DEFAULT '', base_model TEXT NOT NULL DEFAULT '', loras_json TEXT NOT NULL DEFAULT '[]', width INTEGER NOT NULL, height INTEGER NOT NULL, steps INTEGER NOT NULL, cfg REAL NOT NULL, seed INTEGER NOT NULL, image_path TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)",
            "CREATE TABLE IF NOT EXISTS image_prompt_presets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, base_prompt TEXT NOT NULL DEFAULT '', base_negative_prompt TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)",
            "CREATE TABLE IF NOT EXISTS trained_loras (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, file_path TEXT NOT NULL, trigger_word TEXT NOT NULL DEFAULT '', base_model TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)",
        ]
        for statement in statements:
            connection.execute(statement)

    def get_room_workspace(self, room_id):
        with self._connect() as connection:
            if not connection.execute("SELECT 1 FROM chat_rooms WHERE room_id=?", (room_id,)).fetchone():
                raise KeyError(room_id)
            rows = connection.execute("SELECT kind, content, updated_by, updated_at, version, previous_content FROM room_workspace WHERE room_id=?", (room_id,)).fetchall()
        return self._workspace_from_rows(rows)

    @staticmethod
    def _workspace_from_rows(rows):
        result = {kind: {"content": "", "updated_by": "user", "updated_at": None, "version": 0} for kind in ("memory", "document")}
        result["document"]["previous_content"] = ""
        for kind, content, updated_by, updated_at, version, previous_content in rows:
            result[kind] = {"content": content, "updated_by": updated_by, "updated_at": updated_at, "version": version}
            if kind == "document":
                result[kind]["previous_content"] = previous_content
        return result

    def write_room_workspace(self, room_id, kind, content, updated_by, *, append=False, expected_version=None):
        if kind not in {"memory", "document"} or updated_by not in {"user", "agent"}:
            raise ValueError("Invalid workspace update")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if not connection.execute("SELECT 1 FROM chat_rooms WHERE room_id=?", (room_id,)).fetchone():
                raise KeyError(room_id)
            row = connection.execute("SELECT content, version FROM room_workspace WHERE room_id=? AND kind=?", (room_id, kind)).fetchone()
            old_content, version = row if row else ("", 0)
            if expected_version is not None and version != expected_version:
                raise ValueError("Workspace version conflict")
            new_content = old_content + content if append else content
            connection.execute("INSERT INTO room_workspace (room_id, kind, content, previous_content, updated_by, updated_at, version) VALUES (?, ?, ?, '', ?, strftime('%Y-%m-%dT%H:%M:%fZ','now'), ?) ON CONFLICT(room_id, kind) DO UPDATE SET previous_content=CASE WHEN excluded.kind='document' AND room_workspace.content IS NOT excluded.content THEN room_workspace.content ELSE room_workspace.previous_content END, content=excluded.content, updated_by=excluded.updated_by, updated_at=excluded.updated_at, version=excluded.version", (room_id, kind, new_content, updated_by, version + 1))
            rows = connection.execute("SELECT kind, content, updated_by, updated_at, version, previous_content FROM room_workspace WHERE room_id=?", (room_id,)).fetchall()
            connection.commit()
        return self._workspace_from_rows(rows)

    @staticmethod
    def _encode(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def _pack(cls, obj, fields, nested=()):
        if not isinstance(obj, dict):
            raise TypeError("State entries must be dictionaries")
        extra = {key: value for key, value in obj.items() if key not in fields and key not in nested}
        encoded = []
        values = {}
        for key, column in fields.items():
            if key not in obj:
                values[column] = None
            elif key == "connected" and isinstance(obj[key], bool):
                values[column] = int(obj[key])
                encoded.append(key)
            elif key == "connected":
                values[column] = None
                extra[key] = obj[key]
            elif column.endswith("_json") or not isinstance(obj[key], str):
                values[column] = cls._encode(obj[key])
                encoded.append(key)
            else:
                values[column] = obj[key]
        envelope = {"extra": extra, "encoded": encoded, "nested": [key for key in nested if key in obj]}
        return values, cls._encode(envelope)

    @staticmethod
    def _unpack(row, fields, envelope_column):
        envelope = json.loads(row[envelope_column])
        result = envelope["extra"]
        for key, column in fields.items():
            if key in envelope.get("absent", []):
                continue
            value = row[column]
            if value is not None:
                if key == "connected" and isinstance(value, int) and key in envelope["encoded"]:
                    result[key] = bool(value)
                else:
                    result[key] = json.loads(value) if key in envelope["encoded"] else value
        return result, envelope["nested"]

    @staticmethod
    def _upsert(connection, table, keys, values):
        columns = list(keys) + list(values)
        where = " AND ".join(f"{column}=?" for column in keys)
        existing = connection.execute(
            f"SELECT {', '.join(values)} FROM {table} WHERE {where}", tuple(keys.values())
        ).fetchone()
        if existing == tuple(values.values()):
            return
        conflict = ", ".join(keys)
        updates = ", ".join(f"{column}=excluded.{column}" for column in values)
        changed = " OR ".join(f"{table}.{column} IS NOT excluded.{column}" for column in values)
        connection.execute(
            f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)}) "
            f"ON CONFLICT ({conflict}) DO UPDATE SET {updates} WHERE {changed}",
            tuple(keys.values()) + tuple(values.values()),
        )

    @staticmethod
    def _delete_missing(connection, table, scope, key, retained):
        where = " AND ".join(f"{column}=?" for column in scope) or "1"
        existing = connection.execute(f"SELECT {key} FROM {table} WHERE {where}", tuple(scope.values())).fetchall()
        for (value,) in existing:
            if value not in retained:
                connection.execute(f"DELETE FROM {table} WHERE {where} AND {key}=?", (*scope.values(), value))

    def _set_meta(self, connection, key, value):
        self._upsert(connection, "metadata", {"key": key}, {"value": self._encode(value)})

    def _save_messages(self, connection, table, scope, messages):
        fields = self.CHAT_MESSAGE_FIELDS if table == "chat_messages" else self.CODING_MESSAGE_FIELDS
        for index, message in enumerate(messages):
            values, metadata = self._pack(message, fields)
            self._upsert(connection, table, {**scope, "msg_index": index}, {**values, "metadata_json": metadata})
        self._delete_missing(connection, table, scope, "msg_index", set(range(len(messages))))

    def _save_chat(self, connection, state):
        rooms = state.get("rooms", {})
        self._set_meta(connection, "chat_state", {key: value for key, value in state.items() if key != "rooms"})
        self._set_meta(connection, "chat_rooms_present", "rooms" in state)
        for position, (room_id, room) in enumerate(rooms.items()):
            values, extra = self._pack(room, self.ROOM_FIELDS, ("messages",))
            self._upsert(connection, "chat_rooms", {"room_id": room_id}, {**values, "position": position, "extra_json": extra})
            self._save_messages(connection, "chat_messages", {"room_id": room_id}, room.get("messages", []))
        self._delete_missing(connection, "chat_rooms", {}, "room_id", set(rooms))

    def _save_coding(self, connection, state):
        workspaces = state.get("workspaces", {})
        task_ids = set()
        for workspace in workspaces.values():
            for task_id in workspace.get("tasks", {}):
                if task_id in task_ids:
                    raise ValueError(f"Duplicate task_id: {task_id}")
                task_ids.add(task_id)
        self._set_meta(connection, "coding_state", {key: value for key, value in state.items() if key != "workspaces"})
        self._set_meta(connection, "coding_workspaces_present", "workspaces" in state)
        for position, (workspace_id, workspace) in enumerate(workspaces.items()):
            values, extra = self._pack(workspace, self.WORKSPACE_FIELDS, ("tasks",))
            if "name" not in workspace and isinstance(workspace.get("project_name"), str):
                values["project_name"] = workspace["project_name"]
                envelope = json.loads(extra)
                envelope["absent"] = ["name"]
                extra = self._encode(envelope)
            self._upsert(connection, "coding_workspaces", {"workspace_id": workspace_id}, {**values, "position": position, "extra_json": extra})
            for task_position, (task_id, task) in enumerate(workspace.get("tasks", {}).items()):
                values, extra = self._pack(task, self.TASK_FIELDS, ("messages",))
                self._upsert(connection, "coding_tasks", {"task_id": task_id}, {"workspace_id": workspace_id, **values, "position": task_position, "extra_json": extra})
                self._save_messages(connection, "coding_messages", {"task_id": task_id}, task.get("messages", []))
        for workspace_id, workspace in workspaces.items():
            self._delete_missing(connection, "coding_tasks", {"workspace_id": workspace_id}, "task_id", set(workspace.get("tasks", {})))
        self._delete_missing(connection, "coding_workspaces", {}, "workspace_id", set(workspaces))

    def _upgrade_schema(self, connection):
        workspace_columns = {row[1] for row in connection.execute("PRAGMA table_info(room_workspace)")}
        if workspace_columns and "previous_content" not in workspace_columns:
            connection.execute("ALTER TABLE room_workspace ADD COLUMN previous_content TEXT NOT NULL DEFAULT ''")
        generation_columns = {row[1] for row in connection.execute("PRAGMA table_info(image_generations)")}
        for column in ("base_prompt", "base_negative_prompt"):
            if generation_columns and column not in generation_columns:
                connection.execute(f"ALTER TABLE image_generations ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        image_columns = {row[1] for row in connection.execute("PRAGMA table_info(image_settings)")}
        if image_columns and "tagger_model" not in image_columns:
            connection.execute("ALTER TABLE image_settings ADD COLUMN tagger_model TEXT NOT NULL DEFAULT ''")
        columns = {row[1] for row in connection.execute("PRAGMA table_info(chat_rooms)")}
        if "payload" not in columns:
            for table in ("chat_messages", "coding_messages"):
                message_columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
                if message_columns and "feedback" not in message_columns:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN feedback INTEGER DEFAULT NULL")
            return
        chat = self._metadata(connection, "chat_state", {})
        chat["rooms"] = {}
        for room_id, payload in connection.execute("SELECT id, payload FROM chat_rooms ORDER BY position"):
            room = json.loads(payload)
            room["messages"] = [json.loads(row[0]) for row in connection.execute("SELECT payload FROM chat_messages WHERE room_id=? ORDER BY position", (room_id,))]
            chat["rooms"][room_id] = room
        coding = self._metadata(connection, "coding_state", {"version": 1, "active_workspace_id": None})
        coding["workspaces"] = {}
        for workspace_id, payload in connection.execute("SELECT id, payload FROM coding_workspaces ORDER BY position"):
            workspace = json.loads(payload)
            workspace["tasks"] = {}
            for task_id, task_payload in connection.execute("SELECT id, payload FROM coding_tasks WHERE workspace_id=? ORDER BY position", (workspace_id,)):
                task = json.loads(task_payload)
                task["messages"] = [json.loads(row[0]) for row in connection.execute("SELECT payload FROM coding_messages WHERE workspace_id=? AND task_id=? ORDER BY position", (workspace_id, task_id))]
                workspace["tasks"][task_id] = task
            coding["workspaces"][workspace_id] = workspace
        for table in ("chat_messages", "coding_messages", "coding_tasks", "chat_rooms", "coding_workspaces"):
            connection.execute(f"DROP TABLE {table}")
        self._create_schema(connection)
        self._save_chat(connection, chat)
        self._save_coding(connection, coding)

    def _seed_image_presets(self, connection):
        if not connection.execute("SELECT 1 FROM metadata WHERE key='image_prompt_presets_seeded'").fetchone():
            connection.execute("INSERT INTO image_prompt_presets (name, base_prompt, base_negative_prompt) VALUES (?, ?, ?)", ("기본 (Default)", DEFAULT_POSITIVE_PREFIX, DEFAULT_NEGATIVE_PROMPT))
            self._set_meta(connection, "image_prompt_presets_seeded", True)

    def _migrate(self, connection):
        for domain, filename, collection, save in (
            ("chat", "rooms.json", "rooms", self._save_chat),
            ("coding", "coding_sessions.json", "workspaces", self._save_coding),
        ):
            marker = f"migration_{domain}_v1"
            if connection.execute("SELECT 1 FROM metadata WHERE key=?", (marker,)).fetchone():
                continue
            path = self.db_path.parent / filename
            if path.exists():
                with path.open(encoding="utf-8") as source:
                    state = json.load(source)
                if not isinstance(state, dict) or (state and collection not in state) or not isinstance(state.get(collection, {}), dict):
                    raise ValueError(f"Invalid {domain} session state")
                if domain == "coding" and state and state.get("version") != 1:
                    raise ValueError("Invalid coding session state")
                if state:
                    save(connection, state)
            self._set_meta(connection, marker, True)

    def save_chat(self, state):
        with self._connect() as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                self._save_chat(connection, state)

    def save_coding(self, state):
        with self._connect() as connection:
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                self._save_coding(connection, state)

    def add_message_info(self, state, domain):
        table, scope = ("chat_messages", "room_id") if domain == "chat" else ("coding_messages", "task_id")
        with self._connect() as connection:
            rows = connection.execute(f"SELECT {scope}, msg_index, id, feedback FROM {table}").fetchall()
        if domain == "chat":
            containers = state.get("rooms", {})
        else:
            containers = {task_id: task for workspace in state.get("workspaces", {}).values() for task_id, task in workspace.get("tasks", {}).items()}
        for scope_id, index, message_id, feedback in rows:
            messages = containers.get(scope_id, {}).get("messages", [])
            if index < len(messages) and isinstance(messages[index], dict):
                messages[index]["id"] = f"{domain}-{message_id}"
                messages[index]["feedback"] = feedback
        return state

    def update_message_feedback(self, domain, message_id, feedback):
        table = {"chat": "chat_messages", "coding": "coding_messages"}[domain]
        with self._connect() as connection:
            with connection:
                cursor = connection.execute(f"UPDATE {table} SET feedback=? WHERE id=?", (feedback, message_id))
                return cursor.rowcount == 1

    @staticmethod
    def _metadata(connection, key, default):
        row = connection.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def load_chat(self):
        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("BEGIN")
            state = self._metadata(connection, "chat_state", {})
            rooms = {}
            for row in connection.execute("SELECT * FROM chat_rooms ORDER BY position"):
                room, nested = self._unpack(row, self.ROOM_FIELDS, "extra_json")
                if "messages" in nested:
                    room["messages"] = [self._unpack(message, self.CHAT_MESSAGE_FIELDS, "metadata_json")[0] for message in connection.execute("SELECT * FROM chat_messages WHERE room_id=? ORDER BY msg_index", (row["room_id"],))]
                rooms[row["room_id"]] = room
            if self._metadata(connection, "chat_rooms_present", True):
                state["rooms"] = rooms
            return state

    def load_coding(self):
        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("BEGIN")
            state = self._metadata(connection, "coding_state", {"version": 1, "active_workspace_id": None})
            workspaces = {}
            for row in connection.execute("SELECT * FROM coding_workspaces ORDER BY position"):
                workspace, nested = self._unpack(row, self.WORKSPACE_FIELDS, "extra_json")
                if "tasks" in nested:
                    tasks = {}
                    for task_row in connection.execute("SELECT * FROM coding_tasks WHERE workspace_id=? ORDER BY position", (row["workspace_id"],)):
                        task, task_nested = self._unpack(task_row, self.TASK_FIELDS, "extra_json")
                        if "messages" in task_nested:
                            task["messages"] = [self._unpack(message, self.CODING_MESSAGE_FIELDS, "metadata_json")[0] for message in connection.execute("SELECT * FROM coding_messages WHERE task_id=? ORDER BY msg_index", (task_row["task_id"],))]
                        tasks[task_row["task_id"]] = task
                    workspace["tasks"] = tasks
                workspaces[row["workspace_id"]] = workspace
            if self._metadata(connection, "coding_workspaces_present", True):
                state["workspaces"] = workspaces
            return state