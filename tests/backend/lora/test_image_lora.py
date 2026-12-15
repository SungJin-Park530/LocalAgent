import io
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import lora_training
from backend import vram
from backend.main import app
from backend.routers import image
from backend.state_store import StateStore


@pytest.fixture
def environment(tmp_path, monkeypatch):
    store = StateStore(tmp_path / "state.db")
    monkeypatch.setattr(image, "get_store", lambda: store)
    manager = lora_training.TrainingManager()
    monkeypatch.setattr(lora_training, "manager", manager)
    folder = tmp_path / "dataset"
    folder.mkdir()
    (folder / "sample.png").write_bytes(b"image-data")
    root = tmp_path / "comfy"
    checkpoints = root / "models" / "checkpoints"
    checkpoints.mkdir(parents=True)
    (checkpoints / "base.safetensors").write_bytes(b"base")
    (root / "models" / "loras").mkdir()
    scripts = tmp_path / "sd-scripts"
    python = scripts / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.touch()
    (scripts / "sdxl_train_network.py").touch()
    image._settings(store)
    with store._connect() as connection, connection:
        connection.execute("UPDATE image_settings SET comfyui_root_path=?, train_python_path=?, prompt_llm_model=?, tagger_model=? WHERE id=1", (str(root), str(python), "text-model", "vision"))
    monkeypatch.setattr("backend.routers.image_lora.unload_ollama_models", lambda: {"success": True, "status": "already_empty"})
    monkeypatch.setattr("backend.routers.image_lora.yield_comfy_vram", lambda: {"success": True, "status": "unloaded"})
    with TestClient(app) as client:
        yield client, store, folder, root, manager
    if manager.thread is not None:
        manager.thread.join(timeout=5)


def request_data(folder, **extra):
    return {"folder": str(folder), "name": "character", "trigger_word": "mytrigger", "base_model": "base.safetensors", "preset": "standard", **extra}


def test_progress_and_presets():
    assert lora_training.parse_progress("steps:  30%|###| 3/10 [00:01<00:03, 1.0it/s, avr_loss=1.2e-2]") == {"step": 3, "total_steps": 10, "loss": 0.012}
    assert lora_training.parse_progress("loss: .5") == {"loss": 0.5}
    assert lora_training.parse_progress("startup") == {}
    assert lora_training.PRESETS == {
        "fast": {"epochs": 4, "learning_rate": 0.0001, "dim": 16, "alpha": 16, "resolution": 768},
        "standard": {"epochs": 10, "learning_rate": 0.0001, "dim": 32, "alpha": 16, "resolution": 1024},
        "high": {"epochs": 16, "learning_rate": 0.00008, "dim": 64, "alpha": 32, "resolution": 1024},
    }


def test_dataset_preview_and_caption(environment):
    client, _, folder, _, _ = environment
    response = client.post("/api/image/lora/dataset", json={"folder": str(folder)})
    assert response.json()["images"] == [{"filename": "sample.png", "caption": ""}]
    preview = client.get("/api/image/lora/dataset/image", params={"folder": str(folder), "filename": "sample.png"})
    assert preview.content == b"image-data"
    assert preview.headers["x-content-type-options"] == "nosniff"
    assert client.put("/api/image/lora/caption", json={"folder": str(folder), "filename": "sample.png", "caption": "new caption"}).status_code == 200
    assert (folder / "sample.txt").read_text(encoding="utf-8") == "new caption"
    assert client.post("/api/image/lora/dataset", json={"folder": str(folder)}).json()["images"][0]["caption"] == "new caption"


@pytest.mark.parametrize("filename", ["../outside.png", "..\\outside.png", "/outside.png", "sample.txt"])
def test_filename_traversal(environment, filename):
    client, _, folder, _, _ = environment
    assert client.get("/api/image/lora/dataset/image", params={"folder": str(folder), "filename": filename}).status_code == 400
    assert client.put("/api/image/lora/caption", json={"folder": str(folder), "filename": filename, "caption": "x"}).status_code == 400


def test_dataset_traversal_size_and_duplicate_stems(environment):
    client, _, folder, _, _ = environment
    assert client.post("/api/image/lora/dataset", json={"folder": str(folder / "..")}).status_code == 400
    assert client.post("/api/image/lora/dataset", json={"folder": "relative"}).status_code == 400
    (folder / "sample.jpg").write_bytes(b"duplicate")
    assert client.post("/api/image/lora/dataset", json={"folder": str(folder)}).status_code == 400
    (folder / "sample.jpg").unlink()
    with (folder / "sample.png").open("wb") as image_file:
        image_file.truncate(lora_training.MAX_IMAGE_BYTES + 1)
    assert client.get("/api/image/lora/dataset/image", params={"folder": str(folder), "filename": "sample.png"}).status_code == 400


