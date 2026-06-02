# src/analytics/risk.py
"""
LGA-level historical Risk Score computation.

The Risk Score is a non-predictive, auditable metric that combines:
  - Incident frequency (count)
  - Recency (exponential decay over time)
  - Category severity weight (configurable per category)

Formula:
    risk_score(LGA) = Σ_i [ severity_weight(category_i)
                            * exp(-days_since_incident_i / half_life) ]

Where:
  - severity_weight is loaded from ncip.incident_categories.severity_weight
  - half_life defaults to 180 days (configurable)
  - The sum is over all non-duplicate incidents in the LGA

This is explicitly NOT a predictive model.  It is a historical
analytics metric that reflects past incident patterns.

The score is computed in Python (not SQL) to allow full auditability
and to avoid complex SQL window functions.  For large datasets, the
SQL hotspot query (Q_HOTSPOT_RANKING) provides a faster approximation.

Output columns:
    lga_name | state_name | geopolitical_zone | incidents | fatalities
    | abducted_count | risk_score | recency_score | frequency_score
    | severity_score | last_incident_date | rank
"""

from __future__ import annotations

import math
from datetime import date
from typing import Optional

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.storage.db import get_engine
from src.analytics.analytics_logger import get_logger

log = get_logger("risk_scorer")

_DEFAULT_HALF_LIFE = 180   # days
_TODAY = date.today()


class RiskScorer:
    """
    Computes LGA-level historical risk scores.

    Usage:
        scorer = RiskScorer()
        df = scorer.compute(date_from="2020-01-01")
    """

    def __init__(
        self,
        engine:         Optional[Engine] = None,
        half_life_days: int              = _DEFAULT_HALF_LIFE,
    ) -> None:
        self._engine        = engine or get_engine(role="analytics")
        self._half_life     = half_life_days
        self._severity_map: dict[str, float] = {}

    def compute(
        self,
        date_from:      str            = "2009-07-26",
        date_to:        str            = _TODAY.isoformat(),
        category_codes: Optional[list] = None,
        states:         Optional[list] = None,
        top_n:          Optional[int]  = None,
    ) -> pd.DataFrame:
        """
        Compute risk scores for all LGAs.

        Returns DataFrame sorted by risk_score descending, with columns:
            rank | lga_name | state_name | geopolitical_zone
            | incidents | fatalities | abducted_count
            | frequency_score | recency_score | severity_score
            | risk_score | last_incident_date
        """
        self._load_severity_weights()
        raw_df = self._fetch_incidents(date_from, date_to, category_codes, states)

        if raw_df.empty:
            log.warning("No incidents found for risk score computation")
            return pd.DataFrame()

        # Compute per-LGA scores
        results = []
        for (lga, state, zone), group in raw_df.groupby(
            ["lga_name", "state_name", "geopolitical_zone"], dropna=False
        ):
            score_row = self._score_lga(lga, state, zone, group)
            results.append(score_row)

        df = pd.DataFrame(results)
        df = df.sort_values("risk_score", ascending=False).reset_index(drop=True)
        df.index = df.index + 1
        df.index.name = "rank"

        if top_n:
            df = df.head(top_n)

        log.info(
            "Risk scores computed: %d LGAs, half_life=%d days, "
            "max_score=%.2f, mean_score=%.2f",
            len(df), self._half_life,
            df["risk_score"].max() if len(df) else 0,
            df["risk_score"].mean() if len(df) else 0,
        )
        return df

    def get_metadata(self) -> dict:
        """Return the scoring formula metadata for audit purposes."""
        return {
            "formula": (
                "risk_score = Σ [ severity_weight(category) "
                "* exp(-days_since_incident / half_life) ]"
            ),
            "half_life_days":  self._half_life,
            "reference_date":  _TODAY.isoformat(),
            "severity_weights": self._severity_map,
            "note": (
                "This is a historical analytics metric, not a predictive forecast. "
                "It reflects past incident patterns weighted by recency and severity."
            ),
        }

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _score_lga(
        self,
        lga:   str,
        state: str,
        zone:  str,
        group: pd.DataFrame,
    ) -> dict:
        frequency_score = 0.0
        recency_score   = 0.0
        severity_score  = 0.0

        ref_date = _TODAY

        for _, row in group.iterrows():
            try:
                inc_date = pd.to_datetime(row["incident_date"]).date()
            except Exception:
                continue

            days_ago = (ref_date - inc_date).days
            decay    = math.exp(-days_ago / self._half_life)
            severity = self._severity_map.get(str(row.get("category_code", "")), 0.5)

            frequency_score += 1.0
            recency_score   += decay
            severity_score  += severity * decay

        risk_score = severity_score  # primary score

        return {
            "lga_name":           lga,
            "state_name":         state,
            "geopolitical_zone":  zone,
            "incidents":          len(group),
            "fatalities":         int(group["fatalities"].sum()),
            "abducted_count":     int(group["abducted_count"].sum()),
            "frequency_score":    round(frequency_score, 4),
            "recency_score":      round(recency_score, 4),
            "severity_score":     round(severity_score, 4),
            "risk_score":         round(risk_score, 4),
            "last_incident_date": group["incident_date"].max(),
        }

    def _fetch_incidents(
        self,
        date_from:      str,
        date_to:        str,
        category_codes: Optional[list],
        states:         Optional[list],
    ) -> pd.DataFrame:
        sql = text("""
            SELECT
                lga_name, state_name, geopolitical_zone,
                incident_date, category_code,
                fatalities, abducted_count
            FROM ncip.v_incidents_full
            WHERE incident_date BETWEEN :date_from AND :date_to
              AND (:category_codes IS NULL OR category_code = ANY(:category_codes))
              AND (:states IS NULL         OR state_name    = ANY(:states))
        """)
        try:
            with self._engine.connect() as conn:
                result = conn.execute(sql, {
                    "date_from":      date_from,
                    "date_to":        date_to,
                    "category_codes": category_codes,
                    "states":         states,
                })
                rows = result.fetchall()
                cols = list(result.keys())
            return pd.DataFrame(rows, columns=cols)
        except Exception as exc:
            log.error("Failed to fetch incidents for risk scoring: %s", exc)
            return pd.DataFrame()

    def _load_severity_weights(self) -> None:
        if self._severity_map:
            return  # already loaded
        try:
            with self._engine.connect() as conn:
                rows = conn.execute(
                    text("SELECT category_code, severity_weight FROM ncip.incident_categories")
                ).fetchall()
            self._severity_map = {r[0]: float(r[1]) for r in rows}
            log.debug("Severity weights loaded: %s", self._severity_map)
        except Exception as exc:
            log.warning("Could not load severity weights, using defaults: %s", exc)
            # Fallback defaults
            self._severity_map = {
                "BOKO_HARAM":       1.0,
                "ISWAP":            1.0,
                "SCHOOL_ABDUCTION": 0.9,
                "KIDNAPPING":       0.8,
                "CIVILIAN_ATTACK":  0.75,
                "BANDITRY":         0.7,
                "INFRASTRUCTURE":   0.7,
                "HIGHWAY_ATTACK":   0.65,
                "ARMED_CLASH":      0.6,
            }
