# src/cleaning/passes/actor_pass.py
"""
Actor normalisation cleaning pass.

Applies the full actor normalisation logic including:
  - Alias resolution (built-in + config/actor_aliases.json)
  - Boko Haram → ISWAP evolution timeline (date-aware)
  - Ambiguous split-period flagging

Input column:  actor_codes_raw  (pipe-separated raw actor strings)
               OR actor_codes   (same format, alternate column name)
Output column: actor_canonical_codes (pipe-separated canonical codes)

Flags added to dq_flags:
  AMBIGUOUS_ACTOR_ATTRIBUTION  — post-split Boko Haram in 2016–2021
  UNKNOWN_ACTOR_ONLY           — all actors resolved to UNKNOWN_ACTOR
  NO_ACTOR_DATA                — no actor information available
"""

from __future__ import annotations

import pandas as pd
from datetime import date

from src.ingestion.normalizers.actor import normalize_actor_list
from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.actor")


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="actor_normalisation", records_in=len(df))
    df = df.copy()

    if "dq_flags" not in df.columns:
        df["dq_flags"] = ""
    if "actor_canonical_codes" not in df.columns:
        df["actor_canonical_codes"] = ""

    normalised_count  = 0
    ambiguous_count   = 0
    unknown_only      = 0
    no_actor          = 0

    for idx in df.index:
        # Resolve incident date for date-aware disambiguation
        raw_date = df.at[idx, "incident_date"] if "incident_date" in df.columns else None
        incident_date: date | None = None
        if raw_date is not None and pd.notna(raw_date):
            try:
                incident_date = pd.to_datetime(raw_date).date()
            except Exception:
                pass

        # Get raw actor string (try both column names)
        raw_actors_str = ""
        for col in ("actor_codes_raw", "actor_codes"):
            if col in df.columns and pd.notna(df.at[idx, col]):
                raw_actors_str = str(df.at[idx, col]).strip()
                break

        if not raw_actors_str:
            _add_flag(df, idx, "NO_ACTOR_DATA")
            no_actor += 1
            continue

        raw_list = [a.strip() for a in raw_actors_str.split("|") if a.strip()]
        canonical = normalize_actor_list(raw_list, incident_date=incident_date)

        # Store result
        canonical_str = "|".join(canonical) if canonical else ""
        existing = str(df.at[idx, "actor_canonical_codes"])
        if existing != canonical_str:
            df.at[idx, "actor_canonical_codes"] = canonical_str
            normalised_count += 1

        # Flag ambiguous attributions
        if _is_ambiguous_period(incident_date) and _has_generic_boko_haram(raw_list):
            _add_flag(df, idx, "AMBIGUOUS_ACTOR_ATTRIBUTION")
            ambiguous_count += 1

        # Flag unknown-only resolutions
        if canonical and all(c == "UNKNOWN_ACTOR" for c in canonical):
            _add_flag(df, idx, "UNKNOWN_ACTOR_ONLY")
            unknown_only += 1

    result.records_changed = normalised_count
    result.log_change(f"Actor codes normalised: {normalised_count}")
    result.log_change(f"Ambiguous attributions flagged: {ambiguous_count}")
    result.log_change(f"Unknown-only resolutions: {unknown_only}")
    result.log_change(f"No actor data: {no_actor}")

    log.info(
        "actor_pass: %d normalised, %d ambiguous, %d unknown-only, %d no-data",
        normalised_count, ambiguous_count, unknown_only, no_actor,
    )
    return df, result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_ISWAP_SPLIT  = date(2016, 8, 2)
_SHEKAU_DEATH = date(2021, 6, 1)

_GENERIC_BH_TERMS = {
    "boko haram", "boko-haram", "bokoharam",
    "boko haram militants", "boko haram insurgents",
    "boko haram fighters", "boko haram gunmen",
}


def _is_ambiguous_period(d: date | None) -> bool:
    return d is not None and _ISWAP_SPLIT <= d < _SHEKAU_DEATH


def _has_generic_boko_haram(raw_list: list[str]) -> bool:
    return any(r.lower() in _GENERIC_BH_TERMS for r in raw_list)


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
