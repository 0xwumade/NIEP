# src/ingestion/models.py
"""
Intermediate data models used throughout the ingestion pipeline.

These are plain Python dataclasses — no ORM dependency.
They act as the contract between ETL stages:
  Extractor → NormalizedRecord → Validator → LoadRecord → Loader

Keeping models separate from SQLAlchemy ORM models means the pipeline
can be tested without a live database.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date, time
from enum import Enum
from typing import Optional


# ---------------------------------------------------------------------------
# Enumerations (mirror the CHECK constraints in schema.sql)
# ---------------------------------------------------------------------------

class DatePrecision(str, Enum):
    DAY     = "DAY"
    WEEK    = "WEEK"
    MONTH   = "MONTH"
    YEAR    = "YEAR"
    UNKNOWN = "UNKNOWN"


class LocationPrecision(str, Enum):
    EXACT           = "EXACT"
    APPROXIMATE     = "APPROXIMATE"
    LGA_CENTROID    = "LGA_CENTROID"
    STATE_CENTROID  = "STATE_CENTROID"
    UNKNOWN         = "UNKNOWN"


class RejectionReason(str, Enum):
    MISSING_FIELD       = "missing_field"
    UNRECOGNISED_CATEGORY = "unrecognised_category"
    DUPLICATE_RECORD    = "duplicate_record"
    PARSE_ERROR         = "parse_error"
    DATE_OUT_OF_RANGE   = "date_out_of_range"
    INVALID_COORDINATES = "invalid_coordinates"
    FILE_ERROR          = "file_error"


# ---------------------------------------------------------------------------
# NormalizedRecord
# Output of the Extractor + Transformer stages.
# All fields are Python-native types; no DB-specific types yet.
# ---------------------------------------------------------------------------

@dataclass
class NormalizedRecord:
    """
    A single incident record after source-specific extraction and
    field normalisation, but before database validation and load.
    """
    # --- Mandatory fields (validator will reject if absent) ---
    incident_date:      date
    category_code:      str                     # must match incident_categories.category_code
    state_name:         str
    lga_name:           str

    # --- Spatial (at least one of coords or lga_name must be present) ---
    latitude:           Optional[float] = None
    longitude:          Optional[float] = None
    place_name:         Optional[str]   = None
    location_precision: LocationPrecision = LocationPrecision.EXACT

    # --- Temporal ---
    incident_time:      Optional[time]  = None
    date_precision:     DatePrecision   = DatePrecision.DAY

    # --- Casualties ---
    fatalities:         int = 0
    injured:            int = 0
    abducted_count:     int = 0
    abducted_released:  int = 0
    abducted_escaped:   int = 0
    abducted_killed:    int = 0

    # --- Narrative ---
    description:        Optional[str]   = None
    sub_type:           Optional[str]   = None
    notes:              Optional[str]   = None

    # --- Source attribution ---
    source_code:        str             = "MANUAL"   # must match sources.source_code
    source_reliability: int             = 3          # 1–5
    source_url:         Optional[str]   = None
    source_date:        Optional[date]  = None
    external_id:        Optional[str]   = None       # upstream system ID (e.g. ACLED event_id)

    # --- Actor codes (list of raw actor strings from source) ---
    actor_codes:        list[str]       = field(default_factory=list)

    # --- Normalised actor codes (list of canonical actor_code values after normalisation) ---
    # Populated by normalizers/actor.py; used by Loader for incident_actors inserts.
    actor_canonical_codes: list[str]   = field(default_factory=list)

    # --- Victim breakdown: {victim_category_code: {fatalities, injured, abducted}} ---
    victim_breakdown:   dict            = field(default_factory=dict)

    # --- Conflict phase (populated by normalizers/conflict_phase.py) ---
    # One of: EMERGENCE, ESCALATION, PEAK, FRAGMENTATION, ISWAP_DOMINANCE,
    #         BANDITRY_SURGE, MULTI_FRONT, ONGOING — or None if unclassified.
    conflict_phase:     Optional[str]   = None

    # --- Early-data quality flags (set by transformers/early_data.py for 2009–2012) ---
    data_quality_note:  Optional[str]   = None   # free-text note on data limitations
    is_early_period:    bool            = False   # True for records dated 2009-07-26 – 2012-12-31

    # --- Pipeline metadata ---
    raw_row_index:      Optional[int]   = None       # original row number in source file
    source_file:        Optional[str]   = None


# ---------------------------------------------------------------------------
# RejectedRecord
# Produced by the Validator for any record that fails validation.
# ---------------------------------------------------------------------------

@dataclass
class RejectedRecord:
    reason:         RejectionReason
    detail:         str
    raw_row_index:  Optional[int]   = None
    source_file:    Optional[str]   = None
    raw_data:       Optional[dict]  = None   # original row dict for audit


# ---------------------------------------------------------------------------
# IngestionSummary
# Returned by the Orchestrator at the end of a pipeline run.
# Written to ncip.ingestion_log.
# ---------------------------------------------------------------------------

@dataclass
class IngestionSummary:
    run_id:             str             = field(default_factory=lambda: str(uuid.uuid4()))
    source_file:        str             = ""
    source_code:        str             = "MANUAL"
    records_processed:  int             = 0
    records_accepted:   int             = 0
    records_rejected:   int             = 0
    records_duplicate:  int             = 0
    rejection_counts:   dict            = field(default_factory=dict)
    status:             str             = "RUNNING"   # RUNNING | COMPLETED | FAILED | PARTIAL
    error_message:      Optional[str]   = None
    pipeline_version:   str             = "1.0.0"

    def rejection_summary_json(self) -> dict:
        """Returns rejection_counts formatted for ingestion_log.rejection_summary."""
        return {r.value: self.rejection_counts.get(r, 0) for r in RejectionReason}

    def record_rejection(self, reason: RejectionReason) -> None:
        self.records_rejected += 1
        self.rejection_counts[reason] = self.rejection_counts.get(reason, 0) + 1
        if reason == RejectionReason.DUPLICATE_RECORD:
            self.records_duplicate += 1
