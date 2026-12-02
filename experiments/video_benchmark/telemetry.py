"""Benchmark summaries. Percentiles use the declared nearest-rank method."""

import json
import math
import threading
import time
from datetime import datetime, timezone
from pathlib import Path


def percentile(values, percentile_value):
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    rank = max(1, math.ceil(percentile_value / 100.0 * len(ordered)))
    return ordered[rank - 1]


def latency_summary(values):
    return {name: percentile(values, number) for name, number in (("p50", 50), ("p95", 95), ("p99", 99))}


def default_cpu_reader():
    try:
        import os
        import psutil
        process = psutil.Process(os.getpid())
        memory = psutil.virtual_memory()
        return {
            "process_rss_bytes": process.memory_info().rss,
            "process_cpu_percent": process.cpu_percent(),
            "system_cpu_percent": psutil.cpu_percent(),
            "system_memory_used_bytes": memory.used,
            "system_memory_total_bytes": memory.total,
        }
    except Exception as error:
        return {"error": f"cpu telemetry unavailable: {type(error).__name__}: {error}"}


def default_gpu_reader():
    try:
        import pynvml
        pynvml.nvmlInit()
        devices = []
        try:
            for index in range(pynvml.nvmlDeviceGetCount()):
                handle = pynvml.nvmlDeviceGetHandleByIndex(index)
                item = {"index": index}
                try:
                    item["name"] = pynvml.nvmlDeviceGetName(handle)
                    if isinstance(item["name"], bytes):
                        item["name"] = item["name"].decode("utf-8", errors="replace")
                except Exception as error:
                    item["name_error"] = str(error)
                for key, call, scale in (
                    ("memory_used_bytes", lambda: pynvml.nvmlDeviceGetMemoryInfo(handle).used, 1),
                    ("memory_total_bytes", lambda: pynvml.nvmlDeviceGetMemoryInfo(handle).total, 1),
                    ("utilization_gpu_percent", lambda: pynvml.nvmlDeviceGetUtilizationRates(handle).gpu, 1),
                    ("utilization_memory_percent", lambda: pynvml.nvmlDeviceGetUtilizationRates(handle).memory, 1),
                    ("power_watts", lambda: pynvml.nvmlDeviceGetPowerUsage(handle), 0.001),
                    ("temperature_c", lambda: pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU), 1),
                    ("clock_sm_mhz", lambda: pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_SM), 1),
                    ("clock_memory_mhz", lambda: pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_MEM), 1),
                ):
                    try:
                        item[key] = call() * scale
                    except Exception as error:
                        item[key] = None
                        item[key + "_error"] = f"{type(error).__name__}: {error}"
                devices.append(item)
        finally:
            pynvml.nvmlShutdown()
        return devices
    except Exception as error:
        return {"devices": [], "error": f"GPU telemetry unavailable: {type(error).__name__}: {error}"}


class ResourceTelemetry:
    """Interval-aligned raw process/system/GPU samples, all best effort."""

    def __init__(self, output_path, interval_seconds=1.0, cpu_reader=None, gpu_reader=None,
                 monotonic=time.perf_counter, wall_clock=None):
        self.output_path = Path(output_path)
        self.interval_seconds = float(interval_seconds)
        if self.interval_seconds <= 0:
            raise ValueError("resource telemetry interval must be positive")
        self.cpu_reader = cpu_reader or default_cpu_reader
        self.gpu_reader = gpu_reader or default_gpu_reader
        self.monotonic = monotonic
        self.wall_clock = wall_clock or (lambda: datetime.now(timezone.utc).isoformat())
        self.started_monotonic = monotonic()
        self.rows = []
        self._stop = threading.Event()
        self._thread = None
        self._closed = False

    def record(self):
        try:
            cpu = self.cpu_reader()
        except Exception as error:
            cpu = {"error": f"{type(error).__name__}: {error}"}
        try:
            gpu = self.gpu_reader()
            gpu_error = None
            if isinstance(gpu, dict):
                gpu, gpu_error = gpu["devices"], gpu.get("error")
        except Exception as error:
            gpu, gpu_error = [], f"{type(error).__name__}: {error}"
        row = {
            "wall_ts": self.wall_clock(),
            "elapsed_seconds": max(0.0, self.monotonic() - self.started_monotonic),
            "cpu": cpu, "gpu": gpu,
        }
        if gpu_error:
            row["gpu_error"] = gpu_error
        self.rows.append(row)
        return row

    def _run(self):
        self.record()
        while not self._stop.wait(self.interval_seconds):
            self.record()

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="video-resource-telemetry", daemon=True)
            self._thread.start()

    def close(self):
        if self._closed:
            return
        if self._thread is not None:
            self._stop.set()
            self._thread.join()
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.output_path.write_text(
            "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n" for row in self.rows),
            encoding="utf-8",
        )
        self._closed = True

