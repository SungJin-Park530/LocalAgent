from __future__ import annotations

import numpy as np

FACES = ("U", "R", "F", "D", "L", "B")
MOVES = tuple(face + suffix for face in FACES for suffix in ("", "'", "2"))
MOVE_INDEX = {move: index for index, move in enumerate(MOVES)}
SOLVED_STATE = np.repeat(np.arange(6, dtype=np.uint8), 9)


def _stickers():
    stickers = []
    for face in FACES:
        for row in range(3):
            for col in range(3):
                if face == "U":
                    position, normal = (col - 1, 1, row - 1), (0, 1, 0)
                elif face == "R":
                    position, normal = (1, 1 - row, 1 - col), (1, 0, 0)
                elif face == "F":
                    position, normal = (col - 1, 1 - row, 1), (0, 0, 1)
                elif face == "D":
                    position, normal = (col - 1, -1, 1 - row), (0, -1, 0)
                elif face == "L":
                    position, normal = (-1, 1 - row, col - 1), (-1, 0, 0)
                else:
                    position, normal = (1 - col, 1 - row, -1), (0, 0, -1)
                stickers.append((position, normal))
    return stickers


def _permutations():
    stickers = _stickers()
    lookup = {sticker: index for index, sticker in enumerate(stickers)}
    result = []
    for face_index in range(6):
        axis = np.asarray(stickers[face_index * 9][1])
        permutation = np.arange(54)
        for source, (position, normal) in enumerate(stickers):
            position, normal = np.asarray(position), np.asarray(normal)
            if position @ axis == 1:
                rotated_position = -np.cross(axis, position) + axis * (axis @ position)
                rotated_normal = -np.cross(axis, normal) + axis * (axis @ normal)
                destination = lookup[(tuple(rotated_position), tuple(rotated_normal))]
                permutation[destination] = source
        half = permutation[permutation]
        result.extend((permutation, half[permutation], half))
    return np.stack(result)


PERMUTATIONS = _permutations()


def inverse_move(move: str) -> str:
    if move not in MOVE_INDEX:
        raise ValueError(f"Unknown move: {move}")
    return move if move.endswith("2") else move[0] if move.endswith("'") else move + "'"


def apply_move(state, move: str) -> np.ndarray:
    if move not in MOVE_INDEX:
        raise ValueError(f"Unknown move: {move}")
    array = np.asarray(state)
    if array.shape != (54,):
        raise ValueError("state must have shape (54,)")
    return array[PERMUTATIONS[MOVE_INDEX[move]]]


def next_states(states) -> np.ndarray:
    array = np.asarray(states)
    if array.ndim != 2 or array.shape[1] != 54:
        raise ValueError("states must have shape (N, 54)")
    return array[:, PERMUTATIONS]