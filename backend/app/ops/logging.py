"""Basic JSON logging with redaction for common credential patterns."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import structlog
from app.security.redaction import redact_obj, redact_text


def redact(value: str) -> str:
    """Backward-compatible logging redaction helper."""
    return redact_text(value)


def _redact_event(_logger: object, _method: str, event_dict: dict[str, object]) -> dict[str, object]:
    return redact_obj(event_dict)


def configure_logging(data_dir: Path) -> None:
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    stream_handler = logging.StreamHandler()
    file_handler = RotatingFileHandler(
        log_dir / "jarvis.log", maxBytes=10 * 1024 * 1024, backupCount=10, encoding="utf-8"
    )
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(stream_handler)
    root_logger.addHandler(file_handler)
    root_logger.setLevel(logging.INFO)

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            _redact_event,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        processor=structlog.processors.JSONRenderer(),
        foreign_pre_chain=[_redact_event, structlog.processors.TimeStamper(fmt="iso")],
    )
    stream_handler.setFormatter(formatter)
    file_handler.setFormatter(formatter)
