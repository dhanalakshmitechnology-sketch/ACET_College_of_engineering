import logging
import os
import sys

from pydantic_settings import BaseSettings

try:
    from pythonjsonlogger.json import JsonFormatter
except ImportError:
    from pythonjsonlogger import jsonlogger

    JsonFormatter = jsonlogger.JsonFormatter


class Settings(BaseSettings):
    log_level: str = os.getenv("LOG_LEVEL", "INFO")
    orchestration_mode: str = os.getenv("AI_ORCHESTRATION_MODE", "docker")
    docker_network_name: str = os.getenv("DOCKER_NETWORK_NAME", "acet-cloudscale_acet-network")
    backend_template_container: str = os.getenv("BACKEND_TEMPLATE_CONTAINER", "acet-backend-1")

    k8s_namespace: str = os.getenv("K8S_NAMESPACE", "acet-cloudscale")
    k8s_deployment_name: str = os.getenv("K8S_BACKEND_DEPLOYMENT", "acet-backend")

    prometheus_url: str = os.getenv("PROMETHEUS_URL", "http://prometheus:9090")
    lb_control_url: str = os.getenv("LB_CONTROL_URL", "http://load-balancer:9091")
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+asyncpg://acet_admin:change_me_strong_pg_password_2026@postgres:5432/acet_cloudscale",
    )
    api_internal_token: str = os.getenv("API_INTERNAL_TOKEN", "change_me_internal_service_token_for_ai_lb_control")

    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    scrape_interval_seconds: int = int(os.getenv("AI_SCRAPE_INTERVAL_SECONDS", "10"))
    cpu_high_threshold: float = float(os.getenv("AI_CPU_HIGH_THRESHOLD", "0.72"))
    mem_high_threshold: float = float(os.getenv("AI_MEM_HIGH_THRESHOLD", "0.80"))
    latency_p95_threshold_ms: float = float(os.getenv("AI_LATENCY_P95_THRESHOLD_MS", "450"))
    error_rate_threshold: float = float(os.getenv("AI_ERROR_RATE_THRESHOLD", "0.03"))

    min_replicas: int = int(os.getenv("AI_MIN_REPLICAS", "2"))
    max_replicas: int = int(os.getenv("AI_MAX_REPLICAS", "6"))
    scale_cooldown_seconds: int = int(os.getenv("AI_SCALE_COOLDOWN_SECONDS", "25"))

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()


def setup_logging() -> logging.Logger:
    log = logging.getLogger("acet_ai_engine")
    log.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    log.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    formatter = JsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level"},
        static_fields={"service": "acet-ai-engine", "mode": settings.orchestration_mode},
    )
    handler.setFormatter(formatter)
    log.addHandler(handler)
    log.propagate = False
    return log


logger = setup_logging()
