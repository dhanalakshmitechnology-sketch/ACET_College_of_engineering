"""Integration tests for the FastAPI Campus Lab & Exam Portal using in-memory SQLite."""

import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Configure in-memory SQLite before importing backend modules
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["NODE_ID"] = "backend-test-1"

BACKEND_ROOT = str(Path(__file__).resolve().parent.parent / "backend")
AI_ROOT = str(Path(__file__).resolve().parent.parent / "ai-engine")
for mod_name in [k for k in list(sys.modules) if k == "app" or k.startswith("app.")]:
    sys.modules.pop(mod_name, None)
if AI_ROOT in sys.path:
    sys.path.remove(AI_ROOT)
if BACKEND_ROOT in sys.path:
    sys.path.remove(BACKEND_ROOT)
sys.path.insert(0, BACKEND_ROOT)

from app import db as backend_db  # noqa: E402
from app import main as backend_main  # noqa: E402


@pytest.fixture
def test_client(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    session_maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    monkeypatch.setattr(backend_db, "engine", engine)
    monkeypatch.setattr(backend_db, "AsyncSessionLocal", session_maker)

    async def override_get_db():
        async with session_maker() as session:
            yield session

    backend_main.app.dependency_overrides[backend_db.get_db_session] = override_get_db

    # Mock Redis store so tests run without an external Redis daemon
    monkeypatch.setattr(backend_main.redis_store, "connect", AsyncMock())
    monkeypatch.setattr(backend_main.redis_store, "close", AsyncMock())
    monkeypatch.setattr(backend_main.redis_store, "health", AsyncMock(return_value=True))
    monkeypatch.setattr(backend_main.redis_store, "set_lab_session", AsyncMock())
    monkeypatch.setattr(backend_main.redis_store, "remove_lab_session", AsyncMock())
    monkeypatch.setattr(backend_main.redis_store, "record_exam_heartbeat", AsyncMock())
    monkeypatch.setattr(
        backend_main.redis_store,
        "get_cluster_cache_stats",
        AsyncMock(return_value={"connected": True, "active_cached_labs": 1, "total_keys": 2}),
    )

    with TestClient(backend_main.app) as client:
        yield client

    backend_main.app.dependency_overrides.clear()


def test_health_and_backend_node_header(test_client: TestClient):
    resp = test_client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["node_id"] == "backend-test-1"
    assert resp.headers.get("X-Backend-Node") == "backend-test-1"


def test_lab_launch_list_and_terminate_flow(test_client: TestClient):
    launch_resp = test_client.post(
        "/api/labs/launch",
        json={
            "student_id": "ACET26CS001",
            "student_name": "Karthik Raja",
            "department": "CSE",
            "lab_type": "python-ds",
            "workload_intensity": 1,
        },
    )
    assert launch_resp.status_code == 200
    lab = launch_resp.json()
    assert lab["status"] == "RUNNING"
    assert lab["served_by_node"] == "backend-test-1"
    session_id = lab["session_id"]

    list_resp = test_client.get("/api/labs")
    assert list_resp.status_code == 200
    assert any(item["session_id"] == session_id for item in list_resp.json()["sessions"])

    term_resp = test_client.post(f"/api/labs/{session_id}/terminate")
    assert term_resp.status_code == 200
    assert term_resp.json()["status"] == "TERMINATED"


def test_exam_submission_and_metrics(test_client: TestClient):
    submit_resp = test_client.post(
        "/api/exam/submit",
        json={
            "exam_code": "CS3401-TEST",
            "student_id": "ACET26CS001",
            "question_id": "Q1",
            "language": "python",
            "code_payload": "def add(a, b):\n    return a + b\n",
            "simulate_heavy_compile": False,
        },
    )
    assert submit_resp.status_code == 200
    sub = submit_resp.json()
    assert sub["status"] == "GRADED"
    assert sub["served_by_node"] == "backend-test-1"

    metrics_resp = test_client.get("/api/metrics")
    assert metrics_resp.status_code == 200
    metrics = metrics_resp.json()
    assert metrics["node_id"] == "backend-test-1"
    assert "cpu_utilization" in metrics["node_metrics"]
    assert metrics["redis_cache"]["connected"] is True

    prom_resp = test_client.get("/metrics")
    assert prom_resp.status_code == 200
    assert "acet_http_requests_total" in prom_resp.text
