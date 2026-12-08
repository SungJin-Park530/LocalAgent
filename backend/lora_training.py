import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections import deque
from pathlib import Path


PRESETS = {
    "fast": {"epochs": 4, "learning_rate": 0.0001, "dim": 16, "alpha": 16, "resolution": 768},
    "standard": {"epochs": 10, "learning_rate": 0.0001, "dim": 32, "alpha": 16, "resolution": 1024},
    "high": {"epochs": 16, "learning_rate": 0.00008, "dim": 64, "alpha": 32, "resolution": 1024},
}

_PROGRESS = re.compile(r"(?<!\d)(\d+)\s*/\s*(\d+)\s*\[")
_LOSS = re.compile(r"\b(?:loss|avr_loss)\s*[=:]\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)")


def parse_progress(line: str) -> dict:
    result = {}
    progress = _PROGRESS.search(line)
    loss = _LOSS.search(line)
    if progress:
        result.update(step=int(progress.group(1)), total_steps=int(progress.group(2)))
    if loss:
        result["loss"] = float(loss.group(1))
    return result


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_CAPTION_BYTES = 64 * 1024
MAX_IMAGES = 1000
MAX_DATASET_BYTES = 2 * 1024 * 1024 * 1024


class LoraError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _is_link(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _reject_links(path: Path) -> None:
    for part in (path, *path.parents):
        if _is_link(part):
            raise LoraError("Symbolic links and junctions are not allowed")


def dataset_folder(value: str) -> Path:
    path = Path(value)
    if not value.strip() or not path.is_absolute() or ".." in path.parts:
        raise LoraError("Dataset folder must be an absolute path without traversal")
    _reject_links(path)
    if not path.is_dir():
        raise LoraError("Dataset folder does not exist")
    return path.resolve(strict=True)


def image_path(folder: Path, filename: str) -> Path:
    if not filename or filename in {".", ".."} or "/" in filename or "\\" in filename or Path(filename).name != filename:
        raise LoraError("Invalid image filename")
    path = folder / filename
    if path.suffix.lower() not in IMAGE_EXTENSIONS:
        raise LoraError("Unsupported image type")
    _reject_links(path)
    if not path.is_file():
        raise LoraError("Image not found", 404)
    if path.stat().st_size > MAX_IMAGE_BYTES or path.stat().st_size == 0:
        raise LoraError("Image size is invalid")
    return path


def caption_path(image: Path) -> Path:
    path = image.with_suffix(".txt")
    _reject_links(path)
    if path.exists() and not path.is_file():
        raise LoraError("Invalid caption path")
    return path


def read_image(path: Path) -> bytes:
    _reject_links(path)
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb") as source:
        content = source.read(MAX_IMAGE_BYTES + 1)
    if not content or len(content) > MAX_IMAGE_BYTES:
        raise LoraError("Image size is invalid")
    return content


def read_caption(path: Path) -> str:
    if not path.exists():
        return ""
    _reject_links(path)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as source:
            content = source.read(MAX_CAPTION_BYTES + 1)
        if len(content) > MAX_CAPTION_BYTES:
            raise LoraError("Caption is too large")
        return content.decode("utf-8")
    except UnicodeError as error:
        raise LoraError("Caption must be UTF-8") from error


def write_caption(path: Path, caption: str, overwrite: bool = True) -> None:
    encoded = caption.encode("utf-8")
    if len(encoded) > MAX_CAPTION_BYTES:
        raise LoraError("Caption is too large")
    _reject_links(path)
    if not overwrite:
        try:
            with path.open("xb") as target:
                target.write(encoded)
        except FileExistsError as error:
            raise LoraError("Caption already exists", 409) from error
        return
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as target:
            temporary = Path(target.name)
            target.write(encoded)
        _reject_links(path)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def list_images(folder: Path) -> list[Path]:
    images = []
    names = set()
    total = 0
    for path in sorted(folder.iterdir(), key=lambda item: item.name.casefold()):
        if path.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        path = image_path(folder, path.name)
        stem = path.stem.casefold()
        if stem in names:
            raise LoraError("Images must have unique caption filenames")
        names.add(stem)
        caption_path(path)
        images.append(path)
        total += path.stat().st_size
        if len(images) > MAX_IMAGES or total > MAX_DATASET_BYTES:
            raise LoraError("Dataset is too large")
    return images


def _relative_file(directory: Path, value: str, suffixes: set[str]) -> Path:
    relative = Path(value)
    if not value or relative.is_absolute() or relative.drive or any(part in {"..", "."} for part in relative.parts) or "\\" in value and os.name != "nt":
        raise LoraError("Invalid model path")
    path = directory / relative
    _reject_links(path)
    if path.suffix.lower() not in suffixes or not path.is_file():
        raise LoraError("Model checkpoint not found")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(directory.resolve(strict=True)):
        raise LoraError("Invalid model path")
    return resolved


def prepare_training(settings: dict, data: dict) -> dict:
    folder = dataset_folder(data["folder"])
    images = list_images(folder)
    if not images:
        raise LoraError("Dataset has no images")
    name = data["name"].strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}", name):
        raise LoraError("Invalid LoRA name")
    root_value = settings.get("comfyui_root_path", "").strip()
    python_value = settings.get("train_python_path", "").strip()
    if not root_value or not python_value:
        raise LoraError("ComfyUI root and training Python must be configured")
    root = Path(root_value)
    python = Path(python_value)
    if not root.is_absolute() or not python.is_absolute() or ".." in root.parts or ".." in python.parts:
        raise LoraError("Configured paths must be absolute")
    _reject_links(root)
    _reject_links(python)
    if not root.is_dir() or not python.is_file():
        raise LoraError("Configured root or Python does not exist")
    checkpoint = _relative_file(root / "models" / "checkpoints", data["base_model"], {".safetensors", ".ckpt"})
    output_dir = root / "models" / "loras"
    _reject_links(output_dir)
    if not output_dir.is_dir():
        raise LoraError("ComfyUI LoRA directory does not exist")
    destination = output_dir / f"{name}.safetensors"
    _reject_links(destination)
    if destination.exists():
        raise LoraError("LoRA already exists", 409)
    candidates = [python.parent / "sdxl_train_network.py", python.parent.parent / "sdxl_train_network.py", python.parent.parent.parent / "sdxl_train_network.py"]
    script = next((candidate for candidate in candidates if candidate.is_file() and not _is_link(candidate)), None)
    if script is None:
        raise LoraError("Could not find sdxl_train_network.py near training Python")
    _reject_links(script)
    options = dict(PRESETS[data["preset"]])
    options.update({key: data[key] for key in options if data.get(key) is not None})
    for image in images:
        read_caption(caption_path(image))
    return {"folder": folder, "images": images, "name": name, "checkpoint": checkpoint, "destination": destination, "python": python, "script": script, "options": options, "trigger_word": data["trigger_word"], "base_model": data["base_model"]}


