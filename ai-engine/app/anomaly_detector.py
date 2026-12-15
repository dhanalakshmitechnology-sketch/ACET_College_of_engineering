from collections import deque
from dataclasses import dataclass
import math
from typing import Deque, List

from app.config import settings
from app.prometheus_scraper import ClusterMetricsSnapshot


@dataclass
class AnomalyReport:
    anomaly_score: float
    predicted_rps: float
    rps_slope: float
    is_surge_predicted: bool
    is_saturated: bool
    has_down_nodes: bool
    severity: str
    signals: List[str]


class TimeSeriesAnomalyDetector:
    """
    Lightweight statistical time-series detector combining:
    1. Sliding-window Z-score across RPS, latency, and CPU saturation.
    2. Ordinary Least Squares (OLS) linear trend slope for 60s traffic surge prediction.
    3. Threshold guardrails for 5xx spikes and node outages.
    """

    def __init__(self, window_size: int = 30) -> None:
        self.window_size = window_size
        self.rps_history: Deque[float] = deque(maxlen=window_size)
        self.cpu_history: Deque[float] = deque(maxlen=window_size)
        self.latency_history: Deque[float] = deque(maxlen=window_size)

    @staticmethod
    def _mean_std(values: List[float]) -> tuple[float, float]:
        if not values:
            return 0.0, 0.0
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / max(1, len(values))
        return mean, math.sqrt(variance)

    @staticmethod
    def _linear_slope(values: List[float]) -> float:
        n = len(values)
        if n < 4:
            return 0.0
        recent = values[-min(n, 8):]
        m = len(recent)
        x_mean = (m - 1) / 2.0
        y_mean = sum(recent) / m
        denom = sum((i - x_mean) ** 2 for i in range(m))
        if denom <= 1e-9:
            return 0.0
        num = sum((i - x_mean) * (recent[i] - y_mean) for i in range(m))
        return num / denom

    def evaluate(self, snap: ClusterMetricsSnapshot) -> AnomalyReport:
        self.rps_history.append(snap.rps)
        self.cpu_history.append(snap.avg_cpu_utilization)
        self.latency_history.append(snap.p95_latency_ms)

        signals: List[str] = []

        # 1. Z-score anomaly on RPS and latency
        rps_list = list(self.rps_history)
        rps_mean, rps_std = self._mean_std(rps_list[:-1] if len(rps_list) > 5 else rps_list)
        rps_z = ((snap.rps - rps_mean) / max(rps_std, 2.5)) if len(rps_list) >= 5 else 0.0

        lat_list = list(self.latency_history)
        lat_mean, lat_std = self._mean_std(lat_list[:-1] if len(lat_list) > 5 else lat_list)
        lat_z = ((snap.p95_latency_ms - lat_mean) / max(lat_std, 25.0)) if len(lat_list) >= 5 else 0.0

        # 2. Trend forecasting (6 steps ahead ~ 60 seconds)
        rps_slope = self._linear_slope(rps_list)
        predicted_rps = max(0.0, round(snap.rps + (rps_slope * 6.0), 2))

        # 3. Threshold & composite anomaly score [0.0, 1.0]
        score = 0.0
        if snap.avg_cpu_utilization >= settings.cpu_high_threshold:
            score += 0.35
            signals.append(
                f"CPU saturation at {snap.avg_cpu_utilization * 100:.1f}% (threshold {settings.cpu_high_threshold * 100:.0f}%)"
            )
        if snap.avg_mem_utilization >= settings.mem_high_threshold:
            score += 0.25
            signals.append(f"Memory saturation at {snap.avg_mem_utilization * 100:.1f}%")
        if snap.p95_latency_ms >= settings.latency_p95_threshold_ms:
            score += 0.25
            signals.append(f"P95 latency elevated at {snap.p95_latency_ms:.1f}ms")
        if snap.error_rate_5xx >= settings.error_rate_threshold:
            score += 0.30
            signals.append(f"HTTP 5xx error rate elevated at {snap.error_rate_5xx * 100:.2f}%")
        if rps_z > 2.0 or (rps_slope > 2.0 and predicted_rps > 25.0):
            score += 0.25
            signals.append(f"Traffic surge trajectory detected (current={snap.rps:.1f} RPS, predicted_60s={predicted_rps:.1f} RPS)")
        if snap.down_nodes:
            score += 0.45
            signals.append(f"Unhealthy/down backend nodes detected: {', '.join(snap.down_nodes)}")

        anomaly_score = round(min(1.0, max(score, min(0.5, max(rps_z, lat_z) * 0.12))), 3)
        is_surge_predicted = (rps_slope > 2.0 and predicted_rps > 25.0) or (rps_z > 2.2 and snap.rps > 15.0)
        is_saturated = (
            snap.avg_cpu_utilization >= settings.cpu_high_threshold
            or snap.avg_mem_utilization >= settings.mem_high_threshold
            or snap.p95_latency_ms >= settings.latency_p95_threshold_ms
        )
        has_down_nodes = len(snap.down_nodes) > 0

        severity = "INFO"
        if has_down_nodes or anomaly_score >= 0.7:
            severity = "CRITICAL"
        elif is_saturated or is_surge_predicted or anomaly_score >= 0.4:
            severity = "WARNING"

        return AnomalyReport(
            anomaly_score=anomaly_score,
            predicted_rps=predicted_rps,
            rps_slope=round(rps_slope, 3),
            is_surge_predicted=is_surge_predicted,
            is_saturated=is_saturated,
            has_down_nodes=has_down_nodes,
            severity=severity,
            signals=signals,
        )
