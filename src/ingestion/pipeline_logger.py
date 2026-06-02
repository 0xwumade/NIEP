# src/ingestion/pipeline_logger.py
"""
Structured logging for the NCIP ingestion pipeline.

Every pipeline run gets:
  - a rotating file handler  → logs/ingestion/YYYY-MM-DD.log
  - a console handler        → stdout (INFO and above)
  - a JSON-lines handler     → logs/ingestion/YYYY-MM-DD.jsonl
    (machine-readable; consumed by ingestion_log table summary)

Usage:
    from src.ingestion.pipeline_logger import get_logger
    log = get_logger(__name__)
    log.info("Processing file", extra={"file": "acled_2023.csv"})
"""

import json
import logging
import logging.handlers
import os
from datetime import date
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
LOG_DIR = Path(os.getenv("NCIP_LOG_DIR", "logs/ingestion"))
LOG_DIR.mkdir(parents=True, exist_ok=True)

_today = date.today().isoformat()
_LOG_FILE   = LOG_DIR / f"{_today}.log"
_JSONL_FILE = LOG_DIR / f"{_today}.jsonl"


# ---------------------------------------------------------------------------
# JSON-lines formatter  (one JSON object per log record)
# ---------------------------------------------------------------------------
class _JsonlFormatter(logging.Formatter):
    """Emits each log record as a single JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts":      self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level":   record.levelname,
            "logger":  record.name,
            "msg":     record.getMessage(),
        }
        # Attach any extra fields passed via extra={...}
        for key, val in record.__dict__.items():
            if key not in logging.LogRecord.__dict__ and not key.startswith("_"):
                payload[key] = val
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


# ---------------------------------------------------------------------------
# Root pipeline logger setup (called once at import time)
# ---------------------------------------------------------------------------
def _configure_root_logger() -> None:
    root = logging.getLogger("ncip.ingestion")
    if root.handlers:
        return  # already configured (e.g. in tests)

    root.setLevel(logging.DEBUG)

    # Console — INFO+
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    ))
    root.addHandler(console)

    # Rotating file — DEBUG+ (10 MB, keep 14 days)
    file_handler = logging.handlers.RotatingFileHandler(
        _LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=14, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s — %(message)s"
    ))
    root.addHandler(file_handler)

    # JSON-lines file — INFO+ (for ingestion_log summary extraction)
    jsonl_handler = logging.FileHandler(_JSONL_FILE, encoding="utf-8")
    jsonl_handler.setLevel(logging.INFO)
    jsonl_handler.setFormatter(_JsonlFormatter())
    root.addHandler(jsonl_handler)


_configure_root_logger()


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the ncip.ingestion namespace."""
    return logging.getLogger(f"ncip.ingestion.{name}")
