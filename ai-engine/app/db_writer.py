import json
from typing import Any, Dict, Optional
import uuid

import asyncpg

from app.config import settings
from app.logging_config import logger


def _pg_dsn() -> str:
    return settings.database_url.replace("postgresql+asyncpg://", "postgresql://")


class TelemetryDatabaseWriter:
    """Persists AI telemetry decisions and autonomous remediation audit logs to PostgreSQL."""

    def __init__(self) -> None:
        self._pool: Optional[asyncpg.Pool] = None

    async def connect(self) -> None:
        try:
            self._pool = await asyncpg.create_pool(dsn=_pg_dsn(), min_size=1, max_size=5)
            logger.info("AI Engine connected to PostgreSQL telemetry store")
        except Exception as exc:
            logger.warning("AI Engine PostgreSQL pool init failed", extra={"error": str(exc)})

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()

    async def record_cycle(
        self,
        *,
        anomaly_score: float,
        predicted_rps: float,
        current_rps: float,
        avg_cpu: float,
        avg_mem: float,
        p95_latency_ms: float,
        error_rate_5xx: float,
        active_nodes: int,
        recommended_action: str,
        executed_action: str,
        root_cause_analysis: str,
        llm_provider: str,
        severity: str,
        action_detail: str,
    ) -> None:
        if self._pool is None:
            await self.connect()
        if self._pool is None:
            return

        event_id = f"ai-{uuid.uuid4().hex[:12]}"
        try:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO ai_telemetry_events (
                        event_id, anomaly_score, predicted_rps, current_rps,
                        avg_cpu_utilization, avg_mem_utilization, p95_latency_ms,
                        error_rate_5xx, active_nodes, recommended_action,
                        executed_action, root_cause_analysis, llm_provider
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                    """,
                    event_id,
                    anomaly_score,
                    predicted_rps,
                    current_rps,
                    avg_cpu,
                    avg_mem,
                    p95_latency_ms,
                    error_rate_5xx,
                    active_nodes,
                    recommended_action,
                    executed_action,
                    root_cause_analysis,
                    llm_provider,
                )

                if executed_action not in ("NOOP", "COOLDOWN_SKIPPED"):
                    await conn.execute(
                        """
                        INSERT INTO audit_logs (
                            event_id, source, severity, action, target_node, summary, details
                        ) VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb)
                        """,
                        f"aud-{uuid.uuid4().hex[:12]}",
                        "ai-engine",
                        severity,
                        executed_action,
                        "cluster-pool",
                        f"{action_detail} | RCA: {root_cause_analysis}",
                        json.dumps(
                            {
                                "anomaly_score": anomaly_score,
                                "predicted_rps": predicted_rps,
                                "llm_provider": llm_provider,
                                "active_nodes": active_nodes,
                            }
                        ),
                    )
        except Exception as exc:
            logger.warning("Failed to write AI telemetry to PostgreSQL", extra={"error": str(exc)})
