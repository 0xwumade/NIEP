# src/cleaning/anomaly.py
"""
Anomaly Detection Engine for the NCIP cleaning system.

Detects statistical and logical anomalies in the cleaned incident dataset.
Anomalies are flagged — NOT removed.  Analysts decide what to do with them.

Anomaly types:

  Statistical anomalies (computed across the full dataset):
    FATALITY_SPIKE        — monthly fatality count > mean + 3*std for that state
    INCIDENT_SURGE        — monthly incident count > mean + 3*std for that state
    ABDUCTION_SPIKE       — abducted_count > 99th percentile for the category
    CASUALTY_RATIO_HIGH   — fatalities / (fatalities + injured) > 0.9 (implausible)

  Logical anomalies (per-record rule checks):
    DATE_BEFORE_INSURGENCY — incident_date < 2009-07-26
    FUTURE_DATE            — incident_date > today
    COORD_PRECISION_MISMATCH — location_precision=EXACT but coords are round numbers
                               (e.g. 12.0000, 13.0000 — likely a centroid, not GPS)
    ACTOR_CATEGORY_MISMATCH — ISWAP actor on a BANDITRY record (or similar)
    SCHOOL_ABDUCTION_NO_ABDUCTED — category=SCHOOL_ABDUCTION but abducted_count=0
    INFRASTRUCTURE_NO_DESCRIPTION — category=INFRASTRUCTURE but description is empty
    DUPLICATE_DATE_LOCATION — same date + location + category appears 3+ times
                               (possible data entry error or over-reporting)

Results are written to:
  dq_is_anomaly    (bool)
  dq_anomaly_types (pipe-separated anomaly type codes)
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from src.cleaning.cleaning_logger import get_logger

log = get_logger("anomaly_detector")

_TODAY = date.today()
_INSURGENCY_START = date(2009, 7, 26)

# Actor → expected category groups (for mismatch detection)
_ACTOR_CATEGORY_RULES: dict[str, set[str]] = {
    "ISWAP":          {"BOKO_HARAM", "ISWAP", "ARMED_CLASH", "CIVILIAN_ATTACK",
                       "INFRASTRUCTURE", "KIDNAPPING", "SCHOOL_ABDUCTION"},
    "BOKO_HARAM_JAS": {"BOKO_HARAM", "ARMED_CLASH", "CIVILIAN_ATTACK",
                       "INFRASTRUCTURE", "KIDNAPPING", "SCHOOL_ABDUCTION"},
    "BANDITS_NW":     {"BANDITRY", "HIGHWAY_ATTACK", "KIDNAPPING",
                       "SCHOOL_ABDUCTION", "CIVILIAN_ATTACK"},
    "NIGERIAN_ARMY":  {"ARMED_CLASH"},
    "CJTF":           {"ARMED_CLASH"},
}


class AnomalyDetector:
    """
    Detects statistical and logical anomalies in a cleaned DataFrame.

    Usage:
        detector = AnomalyDetector()
        df = detector.detect(df)
    """

    def detect(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Run all anomaly detection passes.
        Adds/updates dq_is_anomaly and dq_anomaly_types columns.
        Returns the modified DataFrame.
        """
        df = df.copy()

        if "dq_is_anomaly"    not in df.columns: df["dq_is_anomaly"]    = False
        if "dq_anomaly_types" not in df.columns: df["dq_anomaly_types"] = ""

        # Statistical passes (require full-dataset context)
        df = self._detect_fatality_spikes(df)
        df = self._detect_incident_surges(df)
        df = self._detect_abduction_spikes(df)
        df = self._detect_casualty_ratio(df)

        # Logical passes (per-record)
        df = self._detect_logical_anomalies(df)

        # Duplicate date+location+category clustering
        df = self._detect_duplicate_clusters(df)

        total_anomalies = df["dq_is_anomaly"].sum()
        log.info("Anomaly detection complete: %d anomalies flagged", total_anomalies)
        return df

    # ------------------------------------------------------------------
    # Statistical anomaly detection
    # ------------------------------------------------------------------

    def _detect_fatality_spikes(self, df: pd.DataFrame) -> pd.DataFrame:
        """Flag monthly fatality counts > mean + 3*std per state."""
        if "fatalities" not in df.columns or "state_name" not in df.columns:
            return df
        df = df.copy()
        df["_ym"] = pd.to_datetime(df["incident_date"], errors="coerce").dt.to_period("M")
        monthly = (
            df.groupby(["state_name", "_ym"])["fatalities"]
            .sum()
            .reset_index(name="monthly_fat")
        )
        stats = monthly.groupby("state_name")["monthly_fat"].agg(["mean", "std"]).reset_index()
        stats["threshold"] = stats["mean"] + 3 * stats["std"].fillna(0)
        merged = monthly.merge(stats[["state_name", "threshold"]], on="state_name", how="left")
        spike_keys = set(
            zip(
                merged.loc[merged["monthly_fat"] > merged["threshold"], "state_name"],
                merged.loc[merged["monthly_fat"] > merged["threshold"], "_ym"],
            )
        )
        for idx in df.index:
            key = (df.at[idx, "state_name"], df.at[idx, "_ym"])
            if key in spike_keys:
                _add_anomaly(df, idx, "FATALITY_SPIKE")
        df.drop(columns=["_ym"], inplace=True)
        return df

    def _detect_incident_surges(self, df: pd.DataFrame) -> pd.DataFrame:
        """Flag monthly incident counts > mean + 3*std per state."""
        if "state_name" not in df.columns:
            return df
        df = df.copy()
        df["_ym"] = pd.to_datetime(df["incident_date"], errors="coerce").dt.to_period("M")
        monthly = df.groupby(["state_name", "_ym"]).size().reset_index(name="count")
        stats = monthly.groupby("state_name")["count"].agg(["mean", "std"]).reset_index()
        stats["threshold"] = stats["mean"] + 3 * stats["std"].fillna(0)
        merged = monthly.merge(stats[["state_name", "threshold"]], on="state_name", how="left")
        surge_keys = set(
            zip(
                merged.loc[merged["count"] > merged["threshold"], "state_name"],
                merged.loc[merged["count"] > merged["threshold"], "_ym"],
            )
        )
        for idx in df.index:
            key = (df.at[idx, "state_name"], df.at[idx, "_ym"])
            if key in surge_keys:
                _add_anomaly(df, idx, "INCIDENT_SURGE")
        df.drop(columns=["_ym"], inplace=True)
        return df

    def _detect_abduction_spikes(self, df: pd.DataFrame) -> pd.DataFrame:
        """Flag abducted_count > 99th percentile per category."""
        if "abducted_count" not in df.columns or "category_code" not in df.columns:
            return df
        df = df.copy()
        df["_abd"] = pd.to_numeric(df["abducted_count"], errors="coerce").fillna(0)
        p99 = df.groupby("category_code")["_abd"].quantile(0.99)
        for idx in df.index:
            cat = df.at[idx, "category_code"]
            val = df.at[idx, "_abd"]
            threshold = p99.get(cat, float("inf"))
            if val > threshold and val > 0:
                _add_anomaly(df, idx, "ABDUCTION_SPIKE")
        df.drop(columns=["_abd"], inplace=True)
        return df

    def _detect_casualty_ratio(self, df: pd.DataFrame) -> pd.DataFrame:
        """Flag records where fatalities / (fatalities + injured) > 0.9."""
        if "fatalities" not in df.columns or "injured" not in df.columns:
            return df
        df = df.copy()
        fat = pd.to_numeric(df["fatalities"], errors="coerce").fillna(0)
        inj = pd.to_numeric(df["injured"],    errors="coerce").fillna(0)
        total = fat + inj
        ratio = fat / total.replace(0, np.nan)
        high_ratio_idx = df.index[ratio > 0.9]
        for idx in high_ratio_idx:
            if fat[idx] > 5:  # only flag if meaningful casualty count
                _add_anomaly(df, idx, "CASUALTY_RATIO_HIGH")
        return df

    # ------------------------------------------------------------------
    # Logical anomaly detection
    # ------------------------------------------------------------------

    def _detect_logical_anomalies(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        for idx in df.index:
            row = df.loc[idx]

            # DATE_BEFORE_INSURGENCY / FUTURE_DATE
            raw_date = row.get("incident_date")
            if pd.notna(raw_date):
                try:
                    inc_date = pd.to_datetime(raw_date).date()
                    if inc_date < _INSURGENCY_START:
                        _add_anomaly(df, idx, "DATE_BEFORE_INSURGENCY")
                    if inc_date > _TODAY:
                        _add_anomaly(df, idx, "FUTURE_DATE")
                except Exception:
                    pass

            # COORD_PRECISION_MISMATCH
            lat = row.get("latitude")
            lon = row.get("longitude")
            precision = str(row.get("location_precision", ""))
            if (precision == "EXACT" and pd.notna(lat) and pd.notna(lon)):
                if _is_round_coord(float(lat)) and _is_round_coord(float(lon)):
                    _add_anomaly(df, idx, "COORD_PRECISION_MISMATCH")

            # ACTOR_CATEGORY_MISMATCH
            actors_str = str(row.get("actor_canonical_codes", ""))
            cat = str(row.get("category_code", "")).upper()
            if actors_str and cat:
                for actor in actors_str.split("|"):
                    allowed = _ACTOR_CATEGORY_RULES.get(actor.strip())
                    if allowed and cat not in allowed:
                        _add_anomaly(df, idx, "ACTOR_CATEGORY_MISMATCH")
                        break

            # SCHOOL_ABDUCTION_NO_ABDUCTED
            if cat == "SCHOOL_ABDUCTION":
                abd = _safe_int(row.get("abducted_count"))
                if abd == 0:
                    _add_anomaly(df, idx, "SCHOOL_ABDUCTION_NO_ABDUCTED")

            # INFRASTRUCTURE_NO_DESCRIPTION
            if cat == "INFRASTRUCTURE":
                desc = str(row.get("description", ""))
                if not desc or desc in ("nan", "None", ""):
                    _add_anomaly(df, idx, "INFRASTRUCTURE_NO_DESCRIPTION")

        return df

    def _detect_duplicate_clusters(self, df: pd.DataFrame) -> pd.DataFrame:
        """Flag records where same date+state+category appears 3+ times."""
        if not all(c in df.columns for c in ["incident_date", "state_name", "category_code"]):
            return df
        df = df.copy()
        cluster_counts = df.groupby(
            ["incident_date", "state_name", "category_code"]
        ).transform("count").iloc[:, 0]
        for idx in df.index:
            if cluster_counts[idx] >= 3:
                _add_anomaly(df, idx, "DUPLICATE_DATE_LOCATION")
        return df


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _add_anomaly(df: pd.DataFrame, idx, anomaly_type: str) -> None:
    df.at[idx, "dq_is_anomaly"] = True
    existing = str(df.at[idx, "dq_anomaly_types"]) if pd.notna(df.at[idx, "dq_anomaly_types"]) else ""
    types = set(t for t in existing.split("|") if t)
    types.add(anomaly_type)
    df.at[idx, "dq_anomaly_types"] = "|".join(sorted(types))


def _is_round_coord(val: float) -> bool:
    """Return True if coordinate has suspiciously few decimal places (≤ 2)."""
    return round(val, 2) == val


def _safe_int(val, default: int = 0) -> int:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return default
    try:
        return int(float(str(val)))
    except (ValueError, TypeError):
        return default
