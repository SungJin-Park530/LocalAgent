from __future__ import annotations

import random
import time
from pathlib import Path
from threading import Lock

import numpy as np

from .env import CENTER_ORIENTATIONS, MOVES, SOLVED_STATE, apply_move

CHECKPOINT_PATH = Path(__file__).resolve().parents[2] / "artifacts" / "cube" / "value_net_mvp.pt"
_model = None
_model_identity = None
_model_lock = Lock()


def validate_state(state: list[int]) -> list[int]:
    if (len(state) != 54 or any(type(value) is not int or value < 0 or value > 5 for value in state)
            or any(state.count(color) != 9 for color in range(6))
            or tuple(state[4::9]) not in CENTER_ORIENTATIONS):
        raise ValueError("state must contain 54 integer facelets, nine of each color, and a valid center orientation")
    return state


def scramble(depth: int) -> tuple[list[int], list[str]]:
    state = SOLVED_STATE.copy()
    moves = []
    for _ in range(depth):
        move = random.choice([candidate for candidate in MOVES if not moves or candidate[0] != moves[-1][0]])
        moves.append(move)
        state = apply_move(state, move)
    return state.tolist(), moves


def apply_moves(state: list[int], moves: list[str]) -> tuple[list[int], list[list[int]]]:
    current = np.asarray(state, dtype=np.uint8)
    snapshots = []
    for move in moves:
        current = apply_move(current, move)
        snapshots.append(current.tolist())
    return current.tolist(), snapshots


def solve(state: list[int], max_nodes: int) -> dict:
    global _model, _model_identity
    started = time.perf_counter()
    if state == SOLVED_STATE.tolist():
        return {"solved": True, "moves": [], "steps": 0, "nodes_expanded": 0,
                "elapsed_ms": (time.perf_counter() - started) * 1000, "step_states": []}
    import torch

    from .astar import weighted_astar
    from .value_net import ValueNet

    with _model_lock:
        path = CHECKPOINT_PATH.resolve()
        stat = path.stat()
        identity = (path, stat.st_mtime_ns, stat.st_size)
        if _model is None or _model_identity != identity:
            checkpoint = torch.load(path, map_location="cpu", weights_only=True)
            model = ValueNet(**checkpoint.get("model_config", {}))
            model.load_state_dict(checkpoint["model_state_dict"])
            model.eval()
            _model, _model_identity = model, identity
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        try:
            _model.to(device)
            moves, expanded = weighted_astar(state, _model, max_nodes=max_nodes)
        finally:
            if device.type == "cuda":
                _model.to("cpu")
                torch.cuda.empty_cache()
    final_state, snapshots = apply_moves(state, moves or [])
    if moves is not None and final_state != SOLVED_STATE.tolist():
        raise RuntimeError("Cube solver returned an invalid solution")
    return {"solved": moves is not None, "moves": moves or [], "steps": len(moves or []),
            "nodes_expanded": expanded, "elapsed_ms": (time.perf_counter() - started) * 1000,
            "step_states": snapshots}