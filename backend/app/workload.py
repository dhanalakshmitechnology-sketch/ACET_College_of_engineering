import asyncio
import hashlib
import math
import time
from typing import List

from app.logging_config import logger
from app.metrics import telemetry_tracker


class WorkloadSimulator:
    """Bounded CPU and memory workload generator for testing auto-scaling and failover."""

    def __init__(self) -> None:
        self._allocated_buffers: List[bytearray] = []
        self._active_spike_task: asyncio.Task | None = None
        self._spike_until: float = 0.0

    def run_cpu_compute_unit(self, iterations: int = 35_000) -> float:
        """Execute deterministic CPU math work (simulating compilation/grading/container init)."""
        start = time.perf_counter()
        acc = 0.0
        digest = b"acet-cloudscale-workload"
        for i in range(1, iterations + 1):
            acc += math.sqrt(i) * math.sin(i * 0.01)
            if i % 500 == 0:
                digest = hashlib.sha256(digest).digest()
        _ = acc, digest
        return round((time.perf_counter() - start) * 1000.0, 2)

    async def trigger_stress_spike(
        self,
        *,
        duration_seconds: int = 35,
        cpu_target: float = 0.86,
        memory_mb: int = 48,
    ) -> None:
        """Simulate exam-day CPU & memory saturation for a bounded duration."""
        self._spike_until = max(self._spike_until, time.monotonic() + duration_seconds)

        # Allocate bounded memory block to reflect real RSS growth without OOM
        capped_mb = max(4, min(memory_mb, 128))
        self._allocated_buffers.append(bytearray(capped_mb * 1024 * 1024))
        if len(self._allocated_buffers) > 2:
            self._allocated_buffers.pop(0)

        telemetry_tracker.set_simulated_pressure(cpu_ratio=cpu_target, mem_ratio=0.78)
        logger.warning(
            "Workload stress spike activated on backend node",
            extra={
                "duration_seconds": duration_seconds,
                "cpu_target": cpu_target,
                "allocated_mb": capped_mb,
            },
        )

        if self._active_spike_task is None or self._active_spike_task.done():
            self._active_spike_task = asyncio.create_task(self._maintain_spike())

    async def _maintain_spike(self) -> None:
        try:
            while time.monotonic() < self._spike_until:
                # Run short CPU burst in thread executor so event loop stays responsive to /health
                await asyncio.to_thread(self.run_cpu_compute_unit, 75_000)
                await asyncio.sleep(0.35)
        finally:
            self._allocated_buffers.clear()
            telemetry_tracker.set_simulated_pressure(cpu_ratio=0.0, mem_ratio=0.0)
            logger.info("Workload stress spike cooled down; baseline restored")


workload_sim = WorkloadSimulator()
