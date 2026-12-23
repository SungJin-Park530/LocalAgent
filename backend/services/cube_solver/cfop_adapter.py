from __future__ import annotations

import os
import sys
import time
from collections import deque
from pathlib import Path

from .env import SOLVED_STATE, WHOLE_MOVES, apply_move
from .service import apply_moves


def _load_solver():
    configured_path = os.environ.get("RUBIKS_ML_SOLVER_PATH", "").strip()
    solver_root = Path(configured_path).expanduser().resolve() if configured_path else None
    if solver_root is None or not solver_root.is_dir() or not (solver_root / "cfop" / "solver.py").is_file():
        raise RuntimeError(
            "RUBIKS_ML_SOLVER_PATH가 설정되지 않았거나 경로가 존재하지 않습니다: "
            f"{configured_path or '(empty)'}"
        )

    solver_path = str(solver_root)
    if solver_path not in sys.path:
        sys.path.insert(0, solver_path)

    from cfop.solver import solve_cfop

    return solve_cfop


def normalize_state_by_centers(state: list[int]) -> list[int]:
    center_to_face = {state[face * 9 + 4]: face for face in range(6)}
    if len(center_to_face) != 6:
        raise ValueError("Cube centers must have six unique colors")
    return [center_to_face[color] for color in state]


def _orientation_candidates(state: list[int]) -> list[tuple[list[int], list[str]]]:
    queue = deque([(state, [])])
    visited = {tuple(state[4::9])}
    candidates = []
    while queue:
        current, moves = queue.popleft()
        candidates.append((current, moves))
        for move in WHOLE_MOVES:
            next_state = apply_move(current, move).tolist()
            key = tuple(next_state[4::9])
            if key not in visited:
                visited.add(key)
                queue.append((next_state, [*moves, move]))
    return candidates


def _orientation_path(state: list[int], orientation: str) -> list[str]:
    if orientation == "white_top":
        return []
    candidates = _orientation_candidates(state)
    if orientation == "yellow_top":
        matches = [
            moves for candidate, moves in candidates
            if candidate[4] == 3 and candidate[31] == 0
        ]
        if matches:
            return min(matches, key=lambda moves: (
                len(moves),
                0 if moves == ["z2"] else 1,
                tuple(WHOLE_MOVES.index(move) for move in moves),
            ))
        raise ValueError("Unable to orient yellow top and white bottom")
    raise ValueError(f"Unsupported solve orientation: {orientation}")


def _normalized_result(state: list[int], pre_rotation: list[str], solver) -> dict:
    rotated_state, pre_states = apply_moves(state, pre_rotation)
    normalized_state = normalize_state_by_centers(rotated_state)
    result = solver(normalized_state)
    if not isinstance(result, dict):
        raise TypeError("cfop.solve_cfop must return a dictionary")

    cfop_moves = list(result.get("moves", []))
    final_state, normalized_snapshots = apply_moves(normalized_state, cfop_moves)
    solved = final_state == SOLVED_STATE.tolist()
    if result.get("solved", solved) and not solved:
        raise ValueError("CFOP solver returned an invalid solution")

    canonical_to_original = [rotated_state[face * 9 + 4] for face in range(6)]
    snapshots = [*pre_states, *[[canonical_to_original[color] for color in snapshot] for snapshot in normalized_snapshots]]
    moves = [*pre_rotation, *cfop_moves]
    raw_sections = result.get("sections", {})
    if isinstance(raw_sections, dict):
        sections = [
            {"id": title.lower(), "title": title, "moves": list(raw_sections.get(title, []))}
            for title in ("Cross", "F2L", "OLL", "PLL")
        ]
    else:
        by_title = {section.get("title"): section for section in raw_sections if isinstance(section, dict)}
        sections = [
            {**by_title.get(title, {}), "id": by_title.get(title, {}).get("id", title.lower()),
             "title": title, "moves": list(by_title.get(title, {}).get("moves", []))}
            for title in ("Cross", "F2L", "OLL", "PLL")
        ]
    if pre_rotation:
        sections.insert(0, {
            "id": "inspect",
            "title": "정렬 (Orientation)",
            "moves": pre_rotation,
            "score": 0.0,
            "elapsed_ms": 0.0,
        })

    return {
        "solved": solved,
        "moves": moves,
        "pre_rotation": pre_rotation,
        "steps": len(moves),
        "score": result.get("score"),
        "elapsed_ms": result.get("elapsed_ms", 0.0),
        "sections": sections,
        "nodes_expanded": 0,
        "step_states": snapshots,
    }


def solve_cfop(state: list[int], orientation: str = "yellow_top") -> dict:
    started = time.perf_counter()
    solver = _load_solver()
    if orientation != "color_neutral":
        pre_rotation = _orientation_path(state, orientation)
        result = _normalized_result(state, pre_rotation, solver)
        result["elapsed_ms"] = (time.perf_counter() - started) * 1000
        return result

    best_result = None
    best_key = None
    candidates_by_bottom = {}
    for candidate_state, pre_rotation in _orientation_candidates(state):
        bottom_color = candidate_state[31]
        candidates_by_bottom.setdefault(bottom_color, pre_rotation)
    for pre_rotation in candidates_by_bottom.values():
        result = _normalized_result(state, pre_rotation, solver)
        score = result["score"]
        score_value = float(score) if isinstance(score, (int, float)) else float("inf")
        key = (score_value, result["steps"], len(pre_rotation))
        if best_key is None or key < best_key:
            best_key = key
            best_result = result
    if best_result is None:
        raise RuntimeError("No color-neutral orientation candidates were generated")
    best_result["elapsed_ms"] = (time.perf_counter() - started) * 1000
    return best_result