import logging
import sys
try:
    from pythonjsonlogger.json import JsonFormatter
except ImportError:
    from pythonjsonlogger import jsonlogger

    JsonFormatter = jsonlogger.JsonFormatter

from app.config import settings


def setup_logging() -> logging.Logger:
    """Configure structured JSON logging with node metadata."""
    logger = logging.getLogger("acet_backend")
    logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    logger.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    formatter = JsonFormatter(
        fmt="%(asctime)s %(levelname)s %(name)s %(message)s",
        rename_fields={"asctime": "timestamp", "levelname": "level"},
        static_fields={
            "service": "acet-backend",
            "node_id": settings.node_id,
            "environment": settings.environment,
        },
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.propagate = False

    # Align uvicorn loggers to JSON output
    for uvicorn_logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(uvicorn_logger_name)
        uv_logger.handlers.clear()
        uv_logger.addHandler(handler)
        uv_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))

    return logger


logger = setup_logging()
