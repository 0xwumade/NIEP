# src/ingestion/transformers/early_data.py
"""
Early-period data quality transformer (2009–2012).

The 2009–2012 period presents specific data quality challenges:

  1. SPARSE REPORTING
     Many incidents in 2009–2011 were not reported by international
     datasets (ACLED Nigeria coverage begins comprehensively from 2010;
     GTD has gaps for 2009–2010 Nigeria).  Records from this period
     should be treated as a lower bound on actual incident counts.

  2. INCONSISTENT COORDINATES
     Early records often lack GPS coordinates.  Locations are frequently
     given only as state or city names.  The geocoder will snap these to
     LGA or state centroids, which must be flagged explicitly.

  3. ACTOR ATTRIBUTION UNCERTAINTY
     In 2009–2011, "Boko Haram" was not yet a widely used label in
     international datasets.  Records may appear as "unknown gunmen",
     "Islamic militants", or "sect members".  The actor normaliser
     handles this, but the uncertainty should be noted.

  4. CASUALTY COUNT UNDERREPORTING
     Early fatality counts are frequently underreported.  Records with
     fatalities=0 from this period should not be interpreted as
     zero-casualty events — they may simply be unreported.

  5. DATE PRECISION
     Many early records have only month or year precision (GTD iday=0).
     The date_precision field captures this, but downstream analysis
     must account for it.

This transformer applies the following adjustments to NormalizedRecord
objects dated 2009-07-26 – 2012-12-31:

  - Sets is_early_period = True
  - Appends a data_quality_note describing the limitations
  - Adjusts location_precision to APPROXIMATE if it was EXACT but
    the source is not ACLED or GTD (media sources rarely had GPS in 2009)
  - Applies a reliability penalty via the reliability scorer
  - Does NOT modify fatality counts (no imputation — that is analytics work)
"""

from __future__ import annotations

from datetime import date

from src.ingestion.models import NormalizedRecord, LocationPrecision
from src.ingestion.normalizers.reliability import is_early_period, score_reliability
from src.ingestion.pipeline_logger import get_logger

log = get_logger("early_data_transformer")

# Sources considered reliable enough to trust EXACT coordinates in early period
_TRUSTED_EARLY_SOURCES = {"ACLED", "GTD", "UNOSAT"}

# Early period boundary
_EARLY_END = date(2012, 12, 31)


def apply_early_period_transforms(record: NormalizedRecord) -> NormalizedRecord:
    """
    Apply early-period data quality adjustments to a NormalizedRecord.

    Returns the record (mutated in place — dataclass is mutable).
    No-op for records outside the 2009–2012 window.
    """
    if not is_early_period(record.incident_date):
        return record

    record.is_early_period = True

    # --- Build data quality note ---
    notes: list[str] = []
    notes.append(
        f"Early-period record ({record.incident_date}): "
        "data may be incomplete due to sparse reporting in 2009–2012."
    )

    # --- Location precision downgrade for non-trusted sources ---
    if (
        record.source_code.upper() not in _TRUSTED_EARLY_SOURCES
        and record.location_precision == LocationPrecision.EXACT
    ):
        record.location_precision = LocationPrecision.APPROXIMATE
        notes.append(
            "Location precision downgraded from EXACT to APPROXIMATE: "
            "GPS coordinates from media sources in 2009–2012 are unreliable."
        )
        log.debug(
            "Early-period location precision downgraded: row=%s file=%s",
            record.raw_row_index, record.source_file,
        )

    # --- Reliability re-score with early-period penalty ---
    adjusted_score = score_reliability(
        source_code        = record.source_code,
        incident_date      = record.incident_date,
        location_precision = record.location_precision.value
                             if hasattr(record.location_precision, "value")
                             else record.location_precision,
    )
    if adjusted_score < record.source_reliability:
        notes.append(
            f"Reliability score adjusted from {record.source_reliability} "
            f"to {adjusted_score} (early-period penalty applied)."
        )
        record.source_reliability = adjusted_score

    # --- Actor attribution note for early records ---
    if not record.actor_canonical_codes:
        notes.append(
            "Actor attribution uncertain: 'Boko Haram' label was not consistently "
            "applied in international datasets before 2011."
        )

    # --- Fatality underreporting note ---
    if record.fatalities == 0:
        notes.append(
            "Fatalities=0 may reflect underreporting rather than a zero-casualty event."
        )

    record.data_quality_note = " | ".join(notes)
    return record
