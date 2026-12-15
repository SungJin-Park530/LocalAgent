import json
import re
import sqlite3
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

import httpx
import ollama
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator

from backend.state_store import StateStore
from backend.image_defaults import DEFAULT_NEGATIVE_PROMPT, DEFAULT_POSITIVE_PREFIX
from config import settings
from config.settings import PROMPTS_DIR


router = APIRouter(prefix="/api/image", tags=["image"])

EXCLUSION_PATTERN = re.compile(r"없|제외|빼|빼고|말고|않|금지|without|exclude|avoid|\bno\b", re.IGNORECASE)


def _merge_tags(*values: str) -> str:
    tags = []
    seen = set()
    for value in values:
        for item in value.split(","):
            tag = item.strip()
            if tag and tag.casefold() not in seen:
                tags.append(tag)
                seen.add(tag.casefold())
    return ", ".join(tags)


class ImageSettings(BaseModel):
    comfyui_url: str = "http://127.0.0.1:8188"
    comfyui_root_path: str = ""
    train_python_path: str = ""
    prompt_llm_model: str = ""
    tagger_model: str = ""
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
    model_family: Literal["sdxl", "illustrious", "flux"]
    trigger_words: list[str] = Field(default_factory=list, max_length=50)


class BatchDeleteInput(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    delete_file: bool = False


class PromptPresetInput(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    base_prompt: str = Field(default="", max_length=10000)
    base_negative_prompt: str = Field(default="", max_length=10000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Preset name cannot be blank")
        return value.strip()


def get_store() -> StateStore:
    return StateStore()


@router.get("/presets")
def get_prompt_presets():
    with get_store()._connect() as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT * FROM image_prompt_presets ORDER BY id")]


@router.post("/presets", status_code=201)
def create_prompt_preset(data: PromptPresetInput):
    with get_store()._connect() as connection:
        connection.row_factory = sqlite3.Row
        with connection:
            cursor = connection.execute("INSERT INTO image_prompt_presets (name, base_prompt, base_negative_prompt) VALUES (?, ?, ?)", (data.name, data.base_prompt, data.base_negative_prompt))
            return dict(connection.execute("SELECT * FROM image_prompt_presets WHERE id=?", (cursor.lastrowid,)).fetchone())


@router.delete("/presets/{preset_id}")
def delete_prompt_preset(preset_id: int):
    with get_store()._connect() as connection:
        with connection:
            if not connection.execute("DELETE FROM image_prompt_presets WHERE id=?", (preset_id,)).rowcount:
                raise HTTPException(404, "Preset not found")
    return {"deleted": preset_id}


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
                "UPDATE image_settings SET comfyui_url=?, comfyui_root_path=?, train_python_path=?, prompt_llm_model=?, tagger_model=?, ui_mode=?, default_gen_preset=?, default_train_preset=?, updated_at=CURRENT_TIMESTAMP WHERE id=1",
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


@router.post("/vram/unload")
def unload_vram():
    from backend.vram import unload_comfy_models

    return unload_comfy_models(_settings(get_store())["comfyui_url"])


@router.post("/server/start")
def start_server():
    from backend.comfy_server import manager

    values = _settings(get_store())
    try:
        return manager.start(values["comfyui_url"], values["comfyui_root_path"])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except OSError as error:
        raise HTTPException(status_code=502, detail=f"ComfyUI 시작 실패: {error}") from error


@router.post("/server/stop")
def stop_server():
    import subprocess
    from backend.comfy_server import manager

    try:
        return manager.stop(_settings(get_store())["comfyui_url"])
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (OSError, subprocess.SubprocessError) as error:
        raise HTTPException(status_code=502, detail=f"ComfyUI 종료 실패: {error}") from error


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
        response = ollama.Client(timeout=settings.IMAGE_PROMPT_ASSIST_TIMEOUT).generate(
            model=model,
            format="json",
            options={"temperature": settings.IMAGE_PROMPT_ASSIST_TEMPERATURE, "top_p": settings.IMAGE_PROMPT_ASSIST_TOP_P, "num_ctx": settings.IMAGE_PROMPT_ASSIST_NUM_CTX, "num_predict": settings.IMAGE_PROMPT_ASSIST_NUM_PREDICT},
            keep_alive=settings.IMAGE_PROMPT_ASSIST_KEEP_ALIVE,
            system=prompt_path.read_text(encoding="utf-8").strip(),
            prompt=json.dumps({"description": data.text, "model_family": data.model_family, "trigger_words": data.trigger_words}, ensure_ascii=False),
        )
        result = json.loads(response["response"])
        if not isinstance(result, dict) or not all(isinstance(result.get(key), str) for key in ("positive_prompt", "negative_prompt")):
            raise ValueError("Invalid prompt response")
        evidence = result.get("negative_evidence", "")
        additional_negative = result["negative_prompt"] if isinstance(evidence, str) and evidence.strip() and evidence in data.text and EXCLUSION_PATTERN.search(evidence) else ""
        return {
            "positive_prompt": _merge_tags(DEFAULT_POSITIVE_PREFIX, *data.trigger_words, result["positive_prompt"]),
            "negative_prompt": _merge_tags(DEFAULT_NEGATIVE_PROMPT, additional_negative),
        }
    except (httpx.TimeoutException, TimeoutError):
        return {"positive_prompt": _merge_tags(DEFAULT_POSITIVE_PREFIX, *data.trigger_words), "negative_prompt": DEFAULT_NEGATIVE_PROMPT, "warning": "프롬프트 변환이 지연되어 기본 태그만 적용했습니다. 입력 내용은 변환되지 않았습니다."}
    except (ollama.ResponseError, httpx.HTTPError, ConnectionError, OSError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=502, detail=f"프롬프트 변환에 실패했습니다: {error}") from error


@router.get("/history")
def get_history(q: str = Query(default="", max_length=200)):
    sql = "SELECT * FROM image_generations"
    params = []
    keyword = q.strip()
    if keyword:
        pattern = "%" + keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        columns = ("prompt", "negative_prompt", "base_model", "loras_json", "CAST(seed AS TEXT)")
        sql += " WHERE " + " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in columns)
        params = [pattern] * len(columns)
    with get_store()._connect() as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(sql + " ORDER BY created_at DESC, id DESC", params)]


@router.get("/history/{generation_id}/image")
def get_history_image(generation_id: int):
    with get_store()._connect() as connection:
        row = connection.execute("SELECT image_path FROM image_generations WHERE id=?", (generation_id,)).fetchone()
    if not row or not Path(row[0]).is_file():
        raise HTTPException(status_code=404, detail="이미지 파일을 찾을 수 없습니다.")
    return FileResponse(row[0])


def _delete_generations(ids: list[int], delete_file: bool) -> tuple[list[int], int]:
    from backend.routers import image_generation

    unique = list(dict.fromkeys(ids))
    marks = ",".join("?" * len(unique))
    with get_store()._connect() as connection:
        with connection:
            rows = connection.execute(f"SELECT id, image_path FROM image_generations WHERE id IN ({marks})", unique).fetchall()
            connection.execute(f"DELETE FROM image_generations WHERE id IN ({marks})", unique)
    files = sum(1 for _, path in rows if delete_file and image_generation.delete_generated_file(path))
    return [row[0] for row in rows], files


@router.post("/history/batch-delete")
def batch_delete_history(data: BatchDeleteInput):
    deleted, files = _delete_generations(data.ids, data.delete_file)
    return {"deleted": deleted, "files_deleted": files}


@router.delete("/history/{generation_id}")
def delete_history(generation_id: int, delete_file: bool = False):
    deleted, files = _delete_generations([generation_id], delete_file)
    if not deleted:
        raise HTTPException(status_code=404, detail="생성 기록을 찾을 수 없습니다.")
    return {"deleted": generation_id, "file_deleted": files == 1}