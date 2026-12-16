from __future__ import annotations

import heapq
import itertools

import numpy as np
import torch

from .env import MOVES, SOLVED_STATE, next_states
from .value_net import ValueNet


def weighted_astar(state, model: ValueNet, max_nodes: int = 10000, weight: float = 1.2,
                   batch_size: int = 64) -> tuple[list[str] | None, int]:
    if max_nodes < 0 or batch_size < 1 or weight < 0:
        raise ValueError("max_nodes and weight must be non-negative and batch_size must be positive")
    initial = np.asarray(state, dtype=np.uint8)
    if np.array_equal(initial, SOLVED_STATE):
        return [], 0
    device = next(model.parameters()).device
    counter = itertools.count()
    initial_key = initial.tobytes()
    frontier = [(0.0, next(counter), initial_key, 0, None)]
    best_cost = {initial_key: 0}
    parents = {initial_key: None}
    goal = SOLVED_STATE.tobytes()
    expanded = 0
    while frontier and expanded < max_nodes:
        batch = []
        while frontier and len(batch) < min(batch_size, max_nodes - expanded):
            _, _, key, cost, last_face = heapq.heappop(frontier)
            if cost == best_cost.get(key):
                batch.append((key, cost, last_face))
        if not batch:
            continue
        expanded += len(batch)
        states = np.stack([np.frombuffer(key, dtype=np.uint8) for key, _, _ in batch])
        children = next_states(states)
        candidates = []
        for batch_index, (key, cost, last_face) in enumerate(batch):
            for move_index, move in enumerate(MOVES):
                if move[0] == last_face:
                    continue
                child = children[batch_index, move_index]
                child_key = child.tobytes()
                next_cost = cost + 1
                if next_cost >= best_cost.get(child_key, float("inf")):
                    continue
                best_cost[child_key] = next_cost
                parents[child_key] = (key, move)
                if child_key == goal:
                    path = []
                    while parents[child_key] is not None:
                        child_key, previous_move = parents[child_key]
                        path.append(previous_move)
                    return path[::-1], expanded
                candidates.append((child, child_key, next_cost, move[0]))
        if candidates:
            child_states = np.stack([candidate[0] for candidate in candidates])
            with torch.inference_mode():
                values = model(torch.from_numpy(child_states).to(device)).flatten().cpu().numpy()
            for (_, child_key, cost, face), value in zip(candidates, values):
                heapq.heappush(frontier, (cost + weight * float(value), next(counter), child_key, cost, face))
    return None, expanded