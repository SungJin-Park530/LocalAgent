import json
import os
import random
from pathlib import Path

import numpy as np
import pytest

from backend.routers import cube
from backend.services.cube_solver import service
from backend.services.cube_solver.env import MOVES, SOLVED_STATE, VALID_MOVES, _whole_cube_rotation, apply_move, inverse_move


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
    assert client.post("/api/cube/apply-moves", json={"state": solved, "moves": ["Rw"]}).status_code == 422
    assert client.post("/api/cube/solve", json={"state": solved[:-1]}).status_code == 422
    assert client.post("/api/cube/solve", json={"state": [True] + solved[1:]}).status_code == 422
    assert client.post("/api/cube/solve", json={"state": solved, "max_nodes": 0}).status_code == 422
    invalid = solved.copy()
    invalid[4], invalid[13] = invalid[13], invalid[4]
    assert client.post("/api/cube/solve", json={"state": invalid}).status_code == 422


def test_wide_moves_are_valid_and_invertible(client):
    solved = SOLVED_STATE.tolist()
    for move in VALID_MOVES:
        moved = apply_move(solved, move).tolist()
        response = client.post("/api/cube/apply-moves", json={"state": moved, "moves": [inverse_move(move)]})
        assert response.status_code == 200
        assert response.json() == {"state": solved, "is_solved": True}


def test_wide_moves_rotate_centers_with_the_inner_slice():
    solved = SOLVED_STATE.tolist()
    expected_centers = {
        "r": [2, 1, 3, 5, 4, 0],
        "l": [5, 1, 0, 2, 4, 3],
        "u": [0, 5, 1, 3, 2, 4],
        "d": [0, 2, 4, 3, 5, 1],
        "f": [4, 0, 2, 1, 3, 5],
        "b": [1, 3, 2, 4, 0, 5],
    }
    for move, centers in expected_centers.items():
        state = apply_move(solved, move).tolist()
        assert state[4::9] == centers
        assert tuple(centers) in service.CENTER_ORIENTATIONS

    right_wide = apply_move(solved, "r").tolist()
    assert [right_wide[index] for index in (4, 22, 31, 49)] == [2, 3, 5, 0]


def test_slice_moves_rotate_centers_and_inverse_exactly(client):
    solved = SOLVED_STATE.tolist()
    expected_centers = {
        "M": [5, 1, 0, 2, 4, 3],
        "E": [0, 2, 4, 3, 5, 1],
        "S": [4, 0, 2, 1, 3, 5],
    }
    for move, centers in expected_centers.items():
        moved = apply_move(solved, move).tolist()
        assert moved[4::9] == centers
        for suffix in ("", "'", "2"):
            notation = move + suffix
            current = apply_move(solved, notation).tolist()
            if suffix == "2":
                assert current == apply_move(apply_move(solved, move), move).tolist()
        response = client.post("/api/cube/apply-moves", json={"state": moved, "moves": [inverse_move(move)]})
        assert response.status_code == 200
        assert response.json() == {"state": solved, "is_solved": True}

    assert client.post("/api/cube/apply-moves", json={"state": solved, "moves": ["M2", "E2", "S2"]}).status_code == 200


def test_slice_permutations_match_face_and_whole_cube_compositions():
    combinations = {
        "M": ("R", "L'", "x'", (1, 0, 0), True),
        "E": ("U", "D'", "y'", (0, 1, 0), True),
        "S": ("F'", "B", "z", (0, 0, 1), False),
    }
    for move, (first, second, _, axis, inverse) in combinations.items():
        composed = apply_move(apply_move(SOLVED_STATE, first), second)
        composed = composed[_whole_cube_rotation(np.asarray(axis), inverse=inverse)]
        assert np.array_equal(apply_move(SOLVED_STATE, move), composed)


