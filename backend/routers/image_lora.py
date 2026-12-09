import mimetypes
from pathlib import Path
from typing import Literal

import httpx
import ollama
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from backend import lora_training
from backend.vram import unload_ollama_models, yield_comfy_vram
from backend.routers import image
from config.settings import PROMPTS_DIR


router = APIRouter(prefix="/api/image/lora", tags=["image-lora"])


class DatasetInput(BaseModel):
    folder: str = Field(min_length=1, max_length=4096)


class CaptionInput(DatasetInput):
    filename: str = Field(min_length=1, max_length=255)
    caption: str = Field(max_length=lora_training.MAX_CAPTION_BYTES)


class AutoTagInput(DatasetInput):
    trigger_word: str = Field(min_length=1, max_length=200)
    overwrite: bool = False


class TrainInput(DatasetInput):
    name: str = Field(min_length=1, max_length=100)
    trigger_word: str = Field(min_length=1, max_length=200)
    base_model: str = Field(min_length=1, max_length=4096)
    preset: Literal["fast", "standard", "high"] = "standard"
    epochs: int | None = Field(default=None, ge=1, le=1000)
    learning_rate: float | None = Field(default=None, gt=0, le=1, allow_inf_nan=False)
    dim: int | None = Field(default=None, ge=1, le=1024)
    alpha: int | None = Field(default=None, ge=1, le=1024)
    resolution: int | None = Field(default=None, ge=256, le=2048, multiple_of=64)


def _error(error: lora_training.LoraError) -> HTTPException:
    return HTTPException(status_code=error.status_code, detail=str(error))


@router.post("/dataset")
def dataset(data: DatasetInput):
    try:
        folder = lora_training.dataset_folder(data.folder)
        return {"folder": str(folder), "images": [{"filename": path.name, "caption": lora_training.read_caption(lora_training.caption_path(path))} for path in lora_training.list_images(folder)]}
    except lora_training.LoraError as error:
        raise _error(error) from error
    except OSError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/dataset/image")
def dataset_image(folder: str = Query(min_length=1, max_length=4096), filename: str = Query(min_length=1, max_length=255)):
    try:
        path = lora_training.image_path(lora_training.dataset_folder(folder), filename)
        return Response(lora_training.read_image(path), media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", headers={"X-Content-Type-Options": "nosniff"})
    except lora_training.LoraError as error:
        raise _error(error) from error
    except OSError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.put("/caption")
def caption(data: CaptionInput):
    try:
        folder = lora_training.dataset_folder(data.folder)
        path = lora_training.image_path(folder, data.filename)
        lora_training.write_caption(lora_training.caption_path(path), data.caption)
        return {"filename": path.name, "caption": data.caption}
    except lora_training.LoraError as error:
        raise _error(error) from error
    except OSError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/auto-tag")
def auto_tag(data: AutoTagInput):
    trigger = data.trigger_word.strip()
    if not trigger:
        raise HTTPException(status_code=422, detail="Trigger word cannot be empty")
    model = image._settings(image.get_store())["tagger_model"].strip()
    if not model:
        raise HTTPException(status_code=400, detail="이미지 설정에서 데이터셋 자동 태깅용 비전 모델을 지정하세요.")
    try:
        folder = lora_training.dataset_folder(data.folder)
        images = lora_training.list_images(folder)
        if not images:
            raise lora_training.LoraError("Dataset has no images")
        if not data.overwrite and any(lora_training.caption_path(path).exists() for path in images):
            raise lora_training.LoraError("Caption already exists; set overwrite to true", 409)
        client = ollama.Client(timeout=120)
        yield_comfy_vram()
        prompt_path = Path(PROMPTS_DIR) / "image_auto_tag.md"
        if not prompt_path.is_file():
            prompt_path = Path(PROMPTS_DIR) / "image_auto_tag.md.example"
        prompt = prompt_path.read_text(encoding="utf-8").strip()
        results = []
        for path in images:
            response = client.generate(model=model, prompt=prompt, images=[lora_training.read_image(lora_training.image_path(folder, path.name))])
            tags = response["response"].strip().strip(", ")
            if not tags:
                raise ValueError("Vision model returned an empty caption")
            caption = f"{trigger}, {tags}"
            if len(caption.encode("utf-8")) > lora_training.MAX_CAPTION_BYTES:
                raise ValueError("Vision model returned an oversized caption")
            results.append((path, caption))
        for path, text in results:
            lora_training.image_path(folder, path.name)
            lora_training.write_caption(lora_training.caption_path(path), text, overwrite=data.overwrite)
        return {"images": [{"filename": path.name, "caption": text} for path, text in results]}
    except lora_training.LoraError as error:
        raise _error(error) from error
    except (ollama.ResponseError, httpx.HTTPError, ConnectionError, OSError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=502, detail=f"Auto-tag failed: {error}") from error


@router.post("/train", status_code=202)
def train(data: TrainInput):
    if not data.trigger_word.strip():
        raise HTTPException(status_code=422, detail="Trigger word cannot be empty")
    try:
        store = image.get_store()
        image_settings = image._settings(store)
        job = lora_training.prepare_training(image_settings, data.model_dump())
        unload_ollama_models()
        return lora_training.manager.start(job, store)
    except lora_training.LoraError as error:
        raise _error(error) from error
    except OSError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/train/status")
def train_status():
    return lora_training.manager.status()


@router.post("/train/stop")
def stop_training():
    try:
        return lora_training.manager.stop()
    except lora_training.LoraError as error:
        raise _error(error) from error