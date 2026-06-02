# src/cleaning/passes/state_lga_pass.py
"""
State/LGA normalisation cleaning pass.

Applies normalize_state_name() and normalize_lga_name() to every row
in the DataFrame.  Ensures 2009–2026 consistency by using the same
canonical lookup used by the ingestion pipeline.

Changes made:
  - state_name: raw → canonical (e.g. "borno state" → "Borno")
  - lga_name:   raw → canonical title-cased form
  - geopolitical_zone: populated from state_name if missing
  - Rows where state_name cannot be resolved are flagged with
    dq_flags += "UNRESOLVED_STATE" (not dropped — analyst decision)
"""

from __future__ import annotations

import pandas as pd

from src.ingestion.normalizers.state_lga import (
    normalize_state_name, normalize_lga_name, get_geopolitical_zone
)
from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.state_lga")


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="state_lga_normalisation", records_in=len(df))
    df = df.copy()

    # Ensure dq_flags column exists
    if "dq_flags" not in df.columns:
        df["dq_flags"] = ""

    state_changes = 0
    lga_changes   = 0
    zone_fills    = 0
    unresolved    = 0

    for idx in df.index:
        raw_state = str(df.at[idx, "state_name"]) if pd.notna(df.at[idx, "state_name"]) else ""
        canonical_state = normalize_state_name(raw_state)

        if canonical_state is None:
            # Cannot resolve — flag but keep original
            _add_flag(df, idx, "UNRESOLVED_STATE")
            unresolved += 1
            continue

        if canonical_state != raw_state:
            df.at[idx, "state_name"] = canonical_state
            state_changes += 1

        # LGA normalisation
        raw_lga = str(df.at[idx, "lga_name"]) if pd.notna(df.at[idx, "lga_name"]) else ""
        canonical_lga = normalize_lga_name(raw_lga, canonical_state)
        if canonical_lga and canonical_lga != raw_lga:
            df.at[idx, "lga_name"] = canonical_lga
            lga_changes += 1

        # Geopolitical zone fill
        if "geopolitical_zone" in df.columns:
            current_zone = df.at[idx, "geopolitical_zone"]
            if pd.isna(current_zone) or str(current_zone).strip() == "":
                zone = get_geopolitical_zone(canonical_state)
                if zone:
                    df.at[idx, "geopolitical_zone"] = zone
                    zone_fills += 1

    result.records_changed = state_changes + lga_changes + zone_fills
    result.log_change(f"State names normalised: {state_changes}")
    result.log_change(f"LGA names normalised: {lga_changes}")
    result.log_change(f"Geopolitical zones filled: {zone_fills}")
    result.log_change(f"Unresolved states flagged: {unresolved}")

    log.info(
        "state_lga_pass: %d state, %d LGA, %d zone, %d unresolved",
        state_changes, lga_changes, zone_fills, unresolved,
    )
    return df, result


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
