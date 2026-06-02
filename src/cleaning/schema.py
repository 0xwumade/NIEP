# src/cleaning/schema.py
"""
Clean dataset column schema and dtype contract.

Defines the canonical column set, dtypes, and nullable rules for the
clean DataFrame produced by CleaningPipeline.  Used by:
  - CleaningPipeline  (enforces schema on output)
  - CleanDataExporter (validates before writing)
  - Tests             (schema fixture)

Column naming convention: snake_case, all lowercase.
All columns that map to ncip.incidents DB columns use the same names.
Additional cleaning-layer columns are prefixed with `dq_` (data quality).
"""

from __future__ import annotations

import pandas as pd

# ---------------------------------------------------------------------------
# Canonical column definitions
# (name, pandas dtype, nullable)
# ---------------------------------------------------------------------------
CLEAN_SCHEMA: list[tuple[str, str, bool]] = [
    # --- Identity ---
    ("incident_id",             "object",   True),   # UUID string; None for new records
    ("external_id",             "object",   True),

    # --- Temporal ---
    ("incident_date",           "object",   False),  # date stored as string YYYY-MM-DD
    ("incident_year",           "Int16",    False),
    ("incident_month",          "Int8",     False),
    ("date_precision",          "category", False),  # DAY|WEEK|MONTH|YEAR|UNKNOWN

    # --- Classification ---
    ("category_code",           "category", False),
    ("sub_type",                "object",   True),
    ("conflict_phase",          "category", False),

    # --- Spatial ---
    ("state_name",              "category", False),
    ("lga_name",                "object",   False),
    ("geopolitical_zone",       "category", True),
    ("place_name",              "object",   True),
    ("latitude",                "float64",  False),
    ("longitude",               "float64",  False),
    ("location_precision",      "category", False),

    # --- Casualties ---
    ("fatalities",              "Int16",    False),
    ("injured",                 "Int16",    False),
    ("abducted_count",          "Int16",    False),
    ("abducted_released",       "Int16",    False),
    ("abducted_escaped",        "Int16",    False),
    ("abducted_killed",         "Int16",    False),

    # --- Actors ---
    ("actor_canonical_codes",   "object",   True),   # pipe-separated string
    ("actor_codes_raw",         "object",   True),   # original raw actor strings

    # --- Source ---
    ("source_code",             "category", False),
    ("source_reliability",      "Int8",     False),
    ("source_url",              "object",   True),

    # --- Narrative ---
    ("description",             "object",   True),
    ("notes",                   "object",   True),

    # --- Data quality (cleaning layer) ---
    ("dq_score",                "Int16",    False),  # 0–100
    ("dq_grade",                "category", False),  # A/B/C/D/F
    ("dq_flags",                "object",   True),   # pipe-separated anomaly flags
    ("dq_is_early_period",      "boolean",  False),
    ("dq_data_quality_note",    "object",   True),
    ("dq_is_anomaly",           "boolean",  False),
    ("dq_anomaly_types",        "object",   True),   # pipe-separated anomaly type codes
]

# Fast lookup: name → (dtype, nullable)
SCHEMA_MAP: dict[str, tuple[str, bool]] = {
    col: (dtype, nullable) for col, dtype, nullable in CLEAN_SCHEMA
}

REQUIRED_COLUMNS: list[str] = [
    col for col, _, nullable in CLEAN_SCHEMA if not nullable
]

ALL_COLUMNS: list[str] = [col for col, _, _ in CLEAN_SCHEMA]


def enforce_schema(df: pd.DataFrame) -> pd.DataFrame:
    """
    Enforce the clean schema on a DataFrame.

    - Adds missing columns with appropriate null/default values.
    - Casts columns to their declared dtypes where possible.
    - Does NOT drop extra columns (preserves source-specific fields).

    Returns the schema-enforced DataFrame.
    """
    for col, dtype, nullable in CLEAN_SCHEMA:
        if col not in df.columns:
            if dtype == "boolean":
                df[col] = False
            elif dtype in ("Int8", "Int16", "Int32", "Int64"):
                df[col] = pd.array([0] * len(df), dtype=dtype)
            else:
                df[col] = None

        # Cast to declared dtype (best-effort)
        try:
            if dtype == "category":
                df[col] = df[col].astype("category")
            elif dtype in ("Int8", "Int16", "Int32", "Int64"):
                df[col] = pd.to_numeric(df[col], errors="coerce").astype(dtype)
            elif dtype == "float64":
                df[col] = pd.to_numeric(df[col], errors="coerce")
            elif dtype == "boolean":
                df[col] = df[col].fillna(False).astype("boolean")
        except Exception:
            pass  # leave as-is if cast fails; downstream validation will catch it

    return df
