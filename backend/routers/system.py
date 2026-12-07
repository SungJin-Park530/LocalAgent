import asyncio
import tkinter as tk
from tkinter import filedialog

from fastapi import APIRouter, HTTPException

from utils.ollama_health import check_ollama_status, start_ollama_background


router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/ollama-status")
def ollama_status() -> dict:
    return check_ollama_status()


@router.post("/ollama-start")
def ollama_start() -> dict:
    result = start_ollama_background()
    if result["status"] == "error":
        raise HTTPException(status_code=503, detail=result["message"])
    return result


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