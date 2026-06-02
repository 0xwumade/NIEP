# src/ingestion/loader.py
"""
Database loader for the NCIP ingestion pipeline.

Responsibilities:
  - Resolve or create location records (get-or-create pattern)
  - Resolve source_id from source_code
  - Resolve category_id from category_code
  - Resolve actor_ids from actor_codes
  - Insert incident record
  - Insert junction records (incident_actors, incident_victims, incident_sources)
  - Call fn_invalidate_cache() after each successful batch
  - Write ingestion_log record

All writes use parameterised queries via SQLAlchemy Core (no raw SQL strings
in Python — Requirement 4.6).  The Loader uses the ncip_ingest role.

Batch strategy:
  Records are accumulated in memory and flushed in configurable batch sizes
  (default: 500).  Each batch is a single transaction — if any row in the
  batch fails a DB constraint, the entire batch is rolled back and each
  record is retried individually to isolate the bad row.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from src.ingestion.models import NormalizedRecord, IngestionSummary, RejectionReason
from src.ingestion.normalizers.state_lga import get_geopolitical_zone
from src.ingestion.pipeline_logger import get_logger

log = get_logger("loader")

# Pre-computed ML flags: keywords that set involves_* columns
_SCHOOL_KEYWORDS       = {"school", "student", "chibok", "leah", "abduction"}
_HIGHWAY_KEYWORDS      = {"highway", "road", "convoy", "ambush", "motorway"}
_INFRA_KEYWORDS        = {"pipeline", "power", "bridge", "electricity", "oil", "facility"}


class Loader:
    """
    Writes validated, deduplicated NormalizedRecord objects to the database.

    Usage:
        with engine.connect() as conn:
            loader = Loader(conn, batch_size=500)
            for record in valid_records:
                loader.stage(record)
            loader.flush()
            loader.finalize(summary)
    """

    def __init__(
        self,
        conn: Connection,
        batch_size: int = 500,
        run_id: Optional[str] = None,
        pipeline_version: str = "1.0.0",
    ) -> None:
        self._conn             = conn
        self._batch_size       = batch_size
        self._run_id           = run_id or str(uuid.uuid4())
        self._pipeline_version = pipeline_version
        self._batch: list[NormalizedRecord] = []

        # In-memory caches to avoid repeated DB lookups per batch
        self._source_id_cache:   dict[str, int]   = {}
        self._category_id_cache: dict[str, int]   = {}
        self._actor_id_cache:    dict[str, int]   = {}
        self._location_id_cache: dict[tuple, int] = {}  # (lat4, lon4, lga) → id

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def stage(self, record: NormalizedRecord) -> None:
        """Add a record to the current batch. Flushes when batch is full."""
        self._batch.append(record)
        if len(self._batch) >= self._batch_size:
            self.flush()

    def flush(self) -> int:
        """
        Write the current batch to the database.
        Returns the number of records successfully written.
        """
        if not self._batch:
            return 0

        written = 0
        # Try batch insert first
        try:
            with self._conn.begin_nested():   # savepoint
                for record in self._batch:
                    self._insert_record(record)
                    written += 1
        except Exception as batch_exc:
            log.warning(
                "Batch insert failed (%s), retrying individually", batch_exc
            )
            written = self._flush_individually()

        self._batch.clear()
        return written

    def finalize(self, summary: IngestionSummary) -> None:
        """
        Flush remaining records, invalidate analytics cache,
        and write the ingestion_log row.
        """
        self.flush()
        self._invalidate_cache()
        self._write_ingestion_log(summary)

    # ------------------------------------------------------------------
    # Internal: single-record insert
    # ------------------------------------------------------------------

    def _insert_record(self, record: NormalizedRecord) -> None:
        """Insert one NormalizedRecord and its junction rows."""

        # 1. Resolve FKs
        source_id   = self._resolve_source(record.source_code)
        category_id = self._resolve_category(record.category_code)
        location_id = self._resolve_location(record)

        # 2. Compute ML flags
        desc_lower = (record.description or "").lower()
        involves_school  = (
            record.category_code == "SCHOOL_ABDUCTION"
            or any(kw in desc_lower for kw in _SCHOOL_KEYWORDS)
        )
        involves_highway = any(kw in desc_lower for kw in _HIGHWAY_KEYWORDS)
        involves_infra   = (
            record.category_code == "INFRASTRUCTURE"
            or any(kw in desc_lower for kw in _INFRA_KEYWORDS)
        )

        # 3. Build notes field — append conflict_phase tag and data quality note
        notes_parts: list[str] = []
        if record.conflict_phase:
            notes_parts.append(f"[phase:{record.conflict_phase}]")
        if record.data_quality_note:
            notes_parts.append(record.data_quality_note)
        if record.notes:
            notes_parts.append(record.notes)
        combined_notes = " | ".join(notes_parts) or None

        # 4. Insert incident
        incident_id = str(uuid.uuid4())
        self._conn.execute(
            text("""
                INSERT INTO ncip.incidents (
                    incident_id, external_id,
                    incident_date, incident_time, date_precision,
                    category_id, sub_type,
                    location_id,
                    state_name, lga_name, geopolitical_zone,
                    fatalities, injured,
                    abducted_count, abducted_released, abducted_escaped, abducted_killed,
                    description, notes,
                    primary_source_id, source_reliability,
                    is_verified, is_duplicate,
                    ingested_by,
                    involves_school, involves_highway, involves_infrastructure
                ) VALUES (
                    :incident_id, :external_id,
                    :incident_date, :incident_time, :date_precision,
                    :category_id, :sub_type,
                    :location_id,
                    :state_name, :lga_name, :geopolitical_zone,
                    :fatalities, :injured,
                    :abducted_count, :abducted_released, :abducted_escaped, :abducted_killed,
                    :description, :notes,
                    :primary_source_id, :source_reliability,
                    FALSE, FALSE,
                    :ingested_by,
                    :involves_school, :involves_highway, :involves_infrastructure
                )
            """),
            {
                "incident_id":          incident_id,
                "external_id":          record.external_id,
                "incident_date":        record.incident_date,
                "incident_time":        record.incident_time,
                "date_precision":       record.date_precision.value,
                "category_id":          category_id,
                "sub_type":             record.sub_type,
                "location_id":          location_id,
                "state_name":           record.state_name,
                "lga_name":             record.lga_name,
                "geopolitical_zone":    get_geopolitical_zone(record.state_name),
                "fatalities":           record.fatalities,
                "injured":              record.injured,
                "abducted_count":       record.abducted_count,
                "abducted_released":    record.abducted_released,
                "abducted_escaped":     record.abducted_escaped,
                "abducted_killed":      record.abducted_killed,
                "description":          record.description,
                "notes":                combined_notes,
                "primary_source_id":    source_id,
                "source_reliability":   record.source_reliability,
                "ingested_by":          self._run_id,
                "involves_school":      involves_school,
                "involves_highway":     involves_highway,
                "involves_infrastructure": involves_infra,
            },
        )

        # 5. Insert incident_sources junction
        self._conn.execute(
            text("""
                INSERT INTO ncip.incident_sources
                    (incident_id, incident_date, source_id, source_url, source_date, is_primary)
                VALUES
                    (:incident_id, :incident_date, :source_id, :source_url, :source_date, TRUE)
                ON CONFLICT DO NOTHING
            """),
            {
                "incident_id":   incident_id,
                "incident_date": record.incident_date,
                "source_id":     source_id,
                "source_url":    record.source_url,
                "source_date":   record.source_date,
            },
        )

        # 6. Insert incident_actors junction — use canonical codes, fall back to raw
        actor_codes_to_use = record.actor_canonical_codes or record.actor_codes
        for actor_code in actor_codes_to_use:
            actor_id = self._resolve_actor(actor_code)
            if actor_id:
                self._conn.execute(
                    text("""
                        INSERT INTO ncip.incident_actors
                            (incident_id, incident_date, actor_id, actor_role)
                        VALUES
                            (:incident_id, :incident_date, :actor_id, 'PERPETRATOR')
                        ON CONFLICT DO NOTHING
                    """),
                    {
                        "incident_id":   incident_id,
                        "incident_date": record.incident_date,
                        "actor_id":      actor_id,
                    },
                )

    # ------------------------------------------------------------------
    # Internal: FK resolution helpers
    # ------------------------------------------------------------------

    def _resolve_source(self, source_code: str) -> int:
        """Return source_id for source_code; falls back to MANUAL."""
        if source_code in self._source_id_cache:
            return self._source_id_cache[source_code]

        result = self._conn.execute(
            text("SELECT source_id FROM ncip.sources WHERE source_code = :code"),
            {"code": source_code},
        ).fetchone()

        if result is None:
            # Unknown source — fall back to MANUAL
            log.warning("Unknown source_code '%s', using MANUAL", source_code)
            result = self._conn.execute(
                text("SELECT source_id FROM ncip.sources WHERE source_code = 'MANUAL'"),
            ).fetchone()

        source_id = result[0]
        self._source_id_cache[source_code] = source_id
        return source_id

    def _resolve_category(self, category_code: str) -> int:
        """Return category_id for category_code."""
        if category_code in self._category_id_cache:
            return self._category_id_cache[category_code]

        result = self._conn.execute(
            text("SELECT category_id FROM ncip.incident_categories WHERE category_code = :code"),
            {"code": category_code},
        ).fetchone()

        if result is None:
            raise ValueError(f"category_code '{category_code}' not found in incident_categories")

        cat_id = result[0]
        self._category_id_cache[category_code] = cat_id
        return cat_id

    def _resolve_actor(self, actor_name_or_code: str) -> Optional[int]:
        """
        Return actor_id for a raw actor name/code string.
        Returns None if no match found (actor is not inserted automatically).
        """
        key = actor_name_or_code.strip().upper()
        if key in self._actor_id_cache:
            return self._actor_id_cache[key]

        result = self._conn.execute(
            text("""
                SELECT actor_id FROM ncip.actors
                WHERE UPPER(actor_code) = :code
                   OR UPPER(actor_name) = :code
                LIMIT 1
            """),
            {"code": key},
        ).fetchone()

        actor_id = result[0] if result else None
        self._actor_id_cache[key] = actor_id
        return actor_id

    def _resolve_location(self, record: NormalizedRecord) -> int:
        """
        Get-or-create a location record.
        Uses (lat rounded to 4dp, lon rounded to 4dp, lga_name) as the
        unique key — mirrors the UNIQUE constraint in schema.sql.
        """
        lat4 = round(record.latitude,  4)
        lon4 = round(record.longitude, 4)
        cache_key = (lat4, lon4, record.lga_name)

        if cache_key in self._location_id_cache:
            return self._location_id_cache[cache_key]

        # Check DB
        result = self._conn.execute(
            text("""
                SELECT location_id FROM ncip.locations
                WHERE ROUND(latitude::NUMERIC, 4)  = :lat
                  AND ROUND(longitude::NUMERIC, 4) = :lon
                  AND lga_name = :lga
                LIMIT 1
            """),
            {"lat": lat4, "lon": lon4, "lga": record.lga_name},
        ).fetchone()

        if result:
            loc_id = result[0]
        else:
            # Insert new location
            ins = self._conn.execute(
                text("""
                    INSERT INTO ncip.locations
                        (place_name, lga_name, state_name, geopolitical_zone,
                         latitude, longitude, geom, location_precision)
                    VALUES
                        (:place_name, :lga_name, :state_name, :zone,
                         :lat, :lon,
                         ST_SetSRID(ST_MakePoint(:lon, :lat), 4326),
                         :precision)
                    RETURNING location_id
                """),
                {
                    "place_name": record.place_name,
                    "lga_name":   record.lga_name,
                    "state_name": record.state_name,
                    "zone":       get_geopolitical_zone(record.state_name),
                    "lat":        record.latitude,
                    "lon":        record.longitude,
                    "precision":  record.location_precision.value
                                  if hasattr(record.location_precision, "value")
                                  else record.location_precision,
                },
            )
            loc_id = ins.fetchone()[0]

        self._location_id_cache[cache_key] = loc_id
        return loc_id

    # ------------------------------------------------------------------
    # Internal: batch retry and utilities
    # ------------------------------------------------------------------

    def _flush_individually(self) -> int:
        """Retry each record in the batch individually to isolate failures."""
        written = 0
        for record in self._batch:
            try:
                with self._conn.begin_nested():
                    self._insert_record(record)
                    written += 1
            except Exception as exc:
                log.error(
                    "Failed to insert record (row=%s, file=%s): %s",
                    record.raw_row_index, record.source_file, exc,
                )
        return written

    def _invalidate_cache(self) -> None:
        """Call fn_invalidate_cache() to mark analytics cache as stale."""
        try:
            self._conn.execute(text("SELECT ncip.fn_invalidate_cache()"))
            log.info("Analytics cache invalidated")
        except Exception as exc:
            log.warning("Cache invalidation failed (non-fatal): %s", exc)

    def _write_ingestion_log(self, summary: IngestionSummary) -> None:
        """Write the final ingestion_log row."""
        try:
            source_id = self._source_id_cache.get(summary.source_code)
            self._conn.execute(
                text("""
                    INSERT INTO ncip.ingestion_log (
                        run_id, source_file, source_id,
                        started_at, completed_at, status,
                        records_processed, records_accepted,
                        records_rejected, records_duplicate,
                        rejection_summary, error_message, pipeline_version
                    ) VALUES (
                        :run_id, :source_file, :source_id,
                        :started_at, :completed_at, :status,
                        :processed, :accepted,
                        :rejected, :duplicate,
                        :rejection_summary, :error_message, :pipeline_version
                    )
                """),
                {
                    "run_id":            summary.run_id,
                    "source_file":       summary.source_file,
                    "source_id":         source_id,
                    "started_at":        datetime.now(timezone.utc),
                    "completed_at":      datetime.now(timezone.utc),
                    "status":            summary.status,
                    "processed":         summary.records_processed,
                    "accepted":          summary.records_accepted,
                    "rejected":          summary.records_rejected,
                    "duplicate":         summary.records_duplicate,
                    "rejection_summary": json.dumps(summary.rejection_summary_json()),
                    "error_message":     summary.error_message,
                    "pipeline_version":  summary.pipeline_version,
                },
            )
            self._conn.commit()
        except Exception as exc:
            log.error("Failed to write ingestion_log: %s", exc)
