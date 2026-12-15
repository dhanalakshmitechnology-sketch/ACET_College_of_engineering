from collections import deque
import time
from typing import Deque, Dict, Tuple

import psutil
from prometheus_client import Counter, Gauge, Histogram

from app.config import settings

# ------------------------------------------------------------------------------
# Prometheus Instrumentation Metrics
# ------------------------------------------------------------------------------
HTTP_REQUESTS_TOTAL = Counter(
    "acet_http_requests_total",
    "Total HTTP requests served by this backend node",
    ["node_id", "method", "endpoint", "status_code"],
)

HTTP_5XX_ERRORS_TOTAL = Counter(
    "acet_http_5xx_errors_total",
    "Total HTTP 5xx server errors on this backend node",
    ["node_id", "endpoint"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "acet_http_request_duration_seconds",
    "HTTP request latency distribution in seconds",
    ["node_id", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

ACTIVE_LAB_CONTAINERS = Gauge(
    "acet_active_lab_containers",
    "Number of active lab container sessions registered on this node",
    ["node_id"],
)

SIMULATED_CPU_UTILIZATION = Gauge(
    "acet_cpu_utilization_ratio",
    "Current effective CPU utilization ratio (0.0 - 1.0) on this backend node",
    ["node_id"],
)

SIMULATED_MEM_UTILIZATION = Gauge(
    "acet_memory_utilization_ratio",
    "Current effective memory utilization ratio (0.0 - 1.0) on this backend node",
    ["node_id"],
)

PROCESS_MEMORY_BYTES = Gauge(
    "acet_process_memory_bytes",
    "Resident memory in bytes for the FastAPI worker process",
    ["node_id"],
)


class LocalTelemetryTracker:
    """In-memory sliding-window tracker for fast local /api/metrics summaries."""

    def __init__(self, window_seconds: int = 30) -> None:
        self.window_seconds = window_seconds
        self._requests: Deque[Tuple[float, float, int]] = deque()
        self._simulated_cpu_pressure: float = 0.0
        self._simulated_mem_pressure: float = 0.0
        self._active_labs: int = 0
        self._process = psutil.Process()

    def record_request(self, duration_sec: float, status_code: int) -> None:
        now = time.monotonic()
        self._requests.append((now, duration_sec, status_code))
        self._prune(now)

    def set_simulated_pressure(self, cpu_ratio: float, mem_ratio: float) -> None:
        self._simulated_cpu_pressure = max(0.0, min(0.99, cpu_ratio))
        self._simulated_mem_pressure = max(0.0, min(0.99, mem_ratio))
        self.refresh_gauges()

    def set_active_labs(self, count: int) -> None:
        self._active_labs = max(0, count)
        ACTIVE_LAB_CONTAINERS.labels(node_id=settings.node_id).set(self._active_labs)

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        while self._requests and self._requests[0][0] < cutoff:
            self._requests.popleft()

    def refresh_gauges(self) -> Dict[str, float]:
        # Real container/process metrics blended with simulated lab workload pressure
        try:
            real_cpu = psutil.cpu_percent(interval=None) / 100.0
            real_mem = psutil.virtual_memory().percent / 100.0
            rss_bytes = float(self._process.memory_info().rss)
        except Exception:
            real_cpu, real_mem, rss_bytes = 0.08, 0.22, 64_000_000.0

        lab_cpu_load = min(0.55, self._active_labs * 0.025)
        effective_cpu = min(0.99, max(real_cpu, 0.06 + lab_cpu_load + self._simulated_cpu_pressure))
        effective_mem = min(0.99, max(real_mem * 0.65, 0.18 + (self._active_labs * 0.015) + self._simulated_mem_pressure))

        SIMULATED_CPU_UTILIZATION.labels(node_id=settings.node_id).set(round(effective_cpu, 4))
        SIMULATED_MEM_UTILIZATION.labels(node_id=settings.node_id).set(round(effective_mem, 4))
        PROCESS_MEMORY_BYTES.labels(node_id=settings.node_id).set(rss_bytes)

        return {
            "cpu_utilization": round(effective_cpu, 4),
            "memory_utilization": round(effective_mem, 4),
            "process_memory_mb": round(rss_bytes / (1024 * 1024), 2),
        }

    def snapshot(self) -> Dict[str, float]:
        now = time.monotonic()
        self._prune(now)
        gauges = self.refresh_gauges()

        total = len(self._requests)
        rps = total / float(self.window_seconds) if total > 0 else 0.0
        durations_ms = sorted(r[1] * 1000.0 for r in self._requests)
        errors_5xx = sum(1 for r in self._requests if r[2] >= 500)

        p95_ms = 0.0
        avg_ms = 0.0
        if durations_ms:
            avg_ms = sum(durations_ms) / len(durations_ms)
            p95_idx = min(len(durations_ms) - 1, int(0.95 * len(durations_ms)))
            p95_ms = durations_ms[p95_idx]

        return {
            "rps": round(rps, 2),
            "window_requests": total,
            "avg_latency_ms": round(avg_ms, 2),
            "p95_latency_ms": round(p95_ms, 2),
            "error_rate_5xx": round((errors_5xx / total) if total > 0 else 0.0, 4),
            "active_labs": self._active_labs,
            **gauges,
        }


telemetry_tracker = LocalTelemetryTracker(window_seconds=30)
