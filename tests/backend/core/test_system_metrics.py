import asyncio
import json
from types import SimpleNamespace

import pytest

from backend.services import system_metrics
from backend.routers import system


def test_collector_rates_and_gpu_fallback(monkeypatch):
    metrics = system_metrics
    samples = iter([10.0, 10.5])
    monkeypatch.setattr(metrics.time, "monotonic", lambda: next(samples))
    monkeypatch.setattr(metrics.psutil, "cpu_freq", lambda: SimpleNamespace(current=2500))
    monkeypatch.setattr(metrics.psutil, "cpu_percent", lambda interval: 25.0)
    monkeypatch.setattr(metrics.psutil, "cpu_count", lambda logical: 8 if logical else 4)
    monkeypatch.setattr(metrics.psutil, "virtual_memory", lambda: SimpleNamespace(used=metrics.GIB, total=2 * metrics.GIB, percent=50))
    monkeypatch.setattr(metrics.psutil, "disk_partitions", lambda all: [SimpleNamespace(device="/dev/sda1", mountpoint="/")])
    monkeypatch.setattr(metrics.psutil, "disk_usage", lambda path: SimpleNamespace(used=metrics.GIB, total=2 * metrics.GIB, percent=50))
    disks = iter([{"sda1": SimpleNamespace(read_bytes=0, write_bytes=0)}, {"sda1": SimpleNamespace(read_bytes=metrics.MIB, write_bytes=2 * metrics.MIB)}])
    monkeypatch.setattr(metrics.psutil, "disk_io_counters", lambda perdisk: next(disks))
    network = iter([{"eth0": SimpleNamespace(bytes_sent=0, bytes_recv=0)}, {"eth0": SimpleNamespace(bytes_sent=1024, bytes_recv=2048)}])
    monkeypatch.setattr(metrics.psutil, "net_io_counters", lambda pernic: next(network))
    monkeypatch.setattr(metrics, "_active_interfaces", lambda: {"eth0"})
    monkeypatch.setattr(metrics.pynvml, "nvmlInit", lambda: (_ for _ in ()).throw(metrics.pynvml.NVMLError(1)))
    collector = metrics.SystemMetricsCollector()
    first = collector.collect()
    second = collector.collect()
    assert first["gpu"] is None
    assert first["cpu"] == {"percent": 25.0, "freq_ghz": 2.5, "cores": 4, "threads": 8}
    assert first["ram"]["used_gb"] == 1
    assert second["disks"][0]["read_mb_s"] == 2
    assert second["disks"][0]["write_mb_s"] == 4
    assert second["network"] == {"send_kbps": 16.384, "recv_kbps": 32.768}


def test_gpu_absent_is_null_and_shutdown(monkeypatch):
    calls = []
    monkeypatch.setattr(system_metrics.pynvml, "nvmlInit", lambda: None)
    monkeypatch.setattr(system_metrics.pynvml, "nvmlDeviceGetCount", lambda: 0)
    monkeypatch.setattr(system_metrics.pynvml, "nvmlShutdown", lambda: calls.append(True))
    assert system_metrics.gpu_metrics() is None
    assert calls == [True]


def test_gpu_metrics_collects_supported_values(monkeypatch):
    nvml = system_metrics.pynvml
    monkeypatch.setattr(nvml, "nvmlInit", lambda: None)
    monkeypatch.setattr(nvml, "nvmlShutdown", lambda: None)
    monkeypatch.setattr(nvml, "nvmlDeviceGetCount", lambda: 1)
    monkeypatch.setattr(nvml, "nvmlDeviceGetHandleByIndex", lambda index: "gpu")
    monkeypatch.setattr(nvml, "nvmlDeviceGetMemoryInfo", lambda handle: SimpleNamespace(used=system_metrics.GIB, total=4 * system_metrics.GIB))
    monkeypatch.setattr(nvml, "nvmlDeviceGetName", lambda handle: b"GPU")
    monkeypatch.setattr(nvml, "nvmlDeviceGetUtilizationRates", lambda handle: SimpleNamespace(gpu=42))
    monkeypatch.setattr(nvml, "nvmlDeviceGetPowerUsage", lambda handle: 125000)
    monkeypatch.setattr(nvml, "nvmlDeviceGetTemperature", lambda *args: 60)
    assert system_metrics.gpu_metrics() == {"name": "GPU", "util_percent": 42, "vram_used_gb": 1,
                                             "vram_total_gb": 4, "vram_percent": 25, "temp_c": 60, "power_w": 125}
    monkeypatch.setattr(nvml, "nvmlDeviceGetPowerUsage", lambda handle: (_ for _ in ()).throw(nvml.NVMLError(3)))
    assert system_metrics.gpu_metrics()["power_w"] is None


def test_metrics_endpoint(client, monkeypatch):
    monkeypatch.setattr(system, "_metrics_collector", SimpleNamespace(collect=lambda: {"gpu": None}))
    response = client.get("/api/system/metrics")
    assert response.status_code == 200
    assert response.json() == {"gpu": None}


def test_stream_sends_data_and_stops_on_disconnect(monkeypatch):
    checks = iter([False, True])
    sleeps = []

    async def disconnected():
        return next(checks)

    async def sleep(delay):
        sleeps.append(delay)

    async def to_thread(function):
        return function()

    monkeypatch.setattr(system.asyncio, "sleep", sleep)
    monkeypatch.setattr(system.asyncio, "to_thread", to_thread)

    async def run():
        times = iter([10.0, 10.25])
        monkeypatch.setattr(system.asyncio, "get_running_loop", lambda: SimpleNamespace(time=lambda: next(times)))
        request = SimpleNamespace(is_disconnected=disconnected)
        collector = SimpleNamespace(collect=lambda: {"cpu": {"percent": 5}})
        return [event async for event in system._metrics_events(request, collector)]

    events = asyncio.run(run())
    assert len(events) == 1
    assert json.loads(events[0].removeprefix("data: ")) == {"cpu": {"percent": 5}}
    assert sleeps == [pytest.approx(0.75)]