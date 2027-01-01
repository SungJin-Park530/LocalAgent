from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.access_log import configure_access_log
from backend.routers import chat, coding, cube, image, image_generation, image_lora, messages, system, tools_workspace


load_dotenv(Path(__file__).resolve().parents[1] / ".env")
configure_access_log()
app = FastAPI(title="Local Agent API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(system.router)
app.include_router(system.ollama_router)
app.include_router(coding.router)
app.include_router(chat.router)
app.include_router(messages.router)
app.include_router(image.router)
app.include_router(image_generation.router)
app.include_router(image_lora.router)
app.include_router(cube.router)
app.include_router(tools_workspace.router)