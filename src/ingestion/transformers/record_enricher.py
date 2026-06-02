# src/ingestion/transformers/record_enricher.py
"""
Record enricher — applies all transformation passes to a NormalizedRecord.

This is the single entry point for the transformation stage.
The orchestrator calls enrich_record() on every validated record
before passing it to the Loader.

Transformation passes (in order):
  1. Actor normalisation  — raw actor strings → canonical actor_codes
  2. Conflict phase tag   — date + state → conflict_phase code
  3. Early-period handler — 2009–2012 data quality adjustments
  4. Reliability re-score — final reliability score after all adjustments

Each pass is idempotent and non-destructive: if a field is already
populated (e.g. actor_canonical_codes set by extractor), it is not
overwritten unless the enricher has higher-confidence information.
"""

from __future__ import annotations

from src.ingestion.models import NormalizedRecord
from src.ingestion.normalizers.actor import normalize_actor_list
from src.ingestion.normalizers.conflict_phase import tag_conflict_phase
from src.ingestion.normalizers.reliability import score_reliability
from src.ingestion.transformers.early_data import apply_early_period_transforms
from src.ingestion.pipeline_logger import get_logger

log = get_logger("record_enricher")


def enrich_record(record: NormalizedRecord) -> NormalizedRecord:
    """
    Apply all transformation passes to a validated NormalizedRecord.

    Mutates the record in place and returns it.
    Called by the orchestrator between validation and loading.
    """

    # --- Pass 1: Actor normalisation ---
    if record.actor_codes and not record.actor_canonical_codes:
        record.actor_canonical_codes = normalize_actor_list(
            record.actor_codes,
            incident_date=record.incident_date,
        )
        log.debug(
            "Actor normalisation: %s → %s (row=%s)",
            record.actor_codes,
            record.actor_canonical_codes,
            record.raw_row_index,
        )

    # --- Pass 2: Conflict phase tagging ---
    if record.conflict_phase is None:
        record.conflict_phase = tag_conflict_phase(
            incident_date=record.incident_date,
            state_name=record.state_name,
        )

    # --- Pass 3: Early-period data quality adjustments ---
    record = apply_early_period_transforms(record)

    # --- Pass 4: Final reliability re-score ---
    # Re-score after all adjustments (location precision may have changed)
    final_score = score_reliability(
        source_code        = record.source_code,
        incident_date      = record.incident_date,
        location_precision = record.location_precision.value
                             if hasattr(record.location_precision, "value")
                             else str(record.location_precision),
    )
    # Only lower the score, never raise it (conservative approach)
    if final_score < record.source_reliability:
        record.source_reliability = final_score

    return record
