import json
from typing import Literal

import httpx
import ollama
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictInt, field_validator

import room_manager
from backend.runtime import room_state_lock
from backend.services.cube_solver import cfop_adapter, service
from backend.services.cube_solver.env import SOLVED_STATE, VALID_MOVES
from config.settings import DEFAULT_PROFILE, MODEL_PROFILES


router = APIRouter(prefix="/api/cube", tags=["cube"])


class ScrambleInput(BaseModel):
    depth: int = Field(default=8, ge=1, le=25)


class StateInput(BaseModel):
    state: list[StrictInt] = Field(min_length=54, max_length=54)

    @field_validator("state")
    @classmethod
    def valid_state(cls, value):
        return service.validate_state(value)


class MovesInput(StateInput):
    moves: list[str] = Field(max_length=1000)

    @field_validator("moves")
    @classmethod
    def valid_moves(cls, value):
        if any(move not in VALID_MOVES for move in value):
            raise ValueError("moves must contain valid cube rotation symbols")
        return value


class SolveInput(StateInput):
    max_nodes: int = Field(default=30000, ge=1, le=100000)
    method: str = Field(default="shortest", pattern="^(shortest|cfop)$")
    orientation: Literal["yellow_top", "white_top", "color_neutral"] = "yellow_top"


class ExplainInput(MovesInput):
    question: str | None = Field(default=None, max_length=2000)


@router.post("/scramble")
def scramble(data: ScrambleInput):
    state, moves = service.scramble(data.depth)
    return {"state": state, "scramble_moves": moves}


@router.post("/apply-moves")
def apply_moves(data: MovesInput):
    state, _ = service.apply_moves(data.state, data.moves)
    return {"state": state, "is_solved": state == SOLVED_STATE.tolist()}


@router.post("/solve")
def solve(data: SolveInput):
    try:
        if data.method == "cfop":
            return cfop_adapter.solve_cfop(data.state, orientation=data.orientation)
        return service.solve(data.state, data.max_nodes)
    except (OSError, ImportError, RuntimeError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=503, detail=f"큐브 풀이 모델을 사용할 수 없습니다: {error}") from error


@router.post("/explain")
def explain(data: ExplainInput):
    final_state, snapshots = service.apply_moves(data.state, data.moves)
    with room_state_lock:
        rooms = room_manager.load_room_state()
        profile_key = rooms["rooms"].get(rooms["active_room_id"], {}).get("model", DEFAULT_PROFILE)
    model = MODEL_PROFILES.get(profile_key, {}).get("name", profile_key)
    summary = {
        "face_order": ["U", "R", "F", "D", "L", "B"],
        "initial_state": data.state,
        "steps": [{"move": move, "state": state} for move, state in zip(data.moves, snapshots)],
        "is_solved": final_state == SOLVED_STATE.tolist(),
        "question": data.question,
    }
    prompt = ("다음 루빅스 큐브 상태와 수순을 바탕으로 각 회전의 의미와 상태 변화를 단계별로 "
              "설명하고 학습자를 코칭하세요. 주어진 정보에서 알 수 없는 내용은 추측하지 마세요.\n"
              + json.dumps(summary, ensure_ascii=False))
    try:
        response = ollama.Client(timeout=120).generate(model=model, prompt=prompt)
        text = response["response"].strip()
        if not text:
            raise ValueError("모델이 빈 응답을 반환했습니다")
        return {"explanation": text}
    except (ollama.ResponseError, httpx.HTTPError, ConnectionError, OSError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=503, detail=f"Ollama에 연결하거나 해설을 생성할 수 없습니다. 모델과 서버 상태를 확인하세요: {error}") from error