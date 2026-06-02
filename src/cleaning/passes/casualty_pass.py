# src/cleaning/passes/casualty_pass.py
"""
Casualty count validation and consistency cleaning pass.

Rules:
  1. fatalities, injured, abducted_count must be non-negative integers.
     Negative values → set to 0, flag NEGATIVE_CASUALTY_COUNT.
     Non-numeric values → set to 0, flag CASUALTY_PARSE_ERROR.

  2. abducted_released + abducted_escaped + abducted_killed
     must not exceed abducted_count.
     If they do → flag ABDUCTION_SUBTOTAL_EXCEEDS_TOTAL.
     (Values are NOT modified — analyst must review.)

  3. Implausibly high single-incident fatality counts:
     fatalities > 500 → flag HIGH_FATALITY_COUNT (anomaly, not error).
     This threshold is configurable via FATALITY_ANOMALY_THRESHOLD.

  4. Missing casualty data for non-ARMED_CLASH categories:
     If fatalities=0 AND injured=0 AND abducted_count=0 for a
     KIDNAPPING or SCHOOL_ABDUCTION record → flag ZERO_CASUALTY_SUSPICIOUS.
"""

from __future__ import annotations

import pandas as pd

from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.casualty")

FATALITY_ANOMALY_THRESHOLD = 500
ABDUCTION_ANOMALY_THRESHOLD = 1000

_CASUALTY_COLS = ["fatalities", "injured", "abducted_count",
                  "abducted_released", "abducted_escaped", "abducted_killed"]

_SUSPICIOUS_ZERO_CATEGORIES = {"KIDNAPPING", "SCHOOL_ABDUCTION"}


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="casualty_validation", records_in=len(df))
    df = df.copy()

    if "dq_flags" not in df.columns:
        df["dq_flags"] = ""

    parse_errors    = 0
    negative_fixed  = 0
    subtotal_issues = 0
    high_fatality   = 0
    zero_suspicious = 0

    for idx in df.index:
        # --- Rule 1: coerce to non-negative int ---
        for col in _CASUALTY_COLS:
            if col not in df.columns:
                continue
            val = df.at[idx, col]
            if pd.isna(val):
                df.at[idx, col] = 0
                continue
            try:
                int_val = int(float(str(val)))
                if int_val < 0:
                    df.at[idx, col] = 0
                    _add_flag(df, idx, "NEGATIVE_CASUALTY_COUNT")
                    negative_fixed += 1
                else:
                    df.at[idx, col] = int_val
            except (ValueError, TypeError):
                df.at[idx, col] = 0
                _add_flag(df, idx, "CASUALTY_PARSE_ERROR")
                parse_errors += 1

        # --- Rule 2: abduction subtotal consistency ---
        if all(c in df.columns for c in ["abducted_count", "abducted_released",
                                          "abducted_escaped", "abducted_killed"]):
            total    = int(df.at[idx, "abducted_count"])
            subtotal = (int(df.at[idx, "abducted_released"]) +
                        int(df.at[idx, "abducted_escaped"])  +
                        int(df.at[idx, "abducted_killed"]))
            if subtotal > total > 0:
                _add_flag(df, idx, "ABDUCTION_SUBTOTAL_EXCEEDS_TOTAL")
                subtotal_issues += 1

        # --- Rule 3: high fatality anomaly ---
        if "fatalities" in df.columns:
            fat = int(df.at[idx, "fatalities"])
            if fat > FATALITY_ANOMALY_THRESHOLD:
                _add_flag(df, idx, "HIGH_FATALITY_COUNT")
                high_fatality += 1

        # --- Rule 4: suspicious zero casualties ---
        if "category_code" in df.columns:
            cat = str(df.at[idx, "category_code"]).upper()
            if cat in _SUSPICIOUS_ZERO_CATEGORIES:
                fat = int(df.at[idx, "fatalities"])   if "fatalities"    in df.columns else 0
                inj = int(df.at[idx, "injured"])      if "injured"       in df.columns else 0
                abd = int(df.at[idx, "abducted_count"])if "abducted_count"in df.columns else 0
                if fat == 0 and inj == 0 and abd == 0:
                    _add_flag(df, idx, "ZERO_CASUALTY_SUSPICIOUS")
                    zero_suspicious += 1

    result.records_changed = parse_errors + negative_fixed
    result.log_change(f"Casualty parse errors fixed: {parse_errors}")
    result.log_change(f"Negative values fixed: {negative_fixed}")
    result.log_change(f"Abduction subtotal issues flagged: {subtotal_issues}")
    result.log_change(f"High fatality counts flagged: {high_fatality}")
    result.log_change(f"Suspicious zero-casualty records: {zero_suspicious}")

    log.info(
        "casualty_pass: %d parse errors, %d negatives, %d subtotal issues, "
        "%d high-fatality, %d zero-suspicious",
        parse_errors, negative_fixed, subtotal_issues, high_fatality, zero_suspicious,
    )
    return df, result


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
