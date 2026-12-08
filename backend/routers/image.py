import json
import sqlite3
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
import ollama
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from backend.state_store import StateStore
from config.settings import PROMPTS_DIR


router = APIRouter(prefix="/api/image", tags=["image"])


class ImageSettings(BaseModel):
    comfyui_url: str = "http://127.0.0.1:8188"
    comfyui_root_path: str = ""
    train_python_path: str = ""
    prompt_llm_model: str = ""
    ui_mode: Literal["easy", "advanced"] = "easy"
    default_gen_preset: str = "balanced"
    default_train_preset: str = "standard"

    @field_validator("comfyui_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Invalid ComfyUI URL")
        return value


class PromptAssistInput(BaseModel):
    text: str = Field(min_length=1, max_length=10000)
    model_family: Literal["sdxl", "flux"]
    trigger_words: list[str] = Field(default_factory=list, max_length=50)


def get_store() -> StateStore:
    return StateStore()


def _settings(store: StateStore) -> dict:
    with store._connect() as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            connection.execute("INSERT OR IGNORE INTO image_settings (id) VALUES (1)")
            return dict(connection.execute("SELECT * FROM image_settings WHERE id=1").fetchone())


@router.get("/settings")
def get_settings():
    return _settings(get_store())


@router.put("/settings")
def put_settings(data: ImageSettings):
    store = get_store()
    values = data.model_dump()
    with store._connect() as connection:
        with connection:
            connection.execute("INSERT OR IGNORE INTO image_settings (id) VALUES (1)")
            connection.execute(
                "UPDATE image_settings SET comfyui_url=?, comfyui_root_path=?, train_python_path=?, prompt_llm_model=?, ui_mode=?, default_gen_preset=?, default_train_preset=?, updated_at=CURRENT_TIMESTAMP WHERE id=1",
                tuple(values.values()),
            )
    return _settings(store)


@router.get("/status")
def get_status():
    url = _settings(get_store())["comfyui_url"]
    try:
        response = httpx.get(f"{url}/system_stats", timeout=2.0, follow_redirects=False, trust_env=False)
        connected = response.is_success
    except httpx.HTTPError:
        connected = False
    return {"connected": connected, "url": url}


@router.get("/models")
def get_models():
    store = get_store()
    root = _settings(store)["comfyui_root_path"].strip()
    checkpoints = []
    loras = []
    if root:
        for folder, target in (("checkpoints", checkpoints), ("loras", loras)):
            directory = Path(root) / "models" / folder
            if directory.is_dir():
                for path in sorted(directory.rglob("*")):
                    if path.is_file() and path.suffix.lower() in {".safetensors", ".ckpt", ".pt", ".pth"}:
                        target.append({"name": str(path.relative_to(directory)), "file_path": str(path), "trigger_word": "", "base_model": ""})
    with store._connect() as connection:
        connection.row_factory = sqlite3.Row
        trained = [dict(row) for row in connection.execute("SELECT * FROM trained_loras ORDER BY created_at DESC, id DESC")]
    by_path = {str(Path(item["file_path"]).resolve()).casefold(): item for item in loras}
    for item in trained:
        by_path[str(Path(item["file_path"]).resolve()).casefold()] = item
    return {"checkpoints": checkpoints, "loras": list(by_path.values()), "trained_loras": trained}


@router.post("/prompt-assist")
def prompt_assist(data: PromptAssistInput):
    model = _settings(get_store())["prompt_llm_model"].strip()
    if not model:
        raise HTTPException(status_code=400, detail="이미지 설정에서 프롬프트 변환용 Ollama 모델을 지정하세요.")
    if not data.text.strip():
        raise HTTPException(status_code=422, detail="변환할 내용을 입력하세요.")
    try:
        prompt_path = Path(PROMPTS_DIR) / "image_prompt_assist.md"
        if not prompt_path.is_file():
            prompt_path = Path(PROMPTS_DIR) / "image_prompt_assist.md.example"
        response = ollama.Client(timeout=120).generate(
            model=model,
            format="json",
            system=prompt_path.read_text(encoding="utf-8").strip(),
            prompt=json.dumps({"description": data.text, "model_family": data.model_family, "trigger_words": data.trigger_words}, ensure_ascii=False),
        )
        result = json.loads(response["response"])
        if not isinstance(result, dict) or not all(isinstance(result.get(key), str) for key in ("positive_prompt", "negative_prompt")):
            raise ValueError("Invalid prompt response")
        return {key: result[key] for key in ("positive_prompt", "negative_prompt")}
    except (ollama.ResponseError, httpx.HTTPError, ConnectionError, OSError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=502, detail=f"프롬프트 변환에 실패했습니다: {error}") from error


@router.get("/history")
def get_history():
    with get_store()._connect() as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT * FROM image_generations ORDER BY created_at DESC, id DESC")]


@router.get("/history/{generation_id}/image")
def get_history_image(generation_id: int):
    with get_store()._connect() as connection:
        row = connection.execute("SELECT image_path FROM image_generations WHERE id=?", (generation_id,)).fetchone()
    if not row or not Path(row[0]).is_file():
        raise HTTPException(status_code=404, detail="이미지 파일을 찾을 수 없습니다.")
    return FileResponse(row[0])


@router.delete("/history/{generation_id}")
def delete_history(generation_id: int):
    with get_store()._connect() as connection:
        with connection:
            deleted = connection.execute("DELETE FROM image_generations WHERE id=?", (generation_id,)).rowcount
    if not deleted:
        raise HTTPException(status_code=404, detail="생성 기록을 찾을 수 없습니다.")
    return {"deleted": generation_id}