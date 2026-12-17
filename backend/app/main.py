import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
import uuid

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
import httpx
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import (
    AITelemetryEvent,
    AuditLog,
    ExamSubmission,
    LabSession,
    check_db_health,
    get_db_session,
    init_db,
    record_audit_log,
)
from app.logging_config import logger
from app.metrics import (
    HTTP_5XX_ERRORS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    telemetry_tracker,
)
from app.redis_client import redis_store
from app.workload import workload_sim

# ------------------------------------------------------------------------------
# Lab Catalog Definition
# ------------------------------------------------------------------------------
LAB_CATALOG: Dict[str, Dict[str, Any]] = {
    "python-ds": {
        "name": "Python & Data Science Sandbox",
        "image": "acet-registry/python-jupyter-lab:3.12",
        "cpu_cores": 2,
        "memory_mb": 2048,
        "compute_iterations": 25_000,
    },
    "cuda-ml": {
        "name": "Deep Learning & PyTorch Lab",
        "image": "acet-registry/pytorch-cuda-lab:2.5",
        "cpu_cores": 4,
        "memory_mb": 4096,
        "compute_iterations": 45_000,
    },
    "cyber-range": {
        "name": "Network Security & Cyber Range",
        "image": "acet-registry/kali-cyber-range:2026.1",
        "cpu_cores": 2,
        "memory_mb": 2048,
        "compute_iterations": 30_000,
    },
    "cloud-devops": {
        "name": "Kubernetes & Docker DevOps Lab",
        "image": "acet-registry/k8s-kind-sandbox:1.31",
        "cpu_cores": 4,
        "memory_mb": 4096,
        "compute_iterations": 40_000,
    },
    "vlsi-verilog": {
        "name": "VLSI & Embedded Systems Lab",
        "image": "acet-registry/iverilog-gtkwave:12.0",
        "cpu_cores": 2,
        "memory_mb": 1536,
        "compute_iterations": 28_000,
    },
}


# ------------------------------------------------------------------------------
# Request / Response Schemas
# ------------------------------------------------------------------------------
class LabLaunchRequest(BaseModel):
    student_id: str = Field(..., min_length=3, max_length=64, examples=["ACET26CS104"])
    student_name: str = Field(..., min_length=2, max_length=128, examples=["Priya Dharshini"])
    department: str = Field(default="CSE", max_length=64)
    lab_type: str = Field(default="python-ds", max_length=64)
    workload_intensity: int = Field(default=1, ge=1, le=5)


class ExamSubmitRequest(BaseModel):
    exam_code: str = Field(..., min_length=3, max_length=64, examples=["CS3401-MIDSEM"])
    student_id: str = Field(..., min_length=3, max_length=64, examples=["ACET26CS104"])
    question_id: str = Field(..., min_length=1, max_length=64, examples=["Q1-DIJKSTRA"])
    language: str = Field(default="python", max_length=32)
    code_payload: str = Field(..., min_length=5, max_length=25_000)
    simulate_heavy_compile: bool = Field(default=False)


class WorkloadSpikeRequest(BaseModel):
    duration_seconds: int = Field(default=30, ge=5, le=120)
    cpu_target: float = Field(default=0.86, ge=0.2, le=0.98)
    memory_mb: int = Field(default=48, ge=4, le=128)


# ------------------------------------------------------------------------------
# Application Lifespan
# ------------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting ACET-CloudScale Backend Node", extra={"node_id": settings.node_id})
    for attempt in range(1, 6):
        try:
            await init_db()
            break
        except Exception as exc:
            if attempt == 5:
                logger.error("Database initialization exhausted retries", extra={"error": str(exc)})
            else:
                await asyncio.sleep(2)
    await redis_store.connect()
    telemetry_tracker.refresh_gauges()
    yield
    await redis_store.close()
    logger.info("Shutting down ACET-CloudScale Backend Node", extra={"node_id": settings.node_id})


