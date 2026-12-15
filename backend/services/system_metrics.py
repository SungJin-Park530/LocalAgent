import ipaddress
import os
import socket
import time

import psutil
import pynvml


GIB = 1024 ** 3
MIB = 1024 ** 2


def gpu_metrics():
    initialized = False
    try:
        pynvml.nvmlInit()
        initialized = True
        if not pynvml.nvmlDeviceGetCount():
            return None
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        memory = pynvml.nvmlDeviceGetMemoryInfo(handle)

        def optional(function, *args):
            try:
                return function(*args)
            except pynvml.NVMLError:
                return None

        name = pynvml.nvmlDeviceGetName(handle)
        utilization = optional(pynvml.nvmlDeviceGetUtilizationRates, handle)
        power = optional(pynvml.nvmlDeviceGetPowerUsage, handle)
        return {
            "name": name.decode() if isinstance(name, bytes) else name,
            "util_percent": utilization.gpu if utilization is not None else None,
            "vram_used_gb": memory.used / GIB,
            "vram_total_gb": memory.total / GIB,
            "vram_percent": memory.used / memory.total * 100 if memory.total else 0,
            "temp_c": optional(pynvml.nvmlDeviceGetTemperature, handle, pynvml.NVML_TEMPERATURE_GPU),
            "power_w": power / 1000 if power is not None else None,
        }
    except (pynvml.NVMLError, OSError):
        return None
    finally:
        if initialized:
            try:
                pynvml.nvmlShutdown()
            except pynvml.NVMLError:
                pass


def _disk_counter(partition, counters):
    device = os.path.basename(partition.device).lower()
    mount = partition.mountpoint.rstrip("\\/").lower()
    for name, counter in counters.items():
        disk = name.lower()
        if disk == device or disk == mount or mount in disk.split():
            return name, counter
    for name, counter in counters.items():
        if device.startswith(name.lower()) and name:
            return name, counter
    return None, None


def _active_interfaces():
    stats = psutil.net_if_stats()
    active = set()
    for name, addresses in psutil.net_if_addrs().items():
        if name not in stats or not stats[name].isup:
            continue
        for address in addresses:
            if address.family not in (socket.AF_INET, socket.AF_INET6):
                continue
            try:
                if not ipaddress.ip_address(address.address.split("%")[0]).is_loopback:
                    active.add(name)
                    break
            except ValueError:
                continue
    return active


def _rate(current, previous, elapsed, scale):
    if previous is None or elapsed <= 0:
        return 0.0
    return max(0, current - previous) / elapsed / scale


class SystemMetricsCollector:
    def __init__(self):
        self.previous_time = None
        self.previous_disks = {}
        self.previous_network = {}

    def collect(self):
        now = time.monotonic()
        elapsed = now - self.previous_time if self.previous_time is not None else 0
        frequency = psutil.cpu_freq()
        memory = psutil.virtual_memory()
        disk_counters = psutil.disk_io_counters(perdisk=True) or {}
        disks = []
        for partition in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(partition.mountpoint)
            except (OSError, PermissionError):
                continue
            name, counter = _disk_counter(partition, disk_counters)
            previous = self.previous_disks.get(name)
            disks.append({
                "device": partition.device, "mountpoint": partition.mountpoint,
                "used_gb": usage.used / GIB, "total_gb": usage.total / GIB, "percent": usage.percent,
                "read_mb_s": _rate(counter.read_bytes, previous.read_bytes if previous else None, elapsed, MIB) if counter else None,
                "write_mb_s": _rate(counter.write_bytes, previous.write_bytes if previous else None, elapsed, MIB) if counter else None,
            })
        network_counters = psutil.net_io_counters(pernic=True) or {}
        active = _active_interfaces()
        send = recv = 0.0
        for name in active:
            counter = network_counters.get(name)
            previous = self.previous_network.get(name)
            if counter:
                send += _rate(counter.bytes_sent, previous.bytes_sent if previous else None, elapsed, 125)
                recv += _rate(counter.bytes_recv, previous.bytes_recv if previous else None, elapsed, 125)
        self.previous_time = now
        self.previous_disks = disk_counters
        self.previous_network = {name: network_counters[name] for name in active if name in network_counters}
        return {
            "cpu": {"percent": psutil.cpu_percent(interval=None), "freq_ghz": frequency.current / 1000 if frequency else None,
                    "cores": psutil.cpu_count(logical=False), "threads": psutil.cpu_count(logical=True)},
            "ram": {"used_gb": memory.used / GIB, "total_gb": memory.total / GIB, "percent": memory.percent},
            "gpu": gpu_metrics(), "disks": disks, "network": {"send_kbps": send, "recv_kbps": recv},
        }