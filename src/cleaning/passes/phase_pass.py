# src/cleaning/passes/phase_pass.py
"""
Conflict phase tagging cleaning pass.

Applies tag_conflict_phase() to every row, populating or overwriting
the conflict_phase column.

Phase assignment rules (from normalizers/conflict_phase.py):
  1. North-West states from 2020-01-01 → BANDITRY_SURGE
  2. Date-based timeline → EMERGENCE / ESCALATION / PEAK /
     FRAGMENTATION / ISWAP_DOMINANCE / JAS_COLLAPSE / MULTI_FRONT

Also adds a human-readable phase_description column for analyst use.

Flags added to dq_flags:
  PHASE_OVERRIDDEN  — existing phase value was replaced
"""

from __future__ import annotations

import pandas as pd

from src.ingestion.normalizers.conflict_phase import (
    tag_conflict_phase, get_phase_description, VALID_PHASES
)
from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.phase")


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="conflict_phase_tagging", records_in=len(df))
    df = df.copy()

    if "dq_flags" not in df.columns:
        df["dq_flags"] = ""
    if "conflict_phase" not in df.columns:
        df["conflict_phase"] = None
    if "phase_description" not in df.columns:
        df["phase_description"] = None

    tagged    = 0
    overridden = 0

    for idx in df.index:
        raw_date = df.at[idx, "incident_date"] if "incident_date" in df.columns else None
        if raw_date is None or pd.isna(raw_date):
            continue

        try:
            incident_date = pd.to_datetime(raw_date).date()
        except Exception:
            continue

        state = str(df.at[idx, "state_name"]) if "state_name" in df.columns and pd.notna(df.at[idx, "state_name"]) else None

        new_phase = tag_conflict_phase(incident_date, state_name=state)

        existing = df.at[idx, "conflict_phase"]
        if pd.notna(existing) and str(existing).strip() in VALID_PHASES:
            if str(existing).strip() != new_phase:
                _add_flag(df, idx, "PHASE_OVERRIDDEN")
                overridden += 1

        df.at[idx, "conflict_phase"]    = new_phase
        df.at[idx, "phase_description"] = get_phase_description(new_phase)
        tagged += 1

    result.records_changed = tagged
    result.log_change(f"Phases tagged: {tagged}")
    result.log_change(f"Existing phases overridden: {overridden}")

    log.info("phase_pass: %d tagged, %d overridden", tagged, overridden)
    return df, result


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
