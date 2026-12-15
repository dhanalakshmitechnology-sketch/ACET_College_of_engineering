import os
import socket
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    node_id: str = os.getenv("NODE_ID", socket.gethostname())
    environment: str = os.getenv("ENVIRONMENT", "production")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    college_name: str = os.getenv(
        "COLLEGE_NAME", "Akshaya College of Engineering and Technology"
    )

    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://acet_admin:change_me_strong_pg_password_2026@postgres:5432/acet_cloudscale",
    )
    redis_url: str = os.getenv(
        "REDIS_URL",
        "redis://:change_me_strong_redis_password_2026@redis:6379/0",
    )

    prometheus_url: str = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
    lb_control_url: str = os.getenv("LB_CONTROL_URL", "http://load-balancer:9091")
    ai_engine_url: str = os.getenv("AI_ENGINE_URL", "http://ai-engine:9100")

    jwt_secret_key: str = os.getenv("JWT_SECRET_KEY", "dev-secret-key")
    api_internal_token: str = os.getenv("API_INTERNAL_TOKEN", "dev-internal-token")
    cors_origins: str = os.getenv(
        "CORS_ORIGINS", "http://localhost,http://localhost:80,http://localhost:5173"
    )
    max_concurrent_labs_per_node: int = int(
        os.getenv("MAX_CONCURRENT_LABS_PER_NODE", "50")
    )

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
