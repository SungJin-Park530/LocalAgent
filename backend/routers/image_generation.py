import asyncio
import base64
import binascii
import io
import json
import os
import secrets
import sqlite3
import warnings
from datetime import datetime
from pathlib import Path, PureWindowsPath
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from backend import comfy_image
from backend.vram import unload_ollama_models
from backend.routers import image
from backend.sse import format_sse_event
from config.settings import DATA_DIR


router = APIRouter(prefix="/api/image", tags=["image"])
MAX_REQUEST_BYTES = 28 * 1024 * 1024
MAX_PIXELS = 16_777_216


def model_name(value: str) -> str:
    path = PureWindowsPath(value)
    if not value.strip() or path.is_absolute() or path.root or path.drive or any(part in ("..", ".") for part in value.replace("\\", "/").split("/")) or "\x00" in value:
        raise ValueError("Model name must be a relative path")
    return value


class Lora(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: str = Field(min_length=1, max_length=512)
    weight: float = Field(ge=-2, le=2)
    _name = field_validator("name")(model_name)


class GenerationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["txt2img", "img2img"]
    prompt: str = Field(default="", max_length=10000)
    negative_prompt: str = Field(default="", max_length=10000)
    base_prompt: str = Field(default="", max_length=10000)
    base_negative_prompt: str = Field(default="", max_length=10000)
    base_model: str = Field(min_length=1, max_length=512)
    loras: list[Lora] = Field(default_factory=list, max_length=20)
    ratio: Literal["1:1", "16:9", "9:16"] = "1:1"
    preset: Literal["fast", "balanced", "high"] = "balanced"
    steps: int | None = Field(default=None, ge=1, le=150)
    cfg: float | None = Field(default=None, ge=1, le=30)
    seed: int | None = Field(default=None, ge=-1, le=2**53 - 1)
    batch: int = Field(default=1, ge=1, le=8)
    denoise: float = Field(default=0.7)
    reference_image_base64: str | None = Field(default=None, max_length=MAX_REQUEST_BYTES)
    reference_generation_id: int | None = Field(default=None, gt=0)
    _name = field_validator("base_model")(model_name)

    @model_validator(mode="after")
    def validate_reference(self):
        count = int(self.reference_image_base64 is not None) + int(self.reference_generation_id is not None)
        if (self.mode == "img2img" and count != 1) or (self.mode == "txt2img" and count != 0):
            raise ValueError("img2img requires exactly one reference; txt2img requires none")
        if not (self.prompt.strip() or self.base_prompt.strip()):
            raise ValueError("Prompt cannot be blank")
        if self.mode == "img2img" and not 0.05 <= self.denoise <= 1.0:
            raise ValueError("img2img denoise must be between 0.05 and 1.0")
        return self


class UpscaleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    generation_id: int = Field(gt=0)
    prompt: str | None = Field(default=None, max_length=10000)
    negative_prompt: str | None = Field(default=None, max_length=10000)
    base_prompt: str | None = Field(default=None, max_length=10000)
    base_negative_prompt: str | None = Field(default=None, max_length=10000)


async def read_json(request: Request, schema):
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_REQUEST_BYTES:
            raise HTTPException(413, "Request exceeds size limit")
    try:
        return schema.model_validate_json(bytes(content))
    except ValidationError as error:
        raise HTTPException(422, detail=error.errors(include_url=False, include_context=False, include_input=False)) from error


def generated_dir() -> Path:
    return Path(DATA_DIR) / "generated_images"


def generated_name(folder: Path, extension: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sequence = 1 + sum(1 for _ in folder.glob(f"{stamp}_*"))
    return f"{stamp}_{sequence:03d}_{uuid4().hex[:4]}.{extension}"


def delete_generated_file(image_path: str) -> bool:
    path = Path(image_path)
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    if path.is_symlink() or resolved.parent != generated_dir().resolve() or resolved.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp") or not resolved.is_file():
        return False
    try:
        os.remove(resolved)
    except OSError:
        return False
    return True


def safe_file(filename: str) -> Path:
    if not filename or filename in (".", "..") or "/" in filename or "\\" in filename or "\x00" in filename or PureWindowsPath(filename).drive or Path(filename).suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(404, "Image not found")
    root = generated_dir().resolve()
    path = (root / filename).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(404, "Image not found")
    return path


def validate_image(content: bytes) -> tuple[str, int, int]:
    if not content or len(content) > comfy_image.MAX_IMAGE_BYTES:
        raise ValueError("Invalid image size")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content)) as picture:
                image_format = picture.format
                width, height = picture.size
                if image_format not in ("PNG", "JPEG", "WEBP") or width * height > MAX_PIXELS or width < 1 or height < 1:
                    raise ValueError("Unsupported image format or dimensions")
                picture.verify()
        return {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[image_format], width, height
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise ValueError("Invalid image") from error


def reference_from_row(store, generation_id: int):
    with store._connect() as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute("SELECT * FROM image_generations WHERE id=?", (generation_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Generation not found")
    path = Path(row["image_path"])
    safe = safe_file(path.name)
    if path.resolve() != safe:
        raise HTTPException(404, "Image not found")
    if safe.stat().st_size > comfy_image.MAX_IMAGE_BYTES:
        raise HTTPException(422, "Image exceeds size limit")
    return dict(row), safe.read_bytes()


def save_generation(store, params: dict, content: bytes):
    extension, width, height = validate_image(content)
    folder = generated_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / generated_name(folder, extension)
    created = False
    try:
        with path.open("xb") as output:
            created = True
            output.write(content)
        with store._connect() as connection:
            connection.row_factory = sqlite3.Row
            with connection:
                cursor = connection.execute(
                    "INSERT INTO image_generations (mode, prompt, negative_prompt, base_prompt, base_negative_prompt, base_model, loras_json, width, height, steps, cfg, seed, image_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (params["mode"], params["prompt"], params["negative_prompt"], params.get("base_prompt", ""), params.get("base_negative_prompt", ""), params["base_model"], json.dumps(params["loras"], ensure_ascii=False), width, height, params["steps"], params["cfg"], params["seed"], str(path.resolve())),
                )
                return dict(connection.execute("SELECT * FROM image_generations WHERE id=?", (cursor.lastrowid,)).fetchone())
    except Exception:
        if created:
            path.unlink(missing_ok=True)
        raise


def stream(store, url: str, params: dict, reference: bytes | None = None, upscale: bool = False):
    async def events():
        try:
            workflow_params = {**params}
            for key, base_key in (("prompt", "base_prompt"), ("negative_prompt", "base_negative_prompt")):
                base = params.get(base_key, "").strip()
                user = params[key]
                workflow_params[key] = ", ".join(part for part in (base, user.strip()) if part) if base else user
            async for kind, payload in comfy_image.generate(url, workflow_params, reference, upscale):
                if kind == "image":
                    row = save_generation(store, params, payload)
                    yield format_sse_event("complete", {"generation": row, "image_url": f'/api/image/files/{Path(row["image_path"]).name}'})
                else:
                    yield format_sse_event(kind, payload)
        except Exception as error:
            yield format_sse_event("error", {"detail": str(error) or "Image generation failed"})
    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/generate")
async def generate_image(request: Request):
    data = await read_json(request, GenerationInput)
    store = image.get_store()
    reference = None
    if data.reference_generation_id is not None:
        _, reference = reference_from_row(store, data.reference_generation_id)
    elif data.reference_image_base64 is not None:
        encoded = data.reference_image_base64
        if encoded.startswith("data:"):
            header, separator, encoded = encoded.partition(",")
            if not separator or header not in ("data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"):
                raise HTTPException(422, "Invalid image data URL")
        try:
            reference = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as error:
            raise HTTPException(422, "Invalid base64 image") from error
    if reference is not None:
        try:
            validate_image(reference)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
    await asyncio.to_thread(unload_ollama_models)
    params = data.model_dump(exclude={"reference_image_base64", "reference_generation_id"})
    params["width"], params["height"] = comfy_image.RATIOS[data.ratio]
    default_steps, default_cfg = comfy_image.PRESETS[data.preset]
    params["steps"] = data.steps if data.steps is not None else default_steps
    params["cfg"] = data.cfg if data.cfg is not None else default_cfg
    params["denoise"] = 1.0 if data.mode == "txt2img" else data.denoise
    params["seed"] = data.seed if data.seed is not None and data.seed >= 0 else secrets.randbits(53)
    return stream(store, image._settings(store)["comfyui_url"], params, reference)


@router.post("/upscale")
async def upscale_image(request: Request):
    data = await read_json(request, UpscaleInput)
    store = image.get_store()
    row, reference = reference_from_row(store, data.generation_id)
    try:
        _, width, height = validate_image(reference)
        if width * height * 4 > MAX_PIXELS:
            raise ValueError("Upscaled image exceeds pixel limit")
        loras = json.loads(row["loras_json"])
        prompt_fields = {key: getattr(data, key) if getattr(data, key) is not None else row[key] for key in ("prompt", "negative_prompt", "base_prompt", "base_negative_prompt")}
        params = GenerationInput(mode="img2img", **prompt_fields, base_model=row["base_model"], loras=loras, steps=row["steps"], cfg=row["cfg"], seed=row["seed"], reference_generation_id=data.generation_id).model_dump()
    except (ValueError, ValidationError, TypeError) as error:
        raise HTTPException(422, "Invalid source image or generation parameters") from error
    await asyncio.to_thread(unload_ollama_models)
    params.update(width=width * 2, height=height * 2, batch=1, denoise=0.35)
    return stream(store, image._settings(store)["comfyui_url"], params, reference, True)


@router.get("/files/{filename}")
def get_generated_file(filename: str):
    return FileResponse(safe_file(filename))