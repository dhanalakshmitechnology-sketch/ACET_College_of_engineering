import json
from typing import Any, Dict, Optional

import redis.asyncio as aioredis

from app.config import settings
from app.logging_config import logger


class RedisSessionStore:
    """Distributed Redis session cache shared across all load-balanced backend replicas."""

    def __init__(self) -> None:
        self._client: Optional[aioredis.Redis] = None

    async def connect(self) -> None:
        self._client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
            retry_on_timeout=True,
        )
        try:
            await self._client.ping()
            logger.info("Connected to Redis distributed session store")
        except Exception as exc:
            logger.warning("Redis ping failed on startup", extra={"error": str(exc)})

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def health(self) -> bool:
        if self._client is None:
            return False
        try:
            return bool(await self._client.ping())
        except Exception:
            return False

    async def set_lab_session(self, session_id: str, payload: Dict[str, Any], ttl_seconds: int = 7200) -> None:
        if self._client is None:
            return
        try:
            await self._client.setex(f"lab_session:{session_id}", ttl_seconds, json.dumps(payload))
            await self._client.sadd("active_lab_sessions", session_id)
        except Exception as exc:
            logger.warning("Redis set_lab_session error", extra={"error": str(exc)})

    async def get_lab_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        if self._client is None:
            return None
        try:
            raw = await self._client.get(f"lab_session:{session_id}")
            return json.loads(raw) if raw else None
        except Exception:
            return None

    async def remove_lab_session(self, session_id: str) -> None:
        if self._client is None:
            return
        try:
            await self._client.delete(f"lab_session:{session_id}")
            await self._client.srem("active_lab_sessions", session_id)
        except Exception as exc:
            logger.warning("Redis remove_lab_session error", extra={"error": str(exc)})

    async def record_exam_heartbeat(self, student_id: str, exam_code: str, node_id: str) -> None:
        if self._client is None:
            return
        try:
            key = f"exam_state:{exam_code}:{student_id}"
            await self._client.setex(
                key,
                3600,
                json.dumps({"student_id": student_id, "exam_code": exam_code, "last_node": node_id}),
            )
            await self._client.incr("metrics:total_exam_submissions")
        except Exception as exc:
            logger.warning("Redis exam heartbeat error", extra={"error": str(exc)})

    async def get_cluster_cache_stats(self) -> Dict[str, Any]:
        if self._client is None:
            return {"connected": False, "active_cached_labs": 0, "total_keys": 0}
        try:
            active_count = await self._client.scard("active_lab_sessions")
            db_size = await self._client.dbsize()
            submissions_count = await self._client.get("metrics:total_exam_submissions")
            return {
                "connected": True,
                "active_cached_labs": int(active_count or 0),
                "total_keys": int(db_size or 0),
                "total_exam_submissions_cached": int(submissions_count or 0),
            }
        except Exception:
            return {"connected": False, "active_cached_labs": 0, "total_keys": 0}


redis_store = RedisSessionStore()
