import os
import subprocess

import httpx
import ollama


def check_ollama_status() -> dict:
    try:
        response = ollama.Client(timeout=1.0).list()
        models = sorted({item.model for item in response.models if item.model})
        return {"connected": True, "message": "Ollama is responding.", "models": models}
    except ollama.ResponseError as error:
        return {"connected": True, "message": f"Ollama returned an error: {error}", "models": []}
    except (ConnectionError, httpx.RequestError, OSError) as error:
        return {"connected": False, "message": f"Ollama is not reachable: {error}", "models": []}


def start_ollama_background() -> dict:
    status = check_ollama_status()
    if status["connected"]:
        return {"status": "already_running", "message": status["message"], "models": status["models"]}

    options = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        options["startupinfo"] = startupinfo
    else:
        options["start_new_session"] = True

    try:
        subprocess.Popen(["ollama", "serve"], shell=False, **options)
    except OSError as error:
        return {"status": "error", "message": f"Could not start Ollama: {error}", "models": []}
    return {"status": "starting", "message": "Ollama start requested.", "models": []}