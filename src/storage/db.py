# src/storage/db.py
"""
SQLAlchemy engine factory for the NCIP platform.

All modules that need a database connection import get_engine() from here.
Connection parameters are read exclusively from environment variables
(never from config files — Requirement 2.5).

Environment variables:
  NCIP_DB_HOST      — PostgreSQL host (default: localhost)
  NCIP_DB_PORT      — PostgreSQL port (default: 5432)
  NCIP_DB_NAME      — Database name  (default: ncip_db)
  NCIP_DB_USER      — Role name      (default: ncip_ingest)
  NCIP_DB_PASSWORD  — Password       (required; no default)
  NCIP_DB_POOL_SIZE — Connection pool size (default: 5)
  NCIP_DB_SCHEMA    — Search path    (default: ncip,public)

The engine is created once per process (module-level singleton).
Call get_engine() to retrieve it; call dispose_engine() in tests.
"""

from __future__ import annotations

import os
from typing import Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine

_engine: Optional[Engine] = None


def get_engine(role: str = "ingest") -> Engine:
    """
    Return the module-level SQLAlchemy engine.

    role: 'ingest' | 'reader' | 'analytics'
    Selects the appropriate DB user env var prefix.
    """
    global _engine
    if _engine is not None:
        return _engine

    _engine = _build_engine(role)
    return _engine


def _build_engine(role: str) -> Engine:
    host     = os.environ.get("NCIP_DB_HOST",      "127.0.0.1")
    port     = os.environ.get("NCIP_DB_PORT",      "5432")
    dbname   = os.environ.get("NCIP_DB_NAME",      "ncip_db")
    pool_size = int(os.environ.get("NCIP_DB_POOL_SIZE", "5"))
    schema   = os.environ.get("NCIP_DB_SCHEMA",    "ncip,public")

    # Role-specific credentials
    user_env = f"NCIP_DB_USER_{role.upper()}"
    pass_env = f"NCIP_DB_PASSWORD_{role.upper()}"
    user     = os.environ.get(user_env, os.environ.get("NCIP_DB_USER", f"ncip_{role}"))
    password = os.environ.get(pass_env, os.environ.get("NCIP_DB_PASSWORD", ""))

    if not password:
        raise EnvironmentError(
            f"Database password not set. "
            f"Set {pass_env} or NCIP_DB_PASSWORD environment variable."
        )

    url = (
        f"postgresql+psycopg2://{user}:{password}"
        f"@{host}:{port}/{dbname}"
    )

    engine = create_engine(
        url,
        pool_size=pool_size,
        max_overflow=10,
        pool_pre_ping=True,       # detect stale connections
        connect_args={"options": f"-csearch_path={schema}"},
    )

    # Set search_path on every new connection
    @event.listens_for(engine, "connect")
    def set_search_path(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute(f"SET search_path TO {schema}")
        cursor.close()

    return engine


def dispose_engine() -> None:
    """Dispose the engine (used in tests to reset state)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None
