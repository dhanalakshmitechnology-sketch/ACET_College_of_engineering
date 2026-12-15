from dataclasses import dataclass, field
from typing import Dict, List
import httpx

from app.config import settings
from app.logging_config import logger


@dataclass
class ClusterMetricsSnapshot:
    rps: float = 0.0
    p95_latency_ms: float = 0.0
    avg_cpu_utilization: float = 0.0
    avg_mem_utilization: float = 0.0
    error_rate_5xx: float = 0.0
    up_nodes: List[str] = field(default_factory=list)
    down_nodes: List[str] = field(default_factory=list)
    per_node_cpu: Dict[str, float] = field(default_factory=dict)
    per_node_mem: Dict[str, float] = field(default_factory=dict)
    scrape_ok: bool = True


class PrometheusScraper:
    """Queries Prometheus HTTP API v1 for cluster and per-node telemetry."""

    def __init__(self) -> None:
        self.base_url = settings.prometheus_url.rstrip("/")

    async def _query(self, client: httpx.AsyncClient, promql: str) -> List[Dict]:
        resp = await client.get(
            f"{self.base_url}/api/v1/query",
            params={"query": promql},
            timeout=3.5,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("status") != "success":
            return []
        return payload.get("data", {}).get("result", [])

    @staticmethod
    def _first_float(results: List[Dict], default: float = 0.0) -> float:
        if not results:
            return default
        try:
            val = float(results[0]["value"][1])
            return default if val != val else val
        except Exception:
            return default

    async def scrape(self) -> ClusterMetricsSnapshot:
        snap = ClusterMetricsSnapshot()
        try:
            async with httpx.AsyncClient() as client:
                rps_res = await self._query(
                    client,
                    'sum(rate(acet_http_requests_total{endpoint!~"/metrics|/health|/ready"}[1m]))',
                )
                p95_res = await self._query(
                    client,
                    "histogram_quantile(0.95, sum(rate(acet_http_request_duration_seconds_bucket[1m])) by (le))",
                )
                cpu_res = await self._query(client, "acet_cpu_utilization_ratio")
                mem_res = await self._query(client, "acet_memory_utilization_ratio")
                err_res = await self._query(
                    client,
                    'sum(rate(acet_http_5xx_errors_total[1m])) / clamp_min(sum(rate(acet_http_requests_total{endpoint!~"/metrics|/health|/ready"}[1m])), 1)',
                )
                up_res = await self._query(client, 'up{job="acet-backend"}')

            snap.rps = round(self._first_float(rps_res, 0.0), 3)
            snap.p95_latency_ms = round(self._first_float(p95_res, 0.0) * 1000.0, 2)
            snap.error_rate_5xx = round(self._first_float(err_res, 0.0), 4)

            for item in cpu_res:
                node = item.get("metric", {}).get("node_id")
                if node:
                    val = float(item["value"][1])
                    if val == val:
                        snap.per_node_cpu[node] = round(val, 4)

            for item in mem_res:
                node = item.get("metric", {}).get("node_id")
                if node:
                    val = float(item["value"][1])
                    if val == val:
                        snap.per_node_mem[node] = round(val, 4)

            if snap.per_node_cpu:
                snap.avg_cpu_utilization = round(
                    sum(snap.per_node_cpu.values()) / len(snap.per_node_cpu), 4
                )
            if snap.per_node_mem:
                snap.avg_mem_utilization = round(
                    sum(snap.per_node_mem.values()) / len(snap.per_node_mem), 4
                )

            for item in up_res:
                node = item.get("metric", {}).get("node_id") or item.get("metric", {}).get("instance", "").split(":")[0]
                if not node:
                    continue
                is_up = float(item["value"][1]) >= 1.0
                if is_up:
                    snap.up_nodes.append(node)
                else:
                    snap.down_nodes.append(node)

        except Exception as exc:
            snap.scrape_ok = False
            logger.warning("Prometheus scrape failed", extra={"error": str(exc)})

        return snap
