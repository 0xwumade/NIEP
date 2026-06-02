# src/cleaning/passes/category_pass.py
"""
Incident category classification cleaning pass.

Applies classify_category() to rows where category_code is missing,
empty, or not in VALID_CATEGORY_CODES.  Uses description as fallback.

Flags added to dq_flags:
  CATEGORY_RECLASSIFIED   — category was changed from raw value
  CATEGORY_UNRESOLVED     — could not classify; left as-is or set to ARMED_CLASH default
"""

from __future__ import annotations

import pandas as pd

from src.ingestion.normalizers.category import classify_category, VALID_CATEGORY_CODES
from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.category")


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="category_classification", records_in=len(df))
    df = df.copy()

    if "dq_flags" not in df.columns:
        df["dq_flags"] = ""

    reclassified = 0
    unresolved   = 0

    for idx in df.index:
        raw_cat = str(df.at[idx, "category_code"]) if pd.notna(df.at[idx, "category_code"]) else ""
        desc    = str(df.at[idx, "description"])   if "description" in df.columns and pd.notna(df.at[idx, "description"]) else ""

        # Already valid — skip
        if raw_cat.upper() in VALID_CATEGORY_CODES:
            continue

        # Attempt classification
        code, sub_type = classify_category(raw_cat or None, description=desc or None)

        if code:
            df.at[idx, "category_code"] = code
            if "sub_type" in df.columns and (not df.at[idx, "sub_type"] or pd.isna(df.at[idx, "sub_type"])):
                df.at[idx, "sub_type"] = sub_type
            _add_flag(df, idx, "CATEGORY_RECLASSIFIED")
            reclassified += 1
        else:
            _add_flag(df, idx, "CATEGORY_UNRESOLVED")
            unresolved += 1

    result.records_changed = reclassified
    result.log_change(f"Categories reclassified: {reclassified}")
    result.log_change(f"Categories unresolved: {unresolved}")

    log.info("category_pass: %d reclassified, %d unresolved", reclassified, unresolved)
    return df, result


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