app = FastAPI(
    title="ACET-CloudScale | Campus Lab & Exam Portal API",
    description="High-availability autonomous campus compute & exam orchestrator for Akshaya College of Engineering and Technology.",
    version="1.0.0",
    lifespan=lifespan,
)

cors_list = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_list or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------------------
# Observability Middleware
# ------------------------------------------------------------------------------
@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    import time

    start = time.perf_counter()
    endpoint = request.url.path
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Backend-Node"] = settings.node_id
        response.headers["X-College-Cluster"] = "ACET-CloudScale"
        return response
    except Exception:
        HTTP_5XX_ERRORS_TOTAL.labels(node_id=settings.node_id, endpoint=endpoint).inc()
        raise
    finally:
        duration = time.perf_counter() - start
        if endpoint not in ("/metrics", "/health", "/ready"):
            telemetry_tracker.record_request(duration, status_code)
        HTTP_REQUESTS_TOTAL.labels(
            node_id=settings.node_id,
            method=request.method,
            endpoint=endpoint,
            status_code=str(status_code),
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            node_id=settings.node_id,
            endpoint=endpoint,
        ).observe(duration)
        if status_code >= 500:
            HTTP_5XX_ERRORS_TOTAL.labels(node_id=settings.node_id, endpoint=endpoint).inc()


# ------------------------------------------------------------------------------
# Health & Metrics Endpoints
# ------------------------------------------------------------------------------
@app.get("/health", tags=["Health"])
async def health_check() -> Dict[str, Any]:
    """Liveness probe endpoint used by Nginx, Docker, and Kubernetes."""
    return {
        "status": "healthy",
        "service": "acet-backend",
        "node_id": settings.node_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/ready", tags=["Health"])
async def readiness_check() -> Dict[str, Any]:
    """Readiness probe verifying PostgreSQL and Redis dependencies."""
    db_ok = await check_db_health()
    redis_ok = await redis_store.health()
    if not db_ok:
        raise HTTPException(status_code=503, detail="Database unavailable")
    return {
        "status": "ready",
        "node_id": settings.node_id,
        "dependencies": {
            "postgres": "up" if db_ok else "down",
            "redis": "up" if redis_ok else "degraded",
        },
    }


@app.get("/metrics", tags=["Observability"])
async def prometheus_metrics() -> Response:
    """Prometheus text exposition endpoint."""
    telemetry_tracker.refresh_gauges()
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/metrics", tags=["Observability"])
async def api_metrics(db: AsyncSession = Depends(get_db_session)) -> Dict[str, Any]:
    """Structured JSON metrics for this backend node and cluster cache."""
    active_labs_count = (
        await db.execute(select(func.count(LabSession.id)).where(LabSession.status == "RUNNING"))
    ).scalar() or 0
    telemetry_tracker.set_active_labs(int(active_labs_count))
    local_snapshot = telemetry_tracker.snapshot()
    cache_stats = await redis_store.get_cluster_cache_stats()

    return {
        "node_id": settings.node_id,
        "college": settings.college_name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "node_metrics": local_snapshot,
        "redis_cache": cache_stats,
    }


# ------------------------------------------------------------------------------
# Campus Lab Portal Endpoints
# ------------------------------------------------------------------------------
@app.get("/api/labs/catalog", tags=["Labs"])
async def get_lab_catalog() -> Dict[str, Any]:
    """Return supported isolated lab container templates."""
    return {"catalog": LAB_CATALOG, "served_by_node": settings.node_id}


@app.post("/api/labs/launch", tags=["Labs"])
async def launch_lab_container(
    payload: LabLaunchRequest,
    db: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    """Provision an isolated student lab container session with Redis caching."""
    template = LAB_CATALOG.get(payload.lab_type)
    if not template:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported lab_type '{payload.lab_type}'. Valid types: {list(LAB_CATALOG.keys())}",
        )

    # Simulate container provisioning & runtime setup workload
    iterations = template["compute_iterations"] * payload.workload_intensity
    provision_ms = await asyncio.to_thread(workload_sim.run_cpu_compute_unit, iterations)

    session_id = f"lab-{uuid.uuid4().hex[:10]}"
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=2)
    access_url = f"https://labs.acet.edu.in/workspace/{session_id}"

    lab = LabSession(
        session_id=session_id,
        student_id=payload.student_id,
        student_name=payload.student_name,
        department=payload.department,
        lab_type=payload.lab_type,
        container_image=template["image"],
        cpu_cores=template["cpu_cores"],
        memory_mb=template["memory_mb"],
        status="RUNNING",
        served_by_node=settings.node_id,
        access_url=access_url,
        created_at=now,
        expires_at=expires_at,
    )
    db.add(lab)
    await db.commit()

    session_doc = {
        "session_id": session_id,
        "student_id": payload.student_id,
        "student_name": payload.student_name,
        "department": payload.department,
        "lab_type": payload.lab_type,
        "lab_name": template["name"],
        "container_image": template["image"],
        "cpu_cores": template["cpu_cores"],
        "memory_mb": template["memory_mb"],
        "status": "RUNNING",
        "served_by_node": settings.node_id,
        "access_url": access_url,
        "provision_time_ms": provision_ms,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
    }
    await redis_store.set_lab_session(session_id, session_doc)

    active_count = (
        await db.execute(select(func.count(LabSession.id)).where(LabSession.status == "RUNNING"))
    ).scalar() or 0
    telemetry_tracker.set_active_labs(int(active_count))

    await record_audit_log(
        db,
        source="campus-portal",
        action="LAB_LAUNCHED",
        target_node=settings.node_id,
        summary=f"Launched {payload.lab_type} lab ({session_id}) for {payload.student_id}",
        details={"session_id": session_id, "provision_time_ms": provision_ms},
    )

    logger.info(
        "Lab container provisioned",
        extra={"session_id": session_id, "student_id": payload.student_id, "lab_type": payload.lab_type},
    )
    return session_doc


