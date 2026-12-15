from backend.routers import system


def test_ollama_status_schema(client, monkeypatch):
    monkeypatch.setattr(system, "check_ollama_status", lambda: {"connected": False, "message": "offline", "models": []})
    response = client.get("/api/system/ollama-status")
    assert response.status_code == 200
    assert response.json() == {"connected": False, "message": "offline", "models": []}
    assert client.get("/api/ollama/status").json() == response.json()


def test_system_actions_and_cors(client, monkeypatch):
    monkeypatch.setattr(system, "start_ollama_background", lambda: {"status": "starting", "message": "requested", "models": []})
    monkeypatch.setattr(system, "_pick_folder", lambda: None)
    assert client.post("/api/system/ollama-start").json()["status"] == "starting"
    assert client.post("/api/ollama/start").json()["status"] == "starting"
    monkeypatch.setattr(system, "stop_ollama", lambda: {"status": "stopped", "port": 11434, "pid": 11})
    assert client.post("/api/ollama/stop").json()["pid"] == 11
    assert client.post("/api/system/pick-folder").json() == {"path": None}
    response = client.options("/api/coding/state", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"