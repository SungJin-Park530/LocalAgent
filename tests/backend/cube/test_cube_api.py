import json
import os
import random
from pathlib import Path

import pytest

from backend.routers import cube
from backend.services.cube_solver import service
from backend.services.cube_solver.env import MOVES, SOLVED_STATE, apply_move, inverse_move


@pytest.fixture
def checkpoint(monkeypatch):
    configured = os.environ.get("CUBE_TEST_CHECKPOINT")
    if configured:
        monkeypatch.setattr(service, "CHECKPOINT_PATH", Path(configured))
    assert service.CHECKPOINT_PATH.is_file(), "The trained cube checkpoint must be installed before running cube tests"


@pytest.mark.parametrize("depth", [4, 5, 6])
def test_scramble_solve_and_apply_moves(client, monkeypatch, checkpoint, depth):
    generator = random.Random(100 + depth)
    monkeypatch.setattr(service.random, "choice", generator.choice)
    scrambled = client.post("/api/cube/scramble", json={"depth": depth})
    assert scrambled.status_code == 200
    payload = scrambled.json()
    assert len(payload["scramble_moves"]) == depth
    result = client.post("/api/cube/solve", json={"state": payload["state"]})
    assert result.status_code == 200, result.text
    solution = result.json()
    assert solution["solved"] is True
    assert solution["steps"] == len(solution["moves"]) == len(solution["step_states"])
    assert solution["nodes_expanded"] <= 30000
    applied = client.post("/api/cube/apply-moves", json={"state": payload["state"], "moves": solution["moves"]})
    assert applied.status_code == 200
    assert applied.json() == {"state": SOLVED_STATE.tolist(), "is_solved": True}
    assert not solution["step_states"] or solution["step_states"][-1] == applied.json()["state"]
    current = payload["state"]
    for move, snapshot in zip(solution["moves"], solution["step_states"]):
        current = apply_move(current, move).tolist()
        assert snapshot == current


def test_search_limit_reports_unsolved(client, checkpoint):
    state, _ = service.apply_moves(SOLVED_STATE.tolist(), ["R", "U", "F"])
    response = client.post("/api/cube/solve", json={"state": state, "max_nodes": 1})
    assert response.status_code == 200
    result = response.json()
    assert result["solved"] is False
    assert result["moves"] == result["step_states"] == []
    assert result["steps"] == 0
    assert result["nodes_expanded"] == 1


def test_move_inverses_and_input_validation(client):
    solved = SOLVED_STATE.tolist()
    for move in MOVES:
        moved = apply_move(solved, move).tolist()
        response = client.post("/api/cube/apply-moves", json={"state": moved, "moves": [inverse_move(move)]})
        assert response.json() == {"state": solved, "is_solved": True}
    assert client.post("/api/cube/scramble", json={"depth": 0}).status_code == 422
    assert client.post("/api/cube/scramble", json={"depth": 26}).status_code == 422
    assert client.post("/api/cube/apply-moves", json={"state": solved, "moves": ["X"]}).status_code == 422
    assert client.post("/api/cube/solve", json={"state": solved[:-1]}).status_code == 422
    assert client.post("/api/cube/solve", json={"state": [True] + solved[1:]}).status_code == 422
    assert client.post("/api/cube/solve", json={"state": solved, "max_nodes": 0}).status_code == 422
    invalid = solved.copy()
    invalid[4], invalid[13] = invalid[13], invalid[4]
    assert client.post("/api/cube/solve", json={"state": invalid}).status_code == 422


def test_solved_state_does_not_load_model(client, monkeypatch, tmp_path):
    monkeypatch.setattr(service, "CHECKPOINT_PATH", tmp_path / "missing.pt")
    response = client.post("/api/cube/solve", json={"state": SOLVED_STATE.tolist()})
    assert response.status_code == 200
    assert response.json()["solved"] is True
    assert response.json()["step_states"] == []
    moved = apply_move(SOLVED_STATE, "R").tolist()
    assert client.post("/api/cube/solve", json={"state": moved}).status_code == 503


def test_explain_uses_active_model_and_structured_steps(client, monkeypatch):
    calls = []

    class FakeClient:
        def generate(self, **kwargs):
            calls.append(kwargs)
            return {"response": "  오른쪽 면을 돌립니다.  "}

    monkeypatch.setattr(cube.ollama, "Client", lambda **kwargs: FakeClient())
    monkeypatch.setattr(cube.room_manager, "load_room_state", lambda: {
        "active_room_id": "active", "rooms": {"active": {"model": "custom-model"}},
    })
    state = apply_move(SOLVED_STATE, "R").tolist()
    response = client.post("/api/cube/explain", json={"state": state, "moves": ["R'"], "question": "왜?"})
    assert response.status_code == 200
    assert response.json() == {"explanation": "오른쪽 면을 돌립니다."}
    assert calls[0]["model"] == "custom-model"
    summary = json.loads(calls[0]["prompt"].split("\n", 1)[1])
    assert summary["initial_state"] == state
    assert summary["steps"] == [{"move": "R'", "state": SOLVED_STATE.tolist()}]
    assert summary["is_solved"] is True
    assert summary["question"] == "왜?"


def test_explain_validation_and_disconnected_ollama(client, monkeypatch):
    def offline(**kwargs):
        raise ConnectionError("offline")

    monkeypatch.setattr(cube.ollama, "Client", offline)
    solved = SOLVED_STATE.tolist()
    assert client.post("/api/cube/explain", json={"state": solved, "moves": ["bad"]}).status_code == 422
    assert client.post("/api/cube/explain", json={"state": solved, "moves": [], "question": "x" * 2001}).status_code == 422
    response = client.post("/api/cube/explain", json={"state": solved, "moves": []})
    assert response.status_code == 503
    assert "Ollama" in response.json()["detail"]