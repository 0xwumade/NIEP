# src/analytics/cache.py
"""
Analytics cache manager.

Reads and writes to ncip.analytics_cache using the ncip_analytics role.
Cache keys are SHA-256 hashes of the serialised query parameters.

Design:
  - Cache entries are stored as JSONB in the analytics_cache table.
  - On cache hit: deserialise JSONB → Pandas DataFrame.
  - On cache miss: caller runs the query, then calls cache.store().
  - Cache is invalidated by the ingestion pipeline via fn_invalidate_cache().
  - TTL is optional (expires_at column); None = no expiry.

Usage:
    cache = CacheManager(engine)
    key = cache.make_key("attacks_per_year", {"date_from": "2009-01-01", ...})
    df = cache.get(key)
    if df is None:
        df = run_query(...)
        cache.store(key, df, filter_params={...})
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone, timedelta
from typing import Optional

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.analytics.analytics_logger import get_logger

log = get_logger("cache")


class CacheManager:
    """Read/write analytics results to ncip.analytics_cache."""

    def __init__(self, engine: Engine, default_ttl_hours: Optional[int] = None) -> None:
        self._engine          = engine
        self._default_ttl_hrs = default_ttl_hours  # None = no expiry

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def make_key(self, query_name: str, params: dict) -> str:
        """
        Compute a deterministic cache key from query name + parameters.
        Returns a 64-char hex SHA-256 string.
        """
        payload = json.dumps({"query": query_name, "params": params},
                             sort_keys=True, default=str)
        return hashlib.sha256(payload.encode()).hexdigest()

    def get(self, key: str) -> Optional[pd.DataFrame]:
        """
        Return cached DataFrame for key, or None on miss/expiry.
        """
        try:
            with self._engine.connect() as conn:
                row = conn.execute(
                    text("""
                        SELECT result_data
                        FROM ncip.analytics_cache
                        WHERE cache_key = :key
                          AND is_valid  = TRUE
                          AND (expires_at IS NULL OR expires_at > NOW())
                    """),
                    {"key": key},
                ).fetchone()

            if row is None:
                return None

            data = row[0]
            if isinstance(data, str):
                data = json.loads(data)
            df = pd.DataFrame(data)
            log.debug("Cache HIT: key=%s, rows=%d", key[:16], len(df))
            return df

        except Exception as exc:
            log.warning("Cache GET failed (non-fatal): %s", exc)
            return None

    def store(
        self,
        key:           str,
        df:            pd.DataFrame,
        filter_params: dict,
        ttl_hours:     Optional[int] = None,
    ) -> None:
        """
        Store a DataFrame in the analytics cache.
        """
        try:
            ttl = ttl_hours if ttl_hours is not None else self._default_ttl_hrs
            expires_at = None
            if ttl is not None:
                expires_at = datetime.now(timezone.utc) + timedelta(hours=ttl)

            result_json = df.to_json(orient="records", date_format="iso", default_handler=str)

            with self._engine.connect() as conn:
                conn.execute(
                    text("""
                        INSERT INTO ncip.analytics_cache
                            (cache_key, filter_params, result_data, row_count, expires_at, is_valid)
                        VALUES
                            (:key, :params::jsonb, :data::jsonb, :rows, :expires, TRUE)
                        ON CONFLICT (cache_key) DO UPDATE
                            SET result_data = EXCLUDED.result_data,
                                filter_params = EXCLUDED.filter_params,
                                row_count     = EXCLUDED.row_count,
                                computed_at   = NOW(),
                                expires_at    = EXCLUDED.expires_at,
                                is_valid      = TRUE
                    """),
                    {
                        "key":     key,
                        "params":  json.dumps(filter_params, default=str),
                        "data":    result_json,
                        "rows":    len(df),
                        "expires": expires_at,
                    },
                )
                conn.commit()
            log.debug("Cache STORE: key=%s, rows=%d", key[:16], len(df))

        except Exception as exc:
            log.warning("Cache STORE failed (non-fatal): %s", exc)

    def invalidate_all(self) -> None:
        """Mark all cache entries as invalid (called after ingestion)."""
        try:
            with self._engine.connect() as conn:
                conn.execute(text("SELECT ncip.fn_invalidate_cache()"))
                conn.commit()
            log.info("Analytics cache invalidated")
        except Exception as exc:
            log.warning("Cache invalidation failed: %s", exc)