def test_symlink_rejected(environment, tmp_path):
    client, _, folder, _, _ = environment
    outside = tmp_path / "outside.txt"
    outside.write_text("untouched", encoding="utf-8")
    try:
        (folder / "sample.txt").symlink_to(outside)
    except OSError:
        pytest.skip("Creating symlinks requires OS permission")
    assert client.put("/api/image/lora/caption", json={"folder": str(folder), "filename": "sample.png", "caption": "changed"}).status_code == 400
    assert client.post("/api/image/lora/dataset", json={"folder": str(folder)}).status_code == 400
    assert outside.read_text(encoding="utf-8") == "untouched"


def test_auto_tag_conflict_and_explicit_overwrite(environment, monkeypatch):
    client, _, folder, _, _ = environment
    calls = []

    class FakeVision:
        def generate(self, **kwargs):
            calls.append(kwargs)
            return {"response": "red coat, outdoors"}

    monkeypatch.setattr(image.ollama, "Client", lambda **kwargs: FakeVision())
    payload = {"folder": str(folder), "trigger_word": "mytrigger"}
    response = client.post("/api/image/lora/auto-tag", json=payload)
    assert response.json()["images"][0]["caption"] == "mytrigger, red coat, outdoors"
    assert calls[0]["model"] == "vision"
    assert calls[0]["images"] == [b"image-data"]
    assert client.post("/api/image/lora/auto-tag", json=payload).status_code == 409
    assert len(calls) == 1
    assert client.post("/api/image/lora/auto-tag", json={**payload, "overwrite": True}).status_code == 200


def test_auto_tag_requires_dedicated_tagger_model(environment):
    client, store, folder, _, _ = environment
    with store._connect() as connection, connection:
        connection.execute("UPDATE image_settings SET tagger_model='' WHERE id=1")
    response = client.post("/api/image/lora/auto-tag", json={"folder": str(folder), "trigger_word": "mytrigger"})
    assert response.status_code == 400
    assert "비전 모델" in response.json()["detail"]


def fake_success(monkeypatch, recorded):
    class FakeProcess:
        def __init__(self, command, **kwargs):
            recorded.append((command, kwargs))
            dataset = Path(command[command.index("--train_data_dir") + 1]) / "1_images"
            assert (dataset / "sample.png").read_bytes() == b"image-data"
            assert (dataset / "sample.txt").read_text(encoding="utf-8") == "caption"
            output = Path(command[command.index("--output_dir") + 1])
            (output / "character.safetensors").write_bytes(b"trained-model")
            self.stdout = io.StringIO("steps: 1/2 [00:00, loss=0.25]\rsteps: 2/2 [00:01, loss=0.1]\n")

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

    monkeypatch.setattr(lora_training.subprocess, "Popen", FakeProcess)


def test_training_success_and_command(environment, monkeypatch):
    client, store, folder, root, manager = environment
    (folder / "sample.txt").write_text("caption", encoding="utf-8")
    recorded = []
    fake_success(monkeypatch, recorded)
    response = client.post("/api/image/lora/train", json=request_data(folder, epochs=3, dim=12))
    assert response.status_code == 202
    manager.thread.join(timeout=5)
    status = client.get("/api/image/lora/train/status").json()
    assert status["status"] == "completed"
    assert (status["step"], status["total_steps"], status["loss"]) == (2, 2, 0.1)
    assert status["current_step"] == 2
    command = recorded[0][0]
    for option in ("--gradient_checkpointing", "--cache_latents", "--sdpa", "--enable_bucket"):
        assert option in command
    for option, value in (("--mixed_precision", "bf16"), ("--optimizer_type", "AdamW8bit"), ("--network_module", "networks.lora"), ("--network_dim", "12"), ("--network_alpha", "16"), ("--max_train_epochs", "3"), ("--resolution", "1024,1024")):
        assert command[command.index(option) + 1] == value
    destination = root / "models" / "loras" / "character.safetensors"
    assert destination.read_bytes() == b"trained-model"
    with store._connect() as connection:
        assert connection.execute("SELECT name, file_path, trigger_word, base_model FROM trained_loras").fetchone() == ("character", str(destination), "mytrigger", "base.safetensors")
    assert sorted(path.name for path in folder.iterdir()) == ["sample.png", "sample.txt"]
    assert client.post("/api/image/lora/train", json=request_data(folder)).status_code == 409