def training_command(job: dict, dataset: Path, output: Path) -> list[str]:
    options = job["options"]
    return [str(job["python"]), "-u", str(job["script"]),
            "--pretrained_model_name_or_path", str(job["checkpoint"]),
            "--train_data_dir", str(dataset), "--output_dir", str(output),
            "--output_name", job["name"], "--save_model_as", "safetensors",
            "--network_module", "networks.lora", "--network_dim", str(options["dim"]),
            "--network_alpha", str(options["alpha"]), "--max_train_epochs", str(options["epochs"]),
            "--learning_rate", str(options["learning_rate"]),
            "--resolution", f'{options["resolution"]},{options["resolution"]}',
            "--caption_extension", ".txt", "--train_batch_size", "1", "--enable_bucket",
            "--mixed_precision", "bf16", "--gradient_checkpointing", "--optimizer_type", "AdamW8bit",
            "--cache_latents", "--sdpa"]


class TrainingManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.process = None
        self.thread = None
        self.stop_requested = False
        self.state = {"status": "idle", "step": 0, "total_steps": 0, "loss": None, "logs": []}

    def status(self) -> dict:
        with self.lock:
            return {**self.state, "current_step": self.state["step"], "logs": list(self.state["logs"])}

    def start(self, job: dict, store) -> dict:
        with self.lock:
            if self.state["status"] == "running" or (self.thread is not None and self.thread.is_alive()):
                raise LoraError("A training job is already running", 409)
            self.stop_requested = False
            self.process = None
            self.state = {"status": "running", "step": 0, "total_steps": 0, "loss": None, "logs": deque(maxlen=100), "name": job["name"], "error": None, "file_path": None}
            thread = threading.Thread(target=self._run, args=(job, store), daemon=True)
            self.thread = thread
            thread.start()
            return {**self.state, "current_step": 0, "logs": []}

    def stop(self) -> dict:
        with self.lock:
            if self.state["status"] != "running":
                raise LoraError("No training job is running", 409)
            self.stop_requested = True
            process = self.process
        if process is not None and process.poll() is None:
            if os.name == "nt":
                try:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=10, check=True)
                except (OSError, subprocess.SubprocessError):
                    if process.poll() is None:
                        process.kill()
            else:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
        return self.status()

    def _record(self, line: str) -> None:
        line = line.strip()
        if line:
            with self.lock:
                self.state["logs"].append(line[-4000:])
                self.state.update(parse_progress(line))

    def _run(self, job: dict, store) -> None:
        try:
            with tempfile.TemporaryDirectory(prefix="lora-training-") as temporary:
                root = Path(temporary)
                dataset = root / "dataset"
                subset = dataset / "1_images"
                subset.mkdir(parents=True)
                output = root / "output"
                output.mkdir()
                for image in job["images"]:
                    source = image_path(job["folder"], image.name)
                    (subset / source.name).write_bytes(read_image(source))
                    caption = read_caption(caption_path(source))
                    (subset / f"{source.stem}.txt").write_text(caption, encoding="utf-8")
                with self.lock:
                    if self.stop_requested:
                        self.state["status"] = "stopped"
                        return
                    self.process = subprocess.Popen(training_command(job, dataset, output), cwd=str(job["script"].parent), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
                    process = self.process
                buffer = ""
                while True:
                    character = process.stdout.read(1)
                    if not character:
                        break
                    if character in "\r\n":
                        self._record(buffer)
                        buffer = ""
                    else:
                        buffer = (buffer + character)[-4000:]
                self._record(buffer)
                returncode = process.wait()
                with self.lock:
                    if self.stop_requested:
                        self.state["status"] = "stopped"
                        return
                    if returncode != 0:
                        raise RuntimeError(f"Training exited with code {returncode}")
                    result = output / f'{job["name"]}.safetensors'
                    if _is_link(result) or not result.is_file() or result.stat().st_size == 0:
                        raise RuntimeError("Training did not produce a model")
                    self._publish(result, job, store)
                    self.state["status"] = "completed"
                    self.state["file_path"] = str(job["destination"])
        except Exception as error:
            process = self.process
            if process is not None and process.poll() is None:
                try:
                    if os.name == "nt":
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=10, check=True)
                    else:
                        process.kill()
                except (OSError, subprocess.SubprocessError):
                    if process.poll() is None:
                        process.kill()
            with self.lock:
                self.state["status"] = "stopped" if self.stop_requested else "failed"
                self.state["error"] = str(error)
        finally:
            with self.lock:
                self.process = None

    @staticmethod
    def _publish(source: Path, job: dict, store) -> None:
        destination = job["destination"]
        _reject_links(destination)
        created = False
        try:
            with destination.open("xb") as target:
                created = True
                with source.open("rb") as model:
                    shutil.copyfileobj(model, target)
            with store._connect() as connection, connection:
                connection.execute("INSERT INTO trained_loras (name, file_path, trigger_word, base_model) VALUES (?, ?, ?, ?)", (job["name"], str(destination), job["trigger_word"], job["base_model"]))
        except Exception:
            if created:
                destination.unlink(missing_ok=True)
            raise


manager = TrainingManager()