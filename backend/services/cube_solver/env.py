from __future__ import annotations

import numpy as np

FACES = ("U", "R", "F", "D", "L", "B")
MOVES = tuple(face + suffix for face in FACES for suffix in ("", "'", "2"))
MOVE_INDEX = {move: index for index, move in enumerate(MOVES)}
WIDE_MOVES = tuple(face.lower() + suffix for face in FACES for suffix in ("", "'", "2"))
WIDE_MOVE_INDEX = {move: index for index, move in enumerate(WIDE_MOVES)}
SLICE_FACES = ("M", "E", "S")
SLICE_MOVES = tuple(face + suffix for face in SLICE_FACES for suffix in ("", "'", "2"))
SLICE_MOVE_INDEX = {move: index for index, move in enumerate(SLICE_MOVES)}
WHOLE_AXES = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}
WHOLE_MOVES = tuple(axis + suffix for axis in WHOLE_AXES for suffix in ("", "'", "2"))
WHOLE_MOVE_INDEX = {move: index for index, move in enumerate(WHOLE_MOVES)}
VALID_MOVES = (*MOVES, *WIDE_MOVES, *SLICE_MOVES, *WHOLE_MOVES)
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


def _permutation(face_index: int):
    stickers = _stickers()
    lookup = {sticker: index for index, sticker in enumerate(stickers)}
    axis = np.asarray(stickers[face_index * 9][1])
    permutation = np.arange(54)
    for source, (position, normal) in enumerate(stickers):
        position, normal = np.asarray(position), np.asarray(normal)
        if np.count_nonzero(position) == 1:
            continue
        if position @ axis == 1:
            rotated_position = -np.cross(axis, position) + axis * (axis @ position)
            rotated_normal = -np.cross(axis, normal) + axis * (axis @ normal)
            destination = lookup[(tuple(rotated_position), tuple(rotated_normal))]
            permutation[destination] = source
    half = permutation[permutation]
    return permutation, half[permutation], half


def _permutations():
    return np.stack([permutation for face_index in range(6) for permutation in _permutation(face_index)])


def _whole_cube_rotation(axis: np.ndarray, inverse: bool = False) -> np.ndarray:
    stickers = _stickers()
    lookup = {sticker: index for index, sticker in enumerate(stickers)}
    permutation = np.arange(54)
    direction = -axis if inverse else axis
    for source, (position, normal) in enumerate(stickers):
        position, normal = np.asarray(position), np.asarray(normal)
        rotated_position = -np.cross(direction, position) + direction * (direction @ position)
        rotated_normal = -np.cross(direction, normal) + direction * (direction @ normal)
        destination = lookup[(tuple(rotated_position), tuple(rotated_normal))]
        permutation[destination] = source
    return permutation


def _wide_permutations():
    opposite_face = ("D", "L", "B", "U", "R", "F")
    rotations = (
        (np.asarray((0, 1, 0)), False),
        (np.asarray((1, 0, 0)), False),
        (np.asarray((0, 0, 1)), False),
        (np.asarray((0, 1, 0)), True),
        (np.asarray((1, 0, 0)), True),
        (np.asarray((0, 0, 1)), True),
    )
    by_face = {face: index for index, face in enumerate(FACES)}
    result = []
    for face_index, (axis, inverse_rotation) in enumerate(rotations):
        opposite = by_face[opposite_face[face_index]]
        face_turn = _permutation(opposite)[0]
        whole_turn = _whole_cube_rotation(axis, inverse_rotation)
        quarter = face_turn[whole_turn]
        inverse = np.argsort(quarter)
        half = quarter[quarter]
        result.extend((quarter, inverse, half))
    return np.stack(result)


def _slice_permutations():
    components = {
        "M": ("R", "L'", "x'"),
        "E": ("U", "D'", "y'"),
        "S": ("F'", "B", "z"),
    }
    whole_axes = {
        "x": np.asarray((1, 0, 0)),
        "y": np.asarray((0, 1, 0)),
        "z": np.asarray((0, 0, 1)),
    }
    move_permutations = {move: PERMUTATIONS[index] for move, index in MOVE_INDEX.items()}
    result = []
    for face in SLICE_FACES:
        quarter = np.arange(54)
        for component in components[face]:
            if component[0] in whole_axes:
                component_permutation = _whole_cube_rotation(
                    whole_axes[component[0]], inverse=component.endswith("'")
                )
            else:
                component_permutation = move_permutations[component]
            quarter = quarter[component_permutation]
        inverse = np.argsort(quarter)
        half = quarter[quarter]
        result.extend((quarter, inverse, half))
    return np.stack(result)


def _whole_permutations():
    result = []
    for axis_name, axis_values in WHOLE_AXES.items():
        quarter = _whole_cube_rotation(np.asarray(axis_values))
        inverse = np.argsort(quarter)
        half = quarter[quarter]
        result.extend((quarter, inverse, half))
    return np.stack(result)


PERMUTATIONS = _permutations()
WIDE_PERMUTATIONS = _wide_permutations()
SLICE_PERMUTATIONS = _slice_permutations()
WHOLE_PERMUTATIONS = _whole_permutations()


def _center_orientations():
    solved = SOLVED_STATE
    generators = (
        _whole_cube_rotation(np.asarray((1, 0, 0))),
        _whole_cube_rotation(np.asarray((0, 1, 0))),
        _whole_cube_rotation(np.asarray((0, 0, 1))),
    )
    orientations = {tuple(range(6))}
    pending = [solved]
    while pending:
        state = pending.pop()
        for permutation in generators:
            rotated = state[permutation]
            centers = tuple(int(value) for value in rotated[4::9])
            if centers not in orientations:
                orientations.add(centers)
                pending.append(rotated)
    return orientations


CENTER_ORIENTATIONS = _center_orientations()


def inverse_move(move: str) -> str:
    if move not in VALID_MOVES:
        raise ValueError(f"Unknown move: {move}")
    return move if move.endswith("2") else move[0] if move.endswith("'") else move + "'"


def apply_move(state, move: str) -> np.ndarray:
    if (move not in MOVE_INDEX and move not in WIDE_MOVE_INDEX and move not in SLICE_MOVE_INDEX
            and move not in WHOLE_MOVE_INDEX):
        raise ValueError(f"Unknown move: {move}")
    array = np.asarray(state)
    if array.shape != (54,):
        raise ValueError("state must have shape (54,)")
    if move in MOVE_INDEX:
        return array[PERMUTATIONS[MOVE_INDEX[move]]]
    if move in WIDE_MOVE_INDEX:
        return array[WIDE_PERMUTATIONS[WIDE_MOVE_INDEX[move]]]
    if move in SLICE_MOVE_INDEX:
        return array[SLICE_PERMUTATIONS[SLICE_MOVE_INDEX[move]]]
    return array[WHOLE_PERMUTATIONS[WHOLE_MOVE_INDEX[move]]]


def next_states(states) -> np.ndarray:
    array = np.asarray(states)
    if array.ndim != 2 or array.shape[1] != 54:
        raise ValueError("states must have shape (N, 54)")
    return array[:, PERMUTATIONS]