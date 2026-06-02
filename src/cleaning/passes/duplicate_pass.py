# src/cleaning/passes/duplicate_pass.py
"""
Duplicate detection and removal cleaning pass.

Two-level strategy (DataFrame-only — no DB round-trip):

  Level 1 — External ID deduplication:
    If external_id is present, keep the first occurrence per external_id.
    Subsequent rows with the same external_id are marked as duplicates.

  Level 2 — Fingerprint deduplication:
    SHA-256( incident_date | round(lat,4) | round(lon,4) | category_code )
    Rows with matching fingerprints are marked as duplicates.

Duplicate rows are NOT dropped by default — they are flagged with
dq_flags += "DUPLICATE" and a new column `dq_is_duplicate` is set True.
The caller (CleaningPipeline) decides whether to drop them.

This matches the ingestion pipeline's deduplicator logic so that
batch-cleaned files produce the same deduplication results as
live ingestion.
"""

from __future__ import annotations

import hashlib

import pandas as pd

from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.duplicate")


def _fingerprint(row: pd.Series) -> str:
    lat_r = round(float(row["latitude"]),  4) if pd.notna(row.get("latitude"))  else "null"
    lon_r = round(float(row["longitude"]), 4) if pd.notna(row.get("longitude")) else "null"
    cat   = str(row.get("category_code", "")) or "null"
    dt    = str(row.get("incident_date",  "")) or "null"
    raw   = f"{dt}|{lat_r}|{lon_r}|{cat}"
    return hashlib.sha256(raw.encode()).hexdigest()


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="duplicate_detection", records_in=len(df))
    df = df.copy()

    if "dq_flags" not in df.columns:
        df["dq_flags"] = ""
    if "dq_is_duplicate" not in df.columns:
        df["dq_is_duplicate"] = False

    dup_ext_id    = 0
    dup_fingerprint = 0

    # --- Level 1: external_id deduplication ---
    if "external_id" in df.columns:
        ext_ids_seen: set[str] = set()
        for idx in df.index:
            eid = df.at[idx, "external_id"]
            if pd.isna(eid) or not str(eid).strip():
                continue
            eid_str = str(eid).strip()
            if eid_str in ext_ids_seen:
                df.at[idx, "dq_is_duplicate"] = True
                _add_flag(df, idx, "DUPLICATE")
                dup_ext_id += 1
            else:
                ext_ids_seen.add(eid_str)

    # --- Level 2: fingerprint deduplication (only on non-duplicate rows) ---
    fps_seen: set[str] = set()
    for idx in df.index:
        if df.at[idx, "dq_is_duplicate"]:
            continue  # already marked
        try:
            fp = _fingerprint(df.loc[idx])
        except Exception:
            continue
        if fp in fps_seen:
            df.at[idx, "dq_is_duplicate"] = True
            _add_flag(df, idx, "DUPLICATE")
            dup_fingerprint += 1
        else:
            fps_seen.add(fp)

    total_dups = dup_ext_id + dup_fingerprint
    result.records_changed = total_dups
    result.log_change(f"Duplicates by external_id: {dup_ext_id}")
    result.log_change(f"Duplicates by fingerprint: {dup_fingerprint}")
    result.log_change(f"Total duplicates flagged: {total_dups}")

    log.info(
        "duplicate_pass: %d ext_id dups, %d fingerprint dups (%d total)",
        dup_ext_id, dup_fingerprint, total_dups,
    )
    return df, result


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
