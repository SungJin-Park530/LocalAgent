from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from .env import SOLVED_STATE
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


def solve_cfop(state: list[int]) -> dict:
    started = time.perf_counter()
    result = _load_solver()(state)
    if not isinstance(result, dict):
        raise TypeError("cfop.solve_cfop must return a dictionary")

    moves = result.get("moves", [])
    final_state, snapshots = apply_moves(state, moves)
    solved = final_state == SOLVED_STATE.tolist()
    if result.get("solved", solved) and not solved:
        raise ValueError("CFOP solver returned an invalid solution")

    raw_sections = result.get("sections", {})
    if isinstance(raw_sections, dict):
        sections = [
            {"id": title.lower(), "title": title, "moves": list(raw_sections.get(title, []))}
            for title in ("Cross", "F2L", "OLL", "PLL")
        ]
    else:
        by_title = {section.get("title"): section for section in raw_sections if isinstance(section, dict)}
        sections = [
            {"id": title.lower(), "title": title, "moves": list(by_title.get(title, {}).get("moves", []))}
            for title in ("Cross", "F2L", "OLL", "PLL")
        ]

    return {
        "solved": solved,
        "moves": moves,
        "steps": len(moves),
        "score": result.get("score"),
        "elapsed_ms": result.get("elapsed_ms", (time.perf_counter() - started) * 1000),
        "sections": sections,
        "nodes_expanded": 0,
        "step_states": snapshots,
    }