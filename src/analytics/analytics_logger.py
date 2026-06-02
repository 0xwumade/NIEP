# src/analytics/analytics_logger.py
"""Structured logging for the NCIP analytics engine."""

import json
import logging
import logging.handlers
import os
from datetime import date
from pathlib import Path

LOG_DIR = Path(os.getenv("NCIP_LOG_DIR", "logs/analytics"))
LOG_DIR.mkdir(parents=True, exist_ok=True)

_today      = date.today().isoformat()
_LOG_FILE   = LOG_DIR / f"{_today}.log"
_JSONL_FILE = LOG_DIR / f"{_today}.jsonl"


class _JsonlFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts":    self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger":record.name,
            "msg":   record.getMessage(),
        }
        for key, val in record.__dict__.items():
            if key not in logging.LogRecord.__dict__ and not key.startswith("_"):
                payload[key] = val
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _configure() -> None:
    root = logging.getLogger("ncip.analytics")
    if root.handlers:
        return
    root.setLevel(logging.DEBUG)

    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    ))
    root.addHandler(console)

    fh = logging.handlers.RotatingFileHandler(
        _LOG_FILE, maxBytes=10 * 1024 * 1024, backupCount=14, encoding="utf-8"
    )
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s — %(message)s"
    ))
    root.addHandler(fh)

    jh = logging.FileHandler(_JSONL_FILE, encoding="utf-8")
    jh.setLevel(logging.INFO)
    jh.setFormatter(_JsonlFormatter())
    root.addHandler(jh)


_configure()


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"ncip.analytics.{name}")
