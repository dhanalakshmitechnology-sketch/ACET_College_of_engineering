import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest

from app.anomaly_detector import TimeSeriesAnomalyDetector
from app.config import settings
from app.db_writer import TelemetryDatabaseWriter
from app.llm_agent import ReasoningAgent
from app.logging_config import logger
from app.orchestrator import AutonomousOrchestrator
from app.prometheus_scraper import PrometheusScraper

# ------------------------------------------------------------------------------
# AI Engine Prometheus Metrics
# ------------------------------------------------------------------------------
AI_ANOMALY_SCORE = Gauge("acet_ai_anomaly_score", "Latest computed cluster anomaly score (0-1)")
AI_PREDICTED_RPS = Gauge("acet_ai_predicted_rps", "Predicted cluster RPS 60s ahead")
AI_ACTIVE_REPLICAS = Gauge("acet_ai_active_backend_replicas", "Active backend replica count observed by AI engine")
AI_ACTIONS_TOTAL = Counter(
    "acet_ai_remediation_actions_total",
    "Total autonomous scaling/healing actions executed",
    ["action"],
)

scraper = PrometheusScraper()
detector = TimeSeriesAnomalyDetector(window_size=30)
agent = ReasoningAgent()
orchestrator = AutonomousOrchestrator()
db_writer = TelemetryDatabaseWriter()

latest_state: Dict[str, Any] = {
    "status": "initializing",
    "llm_enabled": bool(settings.gemini_api_key.strip()),
    "llm_model": settings.gemini_model,
    "orchestration_mode": settings.orchestration_mode,
    "last_cycle_at": None,
    "anomaly_score": 0.0,
    "predicted_rps": 0.0,
    "current_rps": 0.0,
    "active_nodes": 3,
    "last_action": "NOOP",
    "last_rca": "Awaiting first telemetry cycle.",
}


async def control_loop() -> None:
    await asyncio.sleep(5.0)
    cycle = 0
    while True:
        cycle += 1
        try:
            snap = await scraper.scrape()
            active_nodes = await orchestrator.get_active_node_count()
            report = detector.evaluate(snap)
            decision = await agent.diagnose_and_decide(snap, report, active_nodes)
            executed_action, detail = await orchestrator.execute_action(
                decision.recommended_action, snap
            )

            AI_ANOMALY_SCORE.set(report.anomaly_score)
            AI_PREDICTED_RPS.set(report.predicted_rps)
            AI_ACTIVE_REPLICAS.set(active_nodes)
            if executed_action not in ("NOOP", "COOLDOWN_SKIPPED"):
                AI_ACTIONS_TOTAL.labels(action=executed_action).inc()

            latest_state.update(
                {
                    "status": "active",
                    "last_cycle_at": datetime.now(timezone.utc).isoformat(),
                    "anomaly_score": report.anomaly_score,
                    "predicted_rps": report.predicted_rps,
                    "current_rps": snap.rps,
                    "avg_cpu_utilization": snap.avg_cpu_utilization,
                    "avg_mem_utilization": snap.avg_mem_utilization,
                    "p95_latency_ms": snap.p95_latency_ms,
                    "error_rate_5xx": snap.error_rate_5xx,
                    "active_nodes": active_nodes,
                    "down_nodes": snap.down_nodes,
                    "recommended_action": decision.recommended_action,
                    "last_action": executed_action,
                    "last_rca": decision.root_cause_analysis,
                    "llm_provider": decision.llm_provider,
                }
            )

            # Persist every anomaly/action cycle and periodic heartbeat every 3rd cycle (~30s)
            if executed_action not in ("NOOP", "COOLDOWN_SKIPPED") or report.anomaly_score >= 0.3 or cycle % 3 == 0:
                await db_writer.record_cycle(
                    anomaly_score=report.anomaly_score,
                    predicted_rps=report.predicted_rps,
                    current_rps=snap.rps,
                    avg_cpu=snap.avg_cpu_utilization,
                    avg_mem=snap.avg_mem_utilization,
                    p95_latency_ms=snap.p95_latency_ms,
                    error_rate_5xx=snap.error_rate_5xx,
                    active_nodes=active_nodes,
                    recommended_action=decision.recommended_action,
                    executed_action=executed_action,
                    root_cause_analysis=decision.root_cause_analysis,
                    llm_provider=decision.llm_provider,
                    severity=report.severity,
                    action_detail=detail,
                )

            if executed_action not in ("NOOP", "COOLDOWN_SKIPPED"):
                logger.warning(
                    "Autonomous remediation executed",
                    extra={
                        "action": executed_action,
                        "detail": detail,
                        "anomaly_score": report.anomaly_score,
                        "provider": decision.llm_provider,
                    },
                )
        except Exception as exc:
            logger.error("Control loop iteration error", extra={"error": str(exc)})

        await asyncio.sleep(settings.scrape_interval_seconds)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db_writer.connect()
    task = asyncio.create_task(control_loop())
    logger.info("ACET-CloudScale AI Predictive Controller started")
    yield
    task.cancel()
    await db_writer.close()


app = FastAPI(
    title="ACET-CloudScale | AI Predictive & Self-Healing Controller",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"status": "healthy", "service": "acet-ai-engine"}


@app.get("/status")
async def status() -> Dict[str, Any]:
    return latest_state


@app.get("/metrics")
async def metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
