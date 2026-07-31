from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from typing import Any


SENSITIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("PAN", re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")),
    ("Aadhaar", re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")),
    ("Email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
]

_mask = "REDACTED"


class _PIIFilter(logging.Filter):
    """Filter that redacts PAN, Aadhaar, and email from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for label, pattern in SENSITIVE_PATTERNS:
            if pattern.search(msg):
                record.msg = pattern.sub(_mask, msg)
                record.args = ()
        return True


_pii_filter = _PIIFilter()


class _StructuredFormatter(logging.Formatter):
    """Minimal JSON formatter for production; human-readable for dev."""

    def __init__(self, *, app_env: str = "development") -> None:
        super().__init__()
        self._is_production = app_env != "development"

    def format(self, record: logging.LogRecord) -> str:
        if record.exc_info:
            record.exc_info = None
            record.exc_text = None

        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        log_entry: dict[str, Any] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        if self._is_production:
            return json.dumps(log_entry, ensure_ascii=False)
        else:
            return f"[{timestamp}] {record.levelname:>8} {record.name} | {record.getMessage()}"


def configure_logging(app_env: str = "development") -> logging.Logger:
    """Configure root logger with PII-safe structured logging."""
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_StructuredFormatter(app_env=app_env))
    handler.addFilter(_pii_filter)
    root_logger.addHandler(handler)

    uvicorn_logger = logging.getLogger("uvicorn.access")
    uvicorn_logger.handlers = [handler]

    return root_logger


def get_logger(name: str) -> logging.Logger:
    """Get a PII-safe logger."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_StructuredFormatter())
        handler.addFilter(_pii_filter)
        logger.addHandler(handler)
    return logger
