"""Best-effort VRAM handoff between ComfyUI and Ollama."""

import httpx
import ollama


def unload_comfy_models(url: str) -> dict:
    try:
        response = httpx.post(
            f"{url}/free",
            json={"unload_models": True, "free_memory": True},
            timeout=1.5,
            follow_redirects=False,
            trust_env=False,
        )
        response.raise_for_status()
        return {"success": True, "status": "unloaded"}
    except httpx.HTTPError as error:
        return {"success": False, "status": "unavailable", "detail": str(error)}


def unload_ollama_models() -> dict:
    try:
        client = ollama.Client(timeout=2.0)
        response = client.ps()
        models = response.get("models", []) if isinstance(response, dict) else getattr(response, "models", [])
        names = []
        for model in models:
            name = model.get("name") if isinstance(model, dict) else getattr(model, "name", None)
            if isinstance(name, str) and name:
                names.append(name)
        for name in names:
            client.generate(model=name, prompt="", keep_alive=0)
        return {"success": True, "status": "unloaded" if names else "already_empty", "models": names}
    except (httpx.HTTPError, ollama.ResponseError, ConnectionError, OSError, ValueError, TypeError) as error:
        return {"success": False, "status": "unavailable", "detail": str(error)}


def yield_comfy_vram() -> dict:
    from backend.routers import image

    return unload_comfy_models(image._settings(image.get_store())["comfyui_url"])