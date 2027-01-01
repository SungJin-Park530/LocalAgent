from tools import ALL_SCHEMAS, TOOL_REGISTRY


def test_agent_registry_excludes_file_write_and_delete():
    assert not {"write_file", "delete_file", "export_search_results_to_file"} & set(TOOL_REGISTRY)
    assert not {"write_file", "delete_file", "export_search_results_to_file"} & {item["function"]["name"] for item in ALL_SCHEMAS}


def test_file_search_move_and_manual_delete(client, tmp_path, monkeypatch):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    file = source / "report.txt"
    file.write_text("hello", encoding="utf-8")
    (source / "other.csv").write_text("csv", encoding="utf-8")
    response = client.post("/api/tools/files/search", json={"path": str(source), "pattern": "*.txt", "extension": "txt", "min_size": 5})
    assert response.status_code == 200
    assert [item["name"] for item in response.json()["items"]] == ["report.txt"]
    response = client.post("/api/files/move", json={"path": str(file), "destination": str(target)})
    assert response.status_code == 200
    moved = target / file.name
    assert moved.read_text(encoding="utf-8") == "hello"
    assert client.post("/api/files/delete", json={"path": str(moved), "mode": "permanent"}).status_code == 422
    assert client.post("/api/files/delete", headers={"origin": "https://evil.example"}, json={"path": str(moved), "mode": "permanent", "confirmed": True}).status_code == 403
    assert client.post("/api/files/delete", json={"path": str(target), "mode": "permanent", "confirmed": True}).status_code == 400
    assert moved.exists()
    assert client.post("/api/files/delete", json={"path": str(moved), "mode": "permanent", "confirmed": True}).status_code == 200
    assert not moved.exists()


def test_trash_calls_os_recycle_handler(client, tmp_path, monkeypatch):
    file = tmp_path / "keep.txt"
    file.write_text("hello", encoding="utf-8")
    calls = []
    monkeypatch.setattr("backend.routers.tools_workspace.send2trash", lambda path: calls.append(path))
    assert client.post("/api/files/delete", json={"path": str(file), "mode": "trash", "confirmed": True}).status_code == 200
    assert calls == [str(file)]
    assert file.exists()


def test_cross_volume_move_never_overwrites(client, tmp_path, monkeypatch):
    import errno
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.mkdir()
    destination.mkdir()
    file = source / "data.txt"
    file.write_text("original", encoding="utf-8")
    monkeypatch.setattr("backend.routers.tools_workspace.os.link", lambda *args: (_ for _ in ()).throw(OSError(errno.EXDEV, "different volume")))
    existing = destination / file.name
    existing.write_text("keep", encoding="utf-8")
    assert client.post("/api/files/move", json={"path": str(file), "destination": str(destination)}).status_code == 409
    assert existing.read_text(encoding="utf-8") == "keep"
    assert file.read_text(encoding="utf-8") == "original"
    existing.unlink()
    assert client.post("/api/files/move", json={"path": str(file), "destination": str(destination)}).status_code == 200
    assert existing.read_text(encoding="utf-8") == "original"
    assert not file.exists()


def test_browser_date_domain_and_sort(client, tmp_path, monkeypatch):
    import sqlite3
    from datetime import datetime
    from tools.browser import _to_webkit_timestamp
    history = tmp_path / "History"
    with sqlite3.connect(history) as connection:
        connection.execute("CREATE TABLE urls(title TEXT, url TEXT, visit_count INTEGER, last_visit_time INTEGER)")
        connection.executemany("INSERT INTO urls VALUES(?,?,?,?)", [
            ("one", "https://example.com/a", 2, _to_webkit_timestamp(datetime(2026, 12, 1))),
            ("two", "https://sub.example.com/b", 9, _to_webkit_timestamp(datetime(2026, 12, 2))),
            ("other", "https://other.example/b", 50, _to_webkit_timestamp(datetime(2026, 12, 2))),
            ("local", "http://localhost/", 100, _to_webkit_timestamp(datetime(2026, 12, 2))),
        ])
    monkeypatch.setattr("backend.routers.tools_workspace.browser._get_chrome_history_path", lambda: str(history))
    response = client.post("/api/tools/browser/search", json={"domain": "example.com", "start": "2026-12-01", "end": "2026-12-02", "sort": "visits"})
    assert response.status_code == 200
    assert [item["title"] for item in response.json()["items"]] == ["two", "one"]
    assert client.post("/api/tools/browser/search", json={"start": "2027-01-01", "end": "2026-01-01"}).status_code == 422


def test_shopping_price_filter_and_source_order_notice(client, monkeypatch):
    monkeypatch.setattr("backend.routers.tools_workspace.web_shopping._collect_shopping_raw", lambda query: ([{"title": "expensive", "price": "30,000원"}, {"title": "cheap", "price": "10,000원"}, {"title": "unknown"}], "fixture"))
    response = client.post("/api/tools/shopping/search", json={"query": "모니터", "min_price": 5000, "max_price": 40000, "sort": "price"})
    assert [item["title"] for item in response.json()["items"]] == ["cheap", "expensive"]
    response = client.post("/api/tools/shopping/search", json={"query": "모니터", "sort": "recent"})
    assert "제공하지 않아" in response.json()["sort_notice"]


def test_assistant_filters_disallow_actions_and_model_tools(client, monkeypatch):
    from langchain_core.messages import AIMessage
    class Model:
        def __init__(self, **kwargs):
            pass
        def invoke(self, messages):
            return AIMessage(content='{"message":"조건을 설정했습니다.","filters":{"keyword":"방문","delete":"C:\\\\test","sort":"recent"}}')
    monkeypatch.setattr("backend.routers.tools_workspace.ChatOllama", Model)
    response = client.post("/api/tools/assistant", json={"tool": "browser", "message": "방문 기록을 찾아줘"})
    assert response.status_code == 200
    assert response.json()["filters"] == {"keyword": "방문", "sort": "recent"}