def test_db_failure_removes_published_file(environment, monkeypatch):
    client, store, folder, root, manager = environment
    (folder / "sample.txt").write_text("caption", encoding="utf-8")
    fake_success(monkeypatch, [])
    with store._connect() as connection, connection:
        connection.execute("CREATE TRIGGER reject_lora BEFORE INSERT ON trained_loras BEGIN SELECT RAISE(ABORT, 'rejected'); END")
    assert client.post("/api/image/lora/train", json=request_data(folder)).status_code == 202
    manager.thread.join(timeout=5)
    assert manager.status()["status"] == "failed"
    assert not (root / "models" / "loras" / "character.safetensors").exists()


def test_model_path_and_destination_rejected(environment):
    client, _, folder, root, _ = environment
    assert client.post("/api/image/lora/train", json=request_data(folder, base_model="../secret.ckpt")).status_code == 400
    assert client.post("/api/image/lora/train", json=request_data(folder, name="../secret")).status_code == 400
    destination = root / "models" / "loras" / "character.safetensors"
    destination.write_bytes(b"existing")
    assert client.post("/api/image/lora/train", json=request_data(folder)).status_code == 409
    assert destination.read_bytes() == b"existing"


def test_destination_race_preserves_existing_file(environment, monkeypatch):
    client, store, folder, root, manager = environment
    (folder / "sample.txt").write_text("caption", encoding="utf-8")
    destination = root / "models" / "loras" / "character.safetensors"
    fake_success(monkeypatch, [])
    fake_process = lora_training.subprocess.Popen

    def create_competing_file(*args, **kwargs):
        process = fake_process(*args, **kwargs)
        destination.write_bytes(b"competing-model")
        return process

    monkeypatch.setattr(lora_training.subprocess, "Popen", create_competing_file)
    assert client.post("/api/image/lora/train", json=request_data(folder)).status_code == 202
    manager.thread.join(timeout=5)
    assert manager.status()["status"] == "failed"
    assert destination.read_bytes() == b"competing-model"
    with store._connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM trained_loras").fetchone()[0] == 0


def test_training_process_failure(environment, monkeypatch):
    client, store, folder, root, manager = environment

    class FailedProcess:
        stdout = io.StringIO("trainer failed\n")

        def __init__(self, *args, **kwargs):
            pass

        def wait(self, timeout=None):
            return 7

        def poll(self):
            return 7

    monkeypatch.setattr(lora_training.subprocess, "Popen", FailedProcess)
    assert client.post("/api/image/lora/train", json=request_data(folder)).status_code == 202
    manager.thread.join(timeout=5)
    status = manager.status()
    assert status["status"] == "failed"
    assert "code 7" in status["error"]
    assert "trainer failed" in status["logs"]
    assert not (root / "models" / "loras" / "character.safetensors").exists()
    with store._connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM trained_loras").fetchone()[0] == 0


def test_stop_and_single_job(environment, monkeypatch):
    client, _, folder, _, manager = environment
    ready = threading.Event()
    finished = threading.Event()

    class BlockingOutput:
        def read(self, size):
            ready.set()
            assert finished.wait(5)
            return ""

    class FakeProcess:
        pid = 123
        stdout = BlockingOutput()

        def __init__(self, *args, **kwargs):
            pass

        def poll(self):
            return 0 if finished.is_set() else None

        def wait(self, timeout=None):
            assert finished.wait(5)
            return -1

        def terminate(self):
            finished.set()

        def kill(self):
            finished.set()

    monkeypatch.setattr(lora_training.subprocess, "Popen", FakeProcess)
    monkeypatch.setattr(lora_training.subprocess, "run", lambda *args, **kwargs: finished.set())
    assert client.post("/api/image/lora/train", json=request_data(folder)).status_code == 202
    assert ready.wait(5)
    assert client.post("/api/image/lora/train", json=request_data(folder)).status_code == 409
    assert client.post("/api/image/lora/train/stop").status_code == 200
    manager.thread.join(timeout=5)
    assert manager.status()["status"] == "stopped"
    assert client.post("/api/image/lora/train/stop").status_code == 409