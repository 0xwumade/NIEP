# src/ingestion/normalizers/reliability.py
"""
Source reliability scoring for the NCIP ingestion pipeline.

Reliability is a 1–5 integer score (mirrors ncip.sources.reliability_score):
  1 = UNVERIFIED   — single source, unconfirmed, social media
  2 = LOW          — single media report, no corroboration
  3 = MODERATE     — established media outlet, plausible but unverified
  4 = HIGH         — academic dataset, NGO report, or multi-source corroboration
  5 = CONFIRMED    — primary source (ACLED, official government report, UN)

Scoring factors (applied in order, each can adjust the base score):
  1. Source type base score (from sources table / source_code)
  2. Date-period penalty: 2009–2012 records get -1 (sparse early data)
  3. Corroboration bonus: +1 if multiple sources confirm the incident
  4. Doubt flag penalty: -1 if GTD doubtterr=1 or similar uncertainty flag
  5. Location precision penalty: -1 if location_precision is STATE_CENTROID or UNKNOWN
  6. Floor/ceiling: clamped to [1, 5]

This module is called by extractors and the Transformer stage.
The final score is stored in NormalizedRecord.source_reliability and
written to incidents.source_reliability.
"""

from __future__ import annotations

from datetime import date
from typing import Optional


# ---------------------------------------------------------------------------
# Base scores by source_code (mirrors ncip.sources seed data)
# ---------------------------------------------------------------------------
_SOURCE_BASE_SCORES: dict[str, int] = {
    "ACLED":        5,
    "UNOSAT":       4,
    "NIGERIA_SEC":  4,   # CFR Nigeria Security Tracker
    "GTD":          4,
    "PREMIUM_TIMES":3,
    "PUNCH_NG":     3,
    "MANUAL":       2,
    "UNKNOWN":      1,
}

# Early-period date range (2009-07-26 – 2012-12-31)
_EARLY_PERIOD_END = date(2012, 12, 31)
_EARLY_PERIOD_START = date(2009, 7, 26)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def score_reliability(
    source_code:        str,
    incident_date:      Optional[date]  = None,
    location_precision: Optional[str]   = None,
    has_doubt_flag:     bool            = False,
    corroboration_count: int            = 1,
) -> int:
    """
    Compute a reliability score (1–5) for an incident record.

    Args:
        source_code:         Canonical source code (e.g. 'ACLED', 'GTD').
        incident_date:       Date of the incident (for early-period penalty).
        location_precision:  Location precision string from LocationPrecision enum.
        has_doubt_flag:      True if the source flags this record as uncertain
                             (e.g. GTD doubtterr=1).
        corroboration_count: Number of independent sources confirming this incident.
                             1 = single source (no bonus), 2+ = corroborated.

    Returns:
        Integer reliability score in range [1, 5].
    """
    # 1. Base score from source type
    score = _SOURCE_BASE_SCORES.get(source_code.upper(), 2)

    # 2. Early-period penalty (2009–2012 data is sparse and inconsistently reported)
    if (
        incident_date is not None
        and _EARLY_PERIOD_START <= incident_date <= _EARLY_PERIOD_END
        and source_code.upper() not in ("ACLED", "GTD")  # academic sources exempt
    ):
        score -= 1

    # 3. Corroboration bonus
    if corroboration_count >= 2:
        score += 1

    # 4. Doubt flag penalty
    if has_doubt_flag:
        score -= 1

    # 5. Location precision penalty
    if location_precision in ("STATE_CENTROID", "UNKNOWN"):
        score -= 1

    # 6. Clamp to [1, 5]
    return max(1, min(5, score))


def get_reliability_label(score: int) -> str:
    """Return the human-readable label for a reliability score."""
    _LABELS = {1: "UNVERIFIED", 2: "LOW", 3: "MODERATE", 4: "HIGH", 5: "CONFIRMED"}
    return _LABELS.get(score, "UNKNOWN")


def is_early_period(incident_date: date) -> bool:
    """Return True if the incident falls in the sparse 2009–2012 data period."""
    return _EARLY_PERIOD_START <= incident_date <= _EARLY_PERIOD_END
