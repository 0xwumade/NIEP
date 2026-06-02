# src/cleaning/passes/early_data_pass.py
"""
Early-period data quality cleaning pass (2009–2012).

Applies the same logic as transformers/early_data.py but operates on
a DataFrame rather than individual NormalizedRecord objects.

Adjustments for records dated 2009-07-26 – 2012-12-31:
  1. Sets dq_is_early_period = True
  2. Downgrades location_precision from EXACT → APPROXIMATE for
     non-trusted sources (media sources rarely had GPS in 2009–2012)
  3. Appends data quality note to dq_data_quality_note
  4. Applies reliability penalty (re-scores source_reliability)
  5. Flags EARLY_PERIOD_RECORD in dq_flags

Trusted sources (exempt from location precision downgrade):
  ACLED, GTD, UNOSAT
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from src.ingestion.normalizers.reliability import score_reliability, is_early_period
from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.early_data")

_TRUSTED = {"ACLED", "GTD", "UNOSAT"}
_EARLY_START = date(2009, 7, 26)
_EARLY_END   = date(2012, 12, 31)


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="early_period_handling", records_in=len(df))
    df = df.copy()

    if "dq_flags"            not in df.columns: df["dq_flags"]            = ""
    if "dq_is_early_period"  not in df.columns: df["dq_is_early_period"]  = False
    if "dq_data_quality_note"not in df.columns: df["dq_data_quality_note"]= ""

    early_count       = 0
    precision_changed = 0
    reliability_adj   = 0

    for idx in df.index:
        raw_date = df.at[idx, "incident_date"] if "incident_date" in df.columns else None
        if raw_date is None or pd.isna(raw_date):
            continue
        try:
            inc_date = pd.to_datetime(raw_date).date()
        except Exception:
            continue

        if not is_early_period(inc_date):
            continue

        # Mark early period
        df.at[idx, "dq_is_early_period"] = True
        _add_flag(df, idx, "EARLY_PERIOD_RECORD")
        early_count += 1

        notes: list[str] = []
        notes.append(
            f"Early-period record ({inc_date}): "
            "data may be incomplete due to sparse reporting in 2009–2012."
        )

        # Location precision downgrade
        source = str(df.at[idx, "source_code"]).upper() if "source_code" in df.columns and pd.notna(df.at[idx, "source_code"]) else "UNKNOWN"
        precision = str(df.at[idx, "location_precision"]) if "location_precision" in df.columns and pd.notna(df.at[idx, "location_precision"]) else "UNKNOWN"

        if source not in _TRUSTED and precision == "EXACT":
            df.at[idx, "location_precision"] = "APPROXIMATE"
            notes.append(
                "Location precision downgraded EXACT→APPROXIMATE: "
                "media GPS coordinates unreliable in 2009–2012."
            )
            precision = "APPROXIMATE"
            precision_changed += 1

        # Reliability re-score
        current_rel = int(df.at[idx, "source_reliability"]) if "source_reliability" in df.columns and pd.notna(df.at[idx, "source_reliability"]) else 3
        new_rel = score_reliability(
            source_code        = source,
            incident_date      = inc_date,
            location_precision = precision,
        )
        if new_rel < current_rel:
            df.at[idx, "source_reliability"] = new_rel
            notes.append(
                f"Reliability adjusted {current_rel}→{new_rel} (early-period penalty)."
            )
            reliability_adj += 1

        # Fatality underreporting note
        fat = df.at[idx, "fatalities"] if "fatalities" in df.columns else None
        if fat is not None and pd.notna(fat) and int(fat) == 0:
            notes.append(
                "fatalities=0 may reflect underreporting, not a zero-casualty event."
            )

        # Append to data quality note
        existing_note = str(df.at[idx, "dq_data_quality_note"]) if pd.notna(df.at[idx, "dq_data_quality_note"]) else ""
        combined = " | ".join(filter(None, [existing_note] + notes))
        df.at[idx, "dq_data_quality_note"] = combined

    result.records_changed = early_count
    result.log_change(f"Early-period records flagged: {early_count}")
    result.log_change(f"Location precision downgraded: {precision_changed}")
    result.log_change(f"Reliability scores adjusted: {reliability_adj}")

    log.info(
        "early_data_pass: %d early records, %d precision changes, %d reliability adj",
        early_count, precision_changed, reliability_adj,
    )
    return df, result


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
