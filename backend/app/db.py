import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional
import uuid

from sqlalchemy import DateTime, Float, Integer, String, Text, func, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import JSON

from app.config import settings
from app.logging_config import logger


class Base(DeclarativeBase):
    pass


class LabSession(Base):
    __tablename__ = "lab_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    student_name: Mapped[str] = mapped_column(String(128), nullable=False)
    department: Mapped[str] = mapped_column(String(64), nullable=False, default="CSE")
    lab_type: Mapped[str] = mapped_column(String(64), nullable=False)
    container_image: Mapped[str] = mapped_column(String(128), nullable=False)
    cpu_cores: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    memory_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=2048)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="RUNNING", index=True)
    served_by_node: Mapped[str] = mapped_column(String(64), nullable=False)
    access_url: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class ExamSubmission(Base):
    __tablename__ = "exam_submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    submission_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    exam_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    student_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    question_id: Mapped[str] = mapped_column(String(64), nullable=False)
    code_payload: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="python")
    execution_time_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="GRADED")
    served_by_node: Mapped[str] = mapped_column(String(64), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="INFO")
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_node: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[Dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"), nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class AITelemetryEvent(Base):
    __tablename__ = "ai_telemetry_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    predicted_rps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    current_rps: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_cpu_utilization: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    avg_mem_utilization: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    p95_latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_rate_5xx: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    active_nodes: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    recommended_action: Mapped[str] = mapped_column(String(64), nullable=False)
    executed_action: Mapped[str] = mapped_column(String(64), nullable=False)
    root_cause_analysis: Mapped[str] = mapped_column(Text, nullable=False)
    llm_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="heuristic")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


_engine_kwargs: Dict[str, Any] = {"pool_pre_ping": True, "echo": False}
if not settings.database_url.startswith("sqlite"):
    _engine_kwargs.update({"pool_size": 10, "max_overflow": 20})

engine = create_async_engine(settings.database_url, **_engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


_schema_initialized = False
_schema_lock = asyncio.Lock()


async def init_db() -> None:
    """Create tables idempotently if they do not exist."""
    global _schema_initialized
    async with _schema_lock:
        if _schema_initialized:
            return
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            _schema_initialized = True
            logger.info("PostgreSQL database schema verified")
        except Exception as exc:
            logger.error("Failed to initialize PostgreSQL schema", extra={"error": str(exc)})
            raise


async def ensure_db_initialized() -> None:
    """Lazily initialize schema if DB was unavailable during container startup."""
    if not _schema_initialized:
        await init_db()


async def check_db_health() -> bool:
    """Verify live database connectivity."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:
        logger.warning("Database health check failed", extra={"error": str(exc)})
        return False


async def record_audit_log(
    session: AsyncSession,
    *,
    source: str,
    action: str,
    summary: str,
    severity: str = "INFO",
    target_node: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    """Insert an audit log record."""
    entry = AuditLog(
        event_id=f"evt-{uuid.uuid4().hex[:12]}",
        source=source,
        severity=severity,
        action=action,
        target_node=target_node,
        summary=summary,
        details=details or {},
        created_at=datetime.now(timezone.utc),
    )
    session.add(entry)
    await session.commit()


async def get_db_session():
    """FastAPI dependency yielding an AsyncSession."""
    await ensure_db_initialized()
    async with AsyncSessionLocal() as session:
        yield session
