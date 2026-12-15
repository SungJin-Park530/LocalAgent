import asyncio
import json
import subprocess
import tkinter as tk
from threading import Lock
from tkinter import filedialog

import httpx
import ollama
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from backend import comfy_server, vram
from backend.routers import image
from backend.services.system_metrics import SystemMetricsCollector

from utils.ollama_health import check_ollama_status, start_ollama_background, stop_ollama


router = APIRouter(prefix="/api/system", tags=["system"])
ollama_router = APIRouter(prefix="/api/ollama", tags=["system"])
_metrics_collector = SystemMetricsCollector()
_metrics_lock = Lock()


@router.get("/metrics")
def system_metrics() -> dict:
    with _metrics_lock:
        return _metrics_collector.collect()


async def _metrics_events(request: Request, collector: SystemMetricsCollector):
    while not await request.is_disconnected():
        started = asyncio.get_running_loop().time()
        sample = await asyncio.to_thread(collector.collect)
        yield f"data: {json.dumps(sample, allow_nan=False)}\n\n"
        await asyncio.sleep(max(0, 1.0 - (asyncio.get_running_loop().time() - started)))


@router.get("/metrics/stream")
async def system_metrics_stream(request: Request):
    return StreamingResponse(
        _metrics_events(request, SystemMetricsCollector()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _model_value(model, key):
    return model.get(key) if isinstance(model, dict) else getattr(model, key, None)


@router.get("/ai-runtime")
def ai_runtime() -> dict:
    status = check_ollama_status()
    loaded_models = None
    if status.get("connected"):
        try:
            response = ollama.Client(timeout=2.0).ps()
            models = _model_value(response, "models") or []
            loaded_models = []
            for model in models:
                name = _model_value(model, "name") or _model_value(model, "model")
                size = _model_value(model, "size_vram")
                loaded_models.append({"name": name, "size_vram_gb": size / (1024 ** 3) if size is not None else None,
                                      "expires_at": _model_value(model, "expires_at")})
        except (httpx.HTTPError, ollama.ResponseError, ConnectionError, OSError, ValueError, TypeError):
            pass
    url = image._settings(image.get_store())["comfyui_url"]
    comfy = comfy_server.manager.status(url)
    stats = None
    if comfy["status"] == "running":
        try:
            response = httpx.get(f"{url}/system_stats", timeout=1.0, follow_redirects=False, trust_env=False)
            response.raise_for_status()
            stats = response.json()
        except (httpx.HTTPError, ValueError):
            pass
    return {
        "ollama": {"status": status.get("status", "stopped"), "port": status.get("port"), "pid": status.get("pid"),
                   "loaded_models": loaded_models, "available_models": status.get("models", []) if status.get("connected") else None},
        "comfyui": {**comfy, "system_stats": stats},
    }


class OllamaModelRequest(BaseModel):
    model: str = Field(min_length=1, max_length=512)

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Model name cannot be blank")
        return value


def _set_ollama_model(model: str, keep_alive):
    try:
        ollama.Client(timeout=300.0).generate(model=model, prompt="", keep_alive=keep_alive)
    except (httpx.HTTPError, ollama.ResponseError, ConnectionError, OSError, ValueError) as error:
        raise HTTPException(status_code=502, detail=f"Ollama model action failed: {error}") from error


@router.post("/ollama/models/load")
def load_ollama_model(data: OllamaModelRequest) -> dict:
    _set_ollama_model(data.model, "-1")
    return {"success": True, "status": "loaded", "model": data.model}


@router.post("/ollama/models/unload")
def unload_ollama_model(data: OllamaModelRequest) -> dict:
    _set_ollama_model(data.model, 0)
    return {"success": True, "status": "unloaded", "model": data.model}


@router.post("/comfyui/vram/unload")
def unload_comfy_vram() -> dict:
    result = vram.unload_comfy_models(image._settings(image.get_store())["comfyui_url"])
    if not result["success"]:
        raise HTTPException(status_code=502, detail=result.get("detail", "ComfyUI is unavailable"))
    return result


@router.get("/ollama-status")
@ollama_router.get("/status")
def ollama_status() -> dict:
    return check_ollama_status()


@router.post("/ollama-start")
@ollama_router.post("/start")
def ollama_start() -> dict:
    result = start_ollama_background()
    if result["status"] == "error":
        raise HTTPException(status_code=503, detail=result["message"])
    return result


@router.post("/ollama-stop")
@ollama_router.post("/stop")
def ollama_stop() -> dict:
    try:
        return stop_ollama()
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (OSError, subprocess.SubprocessError) as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


def _pick_folder() -> str | None:
    root = tk.Tk()
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
        return filedialog.askdirectory(parent=root) or None
    finally:
        root.destroy()


@router.post("/pick-folder")
async def pick_folder() -> dict:
    try:
        path = await asyncio.to_thread(_pick_folder)
    except Exception as error:
        raise HTTPException(status_code=503, detail=f"Folder picker unavailable: {error}") from error
    return {"path": path}