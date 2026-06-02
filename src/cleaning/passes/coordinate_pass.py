# src/cleaning/passes/coordinate_pass.py
"""
Coordinate validation and geocoding cleaning pass.

Validation rules:
  1. latitude must be numeric and in [3.0, 14.0]  (Nigeria bbox)
  2. longitude must be numeric and in [2.5, 15.0]
  3. If coordinates are invalid/missing → attempt geocoding from LGA centroid
  4. If geocoding fails → attempt state centroid
  5. If all fail → flag COORDINATE_MISSING (record kept, not dropped)

Precision tracking:
  - Valid GPS coords → EXACT
  - LGA centroid fallback → LGA_CENTROID
  - State centroid fallback → STATE_CENTROID
  - Still missing → UNKNOWN

Flags added to dq_flags:
  COORDINATE_OUTSIDE_BBOX   — coords present but outside Nigeria
  COORDINATE_GEOCODED_LGA   — snapped to LGA centroid
  COORDINATE_GEOCODED_STATE — snapped to state centroid
  COORDINATE_MISSING        — no coordinates available after all fallbacks
"""

from __future__ import annotations

import pandas as pd

from src.ingestion.normalizers.geocoder import (
    resolve_coordinates, is_within_nigeria, LAT_MIN, LAT_MAX, LON_MIN, LON_MAX
)
from src.cleaning.cleaning_logger import get_logger
from ._base import PassResult

log = get_logger("pass.coordinate")


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, PassResult]:
    result = PassResult(pass_name="coordinate_validation", records_in=len(df))
    df = df.copy()

    if "dq_flags" not in df.columns:
        df["dq_flags"] = ""
    if "location_precision" not in df.columns:
        df["location_precision"] = "UNKNOWN"

    valid_count    = 0
    geocoded_lga   = 0
    geocoded_state = 0
    outside_bbox   = 0
    missing        = 0

    for idx in df.index:
        lat = _to_float(df.at[idx, "latitude"]  if "latitude"  in df.columns else None)
        lon = _to_float(df.at[idx, "longitude"] if "longitude" in df.columns else None)
        state = str(df.at[idx, "state_name"]) if "state_name" in df.columns and pd.notna(df.at[idx, "state_name"]) else None
        lga   = str(df.at[idx, "lga_name"])   if "lga_name"   in df.columns and pd.notna(df.at[idx, "lga_name"])   else None

        # Check if existing coords are outside bbox
        if lat is not None and lon is not None:
            if not is_within_nigeria(lat, lon):
                _add_flag(df, idx, "COORDINATE_OUTSIDE_BBOX")
                outside_bbox += 1
                lat, lon = None, None  # force geocoding

        # Attempt resolution
        resolved = resolve_coordinates(lat, lon, state, lga)

        if resolved is None:
            _add_flag(df, idx, "COORDINATE_MISSING")
            df.at[idx, "location_precision"] = "UNKNOWN"
            missing += 1
            continue

        r_lat, r_lon, precision = resolved

        df.at[idx, "latitude"]           = r_lat
        df.at[idx, "longitude"]          = r_lon
        df.at[idx, "location_precision"] = precision

        if precision == "EXACT":
            valid_count += 1
        elif precision == "LGA_CENTROID":
            _add_flag(df, idx, "COORDINATE_GEOCODED_LGA")
            geocoded_lga += 1
        elif precision == "STATE_CENTROID":
            _add_flag(df, idx, "COORDINATE_GEOCODED_STATE")
            geocoded_state += 1

    result.records_changed = geocoded_lga + geocoded_state + outside_bbox
    result.log_change(f"Valid exact coordinates: {valid_count}")
    result.log_change(f"Outside bbox (reset): {outside_bbox}")
    result.log_change(f"Geocoded to LGA centroid: {geocoded_lga}")
    result.log_change(f"Geocoded to state centroid: {geocoded_state}")
    result.log_change(f"Coordinate missing after all fallbacks: {missing}")

    log.info(
        "coordinate_pass: %d valid, %d outside, %d lga-geocoded, %d state-geocoded, %d missing",
        valid_count, outside_bbox, geocoded_lga, geocoded_state, missing,
    )
    return df, result


def _to_float(val) -> float | None:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _add_flag(df: pd.DataFrame, idx, flag: str) -> None:
    existing = str(df.at[idx, "dq_flags"]) if pd.notna(df.at[idx, "dq_flags"]) else ""
    flags = set(f for f in existing.split("|") if f)
    flags.add(flag)
    df.at[idx, "dq_flags"] = "|".join(sorted(flags))
