from __future__ import annotations

import importlib
import os
import sys
import time
from pathlib import Path

from .env import SOLVED_STATE
from .service import apply_moves


def _load_solver():
    package_root = os.environ.get("RUBIKS_ML_SOLVER_PATH")
    if package_root:
        root = str(Path(package_root).expanduser().resolve())
        if root not in sys.path:
            sys.path.insert(0, root)
    try:
        return importlib.import_module("cfop.solver").solve_cfop
    except (ImportError, AttributeError) as error:
        raise ImportError(
            "CFOP solver package is unavailable; set RUBIKS_ML_SOLVER_PATH to the "
            "rubiks-ml-solver workspace root"
        ) from error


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