def test_cfop_solve_returns_ordered_sections(client, monkeypatch):
    expected = {
        "solved": True,
        "moves": [],
        "pre_rotation": [],
        "steps": 0,
        "score": 1.0,
        "elapsed_ms": 4.2,
        "sections": [{"id": title.lower(), "title": title, "moves": []} for title in ("Cross", "F2L", "OLL", "PLL")],
        "nodes_expanded": 0,
        "step_states": [],
    }
    monkeypatch.setattr(cube.cfop_adapter, "solve_cfop", lambda state, orientation: expected)
    response = client.post("/api/cube/solve", json={"state": SOLVED_STATE.tolist(), "method": "cfop", "orientation": "white_top"})
    assert response.status_code == 200
    assert response.json() == expected
    assert client.post("/api/cube/solve", json={"state": SOLVED_STATE.tolist(), "method": "roux"}).status_code == 422


def test_cfop_adapter_normalizes_solver_result(monkeypatch):
    state = apply_move(SOLVED_STATE, "R").tolist()
    solver_result = {
        "moves": ["R'"],
        "score": 0.85,
        "sections": {"Cross": ["R'"], "F2L": [], "OLL": [], "PLL": []},
    }
    monkeypatch.setattr(cube.cfop_adapter, "_load_solver", lambda: lambda current: solver_result)

    result = cube.cfop_adapter.solve_cfop(state, orientation="white_top")

    assert result["solved"] is True
    assert result["moves"] == ["R'"]
    assert result["steps"] == 1
    assert result["pre_rotation"] == []
    assert result["score"] == 0.85
    assert [section["title"] for section in result["sections"]] == ["Cross", "F2L", "OLL", "PLL"]
    assert result["sections"][0]["moves"] == result["moves"]
    assert result["step_states"] == [SOLVED_STATE.tolist()]


def test_cfop_orientation_pre_rotation_and_neutral_score_selection(monkeypatch):
    calls = []
    scores = [6.0, 5.0, 4.0, 0.1, 3.0, 2.0]

    def fake_solver(state):
        calls.append(state)
        return {
            "solved": True,
            "moves": [],
            "score": scores[len(calls) - 1],
            "sections": {title: [] for title in ("Cross", "F2L", "OLL", "PLL")},
        }

    monkeypatch.setattr(cube.cfop_adapter, "_load_solver", lambda: fake_solver)
    solved = SOLVED_STATE.tolist()

    yellow = cube.cfop_adapter.solve_cfop(solved, orientation="yellow_top")
    white = cube.cfop_adapter.solve_cfop(solved, orientation="white_top")
    calls.clear()
    neutral = cube.cfop_adapter.solve_cfop(solved, orientation="color_neutral")

    assert yellow["pre_rotation"] == ["z2"]
    assert yellow["moves"][:1] == ["z2"]
    assert yellow["sections"][0]["id"] == "inspect"
    assert yellow["sections"][0]["moves"] == ["z2"]
    assert yellow["step_states"][0][4::9] == [3, 4, 2, 0, 1, 5]
    assert white["pre_rotation"] == []
    assert white["sections"][0]["title"] == "Cross"
    assert len(calls) == 6
    assert neutral["score"] == 0.1
    assert neutral["pre_rotation"]


def test_center_normalization_uses_current_center_colors():
    rotated = apply_move(SOLVED_STATE, "x").tolist()
    assert cube.cfop_adapter.normalize_state_by_centers(rotated) == SOLVED_STATE.tolist()


@pytest.mark.parametrize("configured_path", [None, "F:/missing/rubiks-ml-solver"])
def test_cfop_missing_solver_path_returns_clear_error(client, monkeypatch, configured_path):
    if configured_path is None:
        monkeypatch.delenv("RUBIKS_ML_SOLVER_PATH", raising=False)
    else:
        monkeypatch.setenv("RUBIKS_ML_SOLVER_PATH", configured_path)

    response = client.post("/api/cube/solve", json={"state": SOLVED_STATE.tolist(), "method": "cfop"})

    assert response.status_code == 503
    assert "RUBIKS_ML_SOLVER_PATH가 설정되지 않았거나 경로가 존재하지 않습니다" in response.json()["detail"]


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