@app.get("/api/labs", tags=["Labs"])
async def list_labs(
    limit: int = 25,
    db: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    """List recent lab sessions across the campus cluster."""
    rows = (
        await db.execute(
            select(LabSession).order_by(desc(LabSession.created_at)).limit(min(limit, 100))
        )
    ).scalars().all()

    return {
        "served_by_node": settings.node_id,
        "sessions": [
            {
                "session_id": row.session_id,
                "student_id": row.student_id,
                "student_name": row.student_name,
                "department": row.department,
                "lab_type": row.lab_type,
                "container_image": row.container_image,
                "cpu_cores": row.cpu_cores,
                "memory_mb": row.memory_mb,
                "status": row.status,
                "served_by_node": row.served_by_node,
                "access_url": row.access_url,
                "created_at": row.created_at.isoformat(),
                "expires_at": row.expires_at.isoformat(),
            }
            for row in rows
        ],
    }


@app.post("/api/labs/{session_id}/terminate", tags=["Labs"])
async def terminate_lab(
    session_id: str,
    db: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    """Terminate an active lab container session."""
    lab = (
        await db.execute(select(LabSession).where(LabSession.session_id == session_id))
    ).scalar_one_or_none()
    if not lab:
        raise HTTPException(status_code=404, detail=f"Lab session '{session_id}' not found")

    lab.status = "TERMINATED"
    await db.commit()
    await redis_store.remove_lab_session(session_id)

    active_count = (
        await db.execute(select(func.count(LabSession.id)).where(LabSession.status == "RUNNING"))
    ).scalar() or 0
    telemetry_tracker.set_active_labs(int(active_count))

    await record_audit_log(
        db,
        source="campus-portal",
        action="LAB_TERMINATED",
        target_node=settings.node_id,
        summary=f"Terminated lab session {session_id} for {lab.student_id}",
        details={"session_id": session_id},
    )
    return {"session_id": session_id, "status": "TERMINATED", "served_by_node": settings.node_id}


# ------------------------------------------------------------------------------
# Exam Portal Endpoints
# ------------------------------------------------------------------------------
@app.post("/api/exam/submit", tags=["Exams"])
async def submit_exam(
    payload: ExamSubmitRequest,
    db: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    """Evaluate and persist a student exam code submission under simulated CPU load."""
    iterations = 55_000 if payload.simulate_heavy_compile else 18_000
    exec_ms = await asyncio.to_thread(workload_sim.run_cpu_compute_unit, iterations)

    submission_id = f"sub-{uuid.uuid4().hex[:10]}"
    # Deterministic syntax/quality score calculation for demo realism
    code_lines = [line for line in payload.code_payload.splitlines() if line.strip()]
    score = round(min(100.0, 75.0 + min(25.0, len(code_lines) * 2.5)), 1)

    record = ExamSubmission(
        submission_id=submission_id,
        exam_code=payload.exam_code,
        student_id=payload.student_id,
        question_id=payload.question_id,
        code_payload=payload.code_payload,
        language=payload.language,
        execution_time_ms=exec_ms,
        score=score,
        status="GRADED",
        served_by_node=settings.node_id,
    )
    db.add(record)
    await db.commit()

    await redis_store.record_exam_heartbeat(payload.student_id, payload.exam_code, settings.node_id)

    logger.info(
        "Exam submission graded",
        extra={
            "submission_id": submission_id,
            "exam_code": payload.exam_code,
            "student_id": payload.student_id,
            "execution_time_ms": exec_ms,
        },
    )

    return {
        "submission_id": submission_id,
        "exam_code": payload.exam_code,
        "student_id": payload.student_id,
        "question_id": payload.question_id,
        "language": payload.language,
        "execution_time_ms": exec_ms,
        "score": score,
        "status": "GRADED",
        "served_by_node": settings.node_id,
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/exam/submissions", tags=["Exams"])
async def list_exam_submissions(
    limit: int = 20,
    db: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    """Return recent graded exam submissions."""
    rows = (
        await db.execute(
            select(ExamSubmission).order_by(desc(ExamSubmission.submitted_at)).limit(min(limit, 100))
        )
    ).scalars().all()
    return {
        "served_by_node": settings.node_id,
        "submissions": [
            {
                "submission_id": r.submission_id,
                "exam_code": r.exam_code,
                "student_id": r.student_id,
                "question_id": r.question_id,
                "language": r.language,
                "execution_time_ms": r.execution_time_ms,
                "score": r.score,
                "status": r.status,
                "served_by_node": r.served_by_node,
                "submitted_at": r.submitted_at.isoformat(),
            }
            for r in rows
        ],
    }


# ------------------------------------------------------------------------------
# Chaos / Stress Simulation Endpoint
# ------------------------------------------------------------------------------
@app.post("/api/workload/spike", tags=["Chaos & Testing"])
async def trigger_workload_spike(
    payload: WorkloadSpikeRequest,
    db: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    """Trigger synthetic CPU & memory pressure on the receiving node for scaling tests."""
    await workload_sim.trigger_stress_spike(
        duration_seconds=payload.duration_seconds,
        cpu_target=payload.cpu_target,
        memory_mb=payload.memory_mb,
    )
    await record_audit_log(
        db,
        source="chaos-simulator",
        severity="WARNING",
        action="WORKLOAD_SPIKE_TRIGGERED",
        target_node=settings.node_id,
        summary=f"Synthetic exam-day load spike ({int(payload.cpu_target * 100)}% CPU, {payload.duration_seconds}s) injected on {settings.node_id}",
        details=payload.model_dump(),
    )
    return {
        "status": "spike_active",
        "target_node": settings.node_id,
        "duration_seconds": payload.duration_seconds,
        "cpu_target": payload.cpu_target,
    }


# ------------------------------------------------------------------------------
# Live Ops Command Center Aggregated Telemetry
# ------------------------------------------------------------------------------
async def _query_prometheus_scalar(client: httpx.AsyncClient, promql: str) -> Optional[float]:
    try:
        resp = await client.get(
            f"{settings.prometheus_url}/api/v1/query",
            params={"query": promql},
            timeout=2.0,
        )
        if resp.status_code != 200:
            return None
        data = resp.json().get("data", {}).get("result", [])
        if not data:
            return None
        val = float(data[0]["value"][1])
        if val != val:  # NaN guard
            return None
        return round(val, 4)
    except Exception:
        return None


async def _query_prometheus_by_node(client: httpx.AsyncClient, promql: str) -> Dict[str, float]:
    out: Dict[str, float] = {}
    try:
        resp = await client.get(
            f"{settings.prometheus_url}/api/v1/query",
            params={"query": promql},
            timeout=2.0,
        )
        if resp.status_code != 200:
            return out
        for item in resp.json().get("data", {}).get("result", []):
            node = item.get("metric", {}).get("node_id") or item.get("metric", {}).get("instance")
            if node:
                val = float(item["value"][1])
                if val == val:
                    out[node] = round(val, 4)
    except Exception:
        pass
    return out


@app.get("/api/dashboard/telemetry", tags=["Live Ops"])
async def get_dashboard_telemetry(
    db: AsyncSession = Depends(get_db_session),
) -> Dict[str, Any]:
    """Aggregated telemetry endpoint powering the Admin DevOps & AI Command Center."""
    async with httpx.AsyncClient() as client:
        # 1. Load balancer upstream routing state
        lb_status: Dict[str, Any] = {"upstreams": [], "algorithm": "least_conn", "healthy_count": 0}
        try:
            lb_resp = await client.get(f"{settings.lb_control_url}/status", timeout=2.0)
            if lb_resp.status_code == 200:
                lb_status = lb_resp.json()
        except Exception:
            pass

        # 2. AI Engine live state
        ai_state: Dict[str, Any] = {}
        try:
            ai_resp = await client.get(f"{settings.ai_engine_url}/status", timeout=2.0)
            if ai_resp.status_code == 200:
                ai_state = ai_resp.json()
        except Exception:
            pass

        # 3. Cluster-wide Prometheus queries
        cluster_rps, p95_sec, avg_cpu, avg_mem, err_rate, node_cpu, node_mem, node_rps = (
            await asyncio.gather(
                _query_prometheus_scalar(
                    client,
                    'sum(rate(acet_http_requests_total{endpoint!~"/metrics|/health|/ready"}[1m]))',
                ),
                _query_prometheus_scalar(
                    client,
                    "histogram_quantile(0.95, sum(rate(acet_http_request_duration_seconds_bucket[1m])) by (le))",
                ),
                _query_prometheus_scalar(client, "avg(acet_cpu_utilization_ratio)"),
                _query_prometheus_scalar(client, "avg(acet_memory_utilization_ratio)"),
                _query_prometheus_scalar(
                    client,
                    'sum(rate(acet_http_5xx_errors_total[1m])) / clamp_min(sum(rate(acet_http_requests_total{endpoint!~"/metrics|/health|/ready"}[1m])), 1)',
                ),
                _query_prometheus_by_node(client, "acet_cpu_utilization_ratio"),
                _query_prometheus_by_node(client, "acet_memory_utilization_ratio"),
                _query_prometheus_by_node(
                    client,
                    'sum by (node_id) (rate(acet_http_requests_total{endpoint!~"/metrics|/health|/ready"}[1m]))',
                ),
            )
        )

    local_snap = telemetry_tracker.snapshot()

    # Merge per-node metrics into LB upstream records (or Prometheus pods in Kubernetes)
    nodes: List[Dict[str, Any]] = []
    for upstream in lb_status.get("upstreams", []):
        addr = upstream.get("address", "")
        node_name = addr.split(":")[0]
        nodes.append(
            {
                "node_id": node_name,
                "address": addr,
                "healthy": upstream.get("healthy", True),
                "weight": upstream.get("weight", 1),
                "active_conns": upstream.get("active_conns", 0),
                "cpu_utilization": node_cpu.get(node_name, local_snap["cpu_utilization"] if node_name == settings.node_id else 0.12),
                "memory_utilization": node_mem.get(node_name, local_snap["memory_utilization"] if node_name == settings.node_id else 0.24),
                "rps": round(node_rps.get(node_name, 0.0), 2),
                "last_checked": upstream.get("last_checked"),
            }
        )
    if not nodes:
        discovered_nodes = sorted(set(node_cpu.keys()) | set(node_mem.keys()) | {settings.node_id})
        for node_name in discovered_nodes:
            nodes.append(
                {
                    "node_id": node_name,
                    "address": f"{node_name}:8000",
                    "healthy": True,
                    "weight": 1,
                    "active_conns": 0,
                    "cpu_utilization": node_cpu.get(node_name, local_snap["cpu_utilization"] if node_name == settings.node_id else 0.10),
                    "memory_utilization": node_mem.get(node_name, local_snap["memory_utilization"] if node_name == settings.node_id else 0.22),
                    "rps": round(node_rps.get(node_name, 0.0), 2),
                    "last_checked": datetime.now(timezone.utc).isoformat(),
                }
            )

    # 4. PostgreSQL recent AI telemetry, audit logs, lab count, submission count
    ai_events = (
        await db.execute(select(AITelemetryEvent).order_by(desc(AITelemetryEvent.created_at)).limit(15))
    ).scalars().all()
    audit_rows = (
        await db.execute(select(AuditLog).order_by(desc(AuditLog.created_at)).limit(25))
    ).scalars().all()
    running_labs = (
        await db.execute(select(func.count(LabSession.id)).where(LabSession.status == "RUNNING"))
    ).scalar() or 0
    total_submissions = (await db.execute(select(func.count(ExamSubmission.id)))).scalar() or 0
    redis_stats = await redis_store.get_cluster_cache_stats()

    return {
        "cluster": {
            "name": "ACET-CloudScale",
            "college": settings.college_name,
            "served_by_node": settings.node_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "rps": round(cluster_rps if cluster_rps is not None else local_snap["rps"], 2),
            "p95_latency_ms": round((p95_sec * 1000.0) if p95_sec is not None else local_snap["p95_latency_ms"], 2),
            "avg_cpu_utilization": avg_cpu if avg_cpu is not None else local_snap["cpu_utilization"],
            "avg_mem_utilization": avg_mem if avg_mem is not None else local_snap["memory_utilization"],
            "error_rate_5xx": err_rate if err_rate is not None else local_snap["error_rate_5xx"],
            "active_labs": int(running_labs),
            "total_exam_submissions": int(total_submissions),
        },
        "load_balancer": {
            "algorithm": lb_status.get("algorithm", "least_conn"),
            "healthy_nodes": sum(1 for n in nodes if n["healthy"]),
            "total_nodes": len(nodes),
            "nodes": nodes,
        },
        "ai_engine": ai_state,
        "redis_cache": redis_stats,
        "ai_events": [
            {
                "event_id": e.event_id,
                "anomaly_score": e.anomaly_score,
                "predicted_rps": e.predicted_rps,
                "current_rps": e.current_rps,
                "avg_cpu_utilization": e.avg_cpu_utilization,
                "avg_mem_utilization": e.avg_mem_utilization,
                "p95_latency_ms": e.p95_latency_ms,
                "error_rate_5xx": e.error_rate_5xx,
                "active_nodes": e.active_nodes,
                "recommended_action": e.recommended_action,
                "executed_action": e.executed_action,
                "root_cause_analysis": e.root_cause_analysis,
                "llm_provider": e.llm_provider,
                "created_at": e.created_at.isoformat(),
            }
            for e in ai_events
        ],
        "audit_logs": [
            {
                "event_id": a.event_id,
                "source": a.source,
                "severity": a.severity,
                "action": a.action,
                "target_node": a.target_node,
                "summary": a.summary,
                "details": a.details,
                "created_at": a.created_at.isoformat(),
            }
            for a in audit_rows
        ],
    }
