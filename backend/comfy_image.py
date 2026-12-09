"""SDXL workflow construction and ComfyUI integration."""

import asyncio
import io
import json
import re
from urllib.parse import urlencode, urlsplit, urlunsplit
from uuid import uuid4

import httpx
import websockets
from PIL import Image

PRESETS = {"fast": (16, 5.5), "balanced": (24, 6.0), "high": (32, 6.5)}
RATIOS = {"1:1": (1024, 1024), "16:9": (1216, 832), "9:16": (832, 1216)}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
TIMEOUT_SECONDS = 900

_WEIGHT_START = r"(?<![\w.:])-?\d+(?:\.\d+)?::"
_NAI_WEIGHT = re.compile(rf"(?<![\w.:])(-?\d+(?:\.\d+)?)::(?:(?P<closed>(?:(?!{_WEIGHT_START}|::).)+)::|(?P<open>[^,\n]+))", re.DOTALL)


def convert_weight_syntax(text: str) -> str:
    """Convert NovelAI `1.2::tag::` weights to ComfyUI `(tag:1.2)`; an unclosed weight ends at the next comma."""
    def replace(match: re.Match) -> str:
        body = (match.group("closed") or match.group("open")).strip()
        return f"({body}:{match.group(1)})" if body else match.group(0)

    return _NAI_WEIGHT.sub(replace, text)


def build_workflow(params: dict, uploaded_image: str | None = None, upscale: bool = False) -> dict:
    steps = max(1, params.get("steps") or 1)
    cfg = params.get("cfg")
    cfg = 6.0 if cfg is None or cfg <= 0 else max(1.0, cfg)
    denoise = 0.35 if upscale else 1.0 if params.get("mode") == "txt2img" else params.get("denoise", 0.7)
    graph = {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": params["base_model"]}},
    }
    model, clip = ["1", 0], ["1", 1]
    for index, lora in enumerate(params.get("loras", [])):
        node = f"lora_{index}"
        graph[node] = {"class_type": "LoraLoader", "inputs": {
            "model": model, "clip": clip, "lora_name": lora["name"],
            "strength_model": lora["weight"], "strength_clip": lora["weight"],
        }}
        model, clip = [node, 0], [node, 1]
    graph["clip"] = {"class_type": "CLIPSetLastLayer", "inputs": {"clip": clip, "stop_at_clip_layer": -2}}
    graph["positive"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": convert_weight_syntax(params["prompt"])}}
    graph["negative"] = {"class_type": "CLIPTextEncode", "inputs": {"clip": ["clip", 0], "text": convert_weight_syntax(params["negative_prompt"])}}
    if uploaded_image is None:
        graph["latent"] = {"class_type": "EmptyLatentImage", "inputs": {
            "width": params["width"], "height": params["height"], "batch_size": params["batch"],
        }}
        latent = ["latent", 0]
    else:
        graph["load"] = {"class_type": "LoadImage", "inputs": {"image": uploaded_image}}
        image = ["load", 0]
        if upscale:
            graph["scale"] = {"class_type": "ImageScaleBy", "inputs": {
                "image": image, "upscale_method": "bicubic", "scale_by": 2.0,
            }}
            image = ["scale", 0]
        graph["encode"] = {"class_type": "VAEEncode", "inputs": {"pixels": image, "vae": ["1", 2]}}
        latent = ["encode", 0]
        if params["batch"] > 1:
            graph["repeat"] = {"class_type": "RepeatLatentBatch", "inputs": {"samples": latent, "amount": params["batch"]}}
            latent = ["repeat", 0]
    graph["sampler"] = {"class_type": "KSampler", "inputs": {
        "model": model, "positive": ["positive", 0], "negative": ["negative", 0], "latent_image": latent,
        "seed": params["seed"], "steps": steps, "cfg": cfg,
        "sampler_name": "euler_ancestral", "scheduler": "normal", "denoise": denoise,
    }}
    graph["decode"] = {"class_type": "VAEDecode", "inputs": {"samples": ["sampler", 0], "vae": ["1", 2]}}
    graph["save"] = {"class_type": "SaveImage", "inputs": {"images": ["decode", 0], "filename_prefix": "localagent"}}
    return graph


async def _download(client: httpx.AsyncClient, url: str, params: dict) -> bytes:
    async with client.stream("GET", url, params=params) as response:
        response.raise_for_status()
        content = bytearray()
        async for chunk in response.aiter_bytes():
            content.extend(chunk)
            if len(content) > MAX_IMAGE_BYTES:
                raise ValueError("ComfyUI image exceeds the size limit")
        return bytes(content)


async def generate(url: str, params: dict, reference: bytes | None = None, upscale: bool = False):
    client_id = str(uuid4())
    parsed = urlsplit(url)
    ws_url = urlunsplit(("wss" if parsed.scheme == "https" else "ws", parsed.netloc,
                         parsed.path.rstrip("/") + "/ws", urlencode({"clientId": client_id}), ""))
    async with asyncio.timeout(TIMEOUT_SECONDS):
        async with httpx.AsyncClient(timeout=60, follow_redirects=False, trust_env=False) as client:
            async with websockets.connect(ws_url, open_timeout=10, max_size=2 * 1024 * 1024, proxy=None) as socket:
                uploaded = None
                if reference is not None:
                    with Image.open(io.BytesIO(reference)) as picture:
                        extension, content_type = {"PNG": ("png", "image/png"), "JPEG": ("jpg", "image/jpeg"), "WEBP": ("webp", "image/webp")}[picture.format]
                    response = await client.post(f"{url}/upload/image", files={"image": (f"reference.{extension}", reference, content_type)}, data={"overwrite": "false", "type": "input"})
                    response.raise_for_status()
                    upload = response.json()
                    uploaded = f'{upload["subfolder"]}/{upload["name"]}' if upload.get("subfolder") else upload["name"]
                response = await client.post(f"{url}/prompt", json={"prompt": build_workflow(params, uploaded, upscale), "client_id": client_id})
                response.raise_for_status()
                prompt_id = response.json()["prompt_id"]
                while True:
                    message = await socket.recv()
                    if not isinstance(message, str):
                        continue
                    event = json.loads(message)
                    data = event.get("data", {})
                    if data.get("prompt_id") != prompt_id:
                        continue
                    event_type = event.get("type")
                    if event_type == "progress":
                        step, maximum = data.get("value"), data.get("max")
                        if isinstance(step, (int, float)) and isinstance(maximum, (int, float)) and maximum > 0:
                            yield "progress", {"step": step, "max_steps": maximum, "percent": min(100, max(0, step / maximum * 100))}
                    elif event_type in ("execution_error", "execution_interrupted"):
                        raise RuntimeError(str(data.get("exception_message") or "ComfyUI execution failed"))
                    elif event_type == "executing" and data.get("node") is None:
                        break
                response = await client.get(f"{url}/history/{prompt_id}")
                response.raise_for_status()
                outputs = response.json().get(prompt_id, {}).get("outputs", {})
                images = [image for output in outputs.values() for image in output.get("images", [])]
                if not images:
                    raise ValueError("ComfyUI returned no output images")
                for image in images:
                    content = await _download(client, f"{url}/view", {key: image.get(key, "") for key in ("filename", "subfolder", "type")})
                    yield "image", content