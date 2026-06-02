# src/cleaning/quality.py
"""
Data Quality Scoring System.

Assigns each record a quality score from 0 to 100 and a letter grade.

Scoring dimensions (weights sum to 100):

  Dimension              Weight  What is measured
  ─────────────────────  ──────  ──────────────────────────────────────────
  Spatial completeness     25    Coordinates present + precision level
  Temporal completeness    20    Date present + precision (DAY > MONTH > YEAR)
  Category confidence      15    Category resolved + not reclassified
  Actor attribution        10    At least one canonical actor resolved
  Casualty completeness    10    At least one casualty field > 0 (or ARMED_CLASH)
  Source reliability       15    source_reliability score (1–5 → 0–15)
  Description quality       5    Description present and non-trivial (>20 chars)

Deductions (applied after dimension scoring):
  -5   UNRESOLVED_STATE
  -5   CATEGORY_UNRESOLVED
  -5   COORDINATE_MISSING
  -3   AMBIGUOUS_ACTOR_ATTRIBUTION
  -3   EARLY_PERIOD_RECORD (already penalised in reliability; small extra deduction)
  -2   ZERO_CASUALTY_SUSPICIOUS
  -2   ABDUCTION_SUBTOTAL_EXCEEDS_TOTAL
  -10  DUPLICATE (if not dropped)

Grade thresholds:
  A  90–100
  B  75–89
  C  55–74
  D  35–54
  F  0–34
"""

from __future__ import annotations

import pandas as pd

from src.cleaning.cleaning_logger import get_logger

log = get_logger("quality_scorer")

# ---------------------------------------------------------------------------
# Dimension weights
# ---------------------------------------------------------------------------
_W_SPATIAL      = 25
_W_TEMPORAL     = 20
_W_CATEGORY     = 15
_W_ACTOR        = 10
_W_CASUALTY     = 10
_W_RELIABILITY  = 15
_W_DESCRIPTION  =  5

# ---------------------------------------------------------------------------
# Flag deductions
# ---------------------------------------------------------------------------
_FLAG_DEDUCTIONS: dict[str, int] = {
    "UNRESOLVED_STATE":                 5,
    "CATEGORY_UNRESOLVED":              5,
    "COORDINATE_MISSING":               5,
    "AMBIGUOUS_ACTOR_ATTRIBUTION":      3,
    "EARLY_PERIOD_RECORD":              3,
    "ZERO_CASUALTY_SUSPICIOUS":         2,
    "ABDUCTION_SUBTOTAL_EXCEEDS_TOTAL": 2,
    "DUPLICATE":                        10,
    "COORDINATE_OUTSIDE_BBOX":          4,
    "NEGATIVE_CASUALTY_COUNT":          2,
    "CASUALTY_PARSE_ERROR":             3,
    "HIGH_FATALITY_COUNT":              1,   # anomaly, not necessarily bad data
}

# ---------------------------------------------------------------------------
# Grade thresholds
# ---------------------------------------------------------------------------
def _grade(score: int) -> str:
    if score >= 90: return "A"
    if score >= 75: return "B"
    if score >= 55: return "C"
    if score >= 35: return "D"
    return "F"


class DataQualityScorer:
    """
    Scores each row in a DataFrame and adds dq_score and dq_grade columns.

    Usage:
        scorer = DataQualityScorer()
        df = scorer.score(df)
    """

    def score(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Add dq_score (0–100) and dq_grade (A–F) columns to df.
        Returns the modified DataFrame.
        """
        df = df.copy()
        scores = []
        grades = []

        for idx in df.index:
            row   = df.loc[idx]
            s     = self._score_row(row)
            scores.append(s)
            grades.append(_grade(s))

        df["dq_score"] = pd.array(scores, dtype="Int16")
        df["dq_grade"] = pd.Categorical(grades, categories=["A","B","C","D","F"])

        log.info(
            "Quality scoring complete: mean=%.1f, min=%d, max=%d, A=%d, B=%d, C=%d, D=%d, F=%d",
            df["dq_score"].mean(),
            df["dq_score"].min(),
            df["dq_score"].max(),
            (df["dq_grade"] == "A").sum(),
            (df["dq_grade"] == "B").sum(),
            (df["dq_grade"] == "C").sum(),
            (df["dq_grade"] == "D").sum(),
            (df["dq_grade"] == "F").sum(),
        )
        return df

    def _score_row(self, row: pd.Series) -> int:
        score = 0

        # --- Spatial completeness (25 pts) ---
        lat = row.get("latitude")
        lon = row.get("longitude")
        precision = str(row.get("location_precision", "UNKNOWN"))
        if pd.notna(lat) and pd.notna(lon):
            if precision == "EXACT":
                score += _W_SPATIAL          # 25
            elif precision == "APPROXIMATE":
                score += int(_W_SPATIAL * 0.8)  # 20
            elif precision == "LGA_CENTROID":
                score += int(_W_SPATIAL * 0.6)  # 15
            elif precision == "STATE_CENTROID":
                score += int(_W_SPATIAL * 0.3)  # 7
            else:
                score += int(_W_SPATIAL * 0.1)  # 2

        # --- Temporal completeness (20 pts) ---
        dt = row.get("incident_date")
        dp = str(row.get("date_precision", "UNKNOWN"))
        if pd.notna(dt) and str(dt).strip():
            if dp == "DAY":
                score += _W_TEMPORAL          # 20
            elif dp == "WEEK":
                score += int(_W_TEMPORAL * 0.8)  # 16
            elif dp == "MONTH":
                score += int(_W_TEMPORAL * 0.6)  # 12
            elif dp == "YEAR":
                score += int(_W_TEMPORAL * 0.3)  # 6
            else:
                score += int(_W_TEMPORAL * 0.2)  # 4

        # --- Category confidence (15 pts) ---
        cat = str(row.get("category_code", ""))
        flags_str = str(row.get("dq_flags", ""))
        flags = set(f for f in flags_str.split("|") if f)
        if cat and cat not in ("", "nan", "None"):
            if "CATEGORY_RECLASSIFIED" not in flags:
                score += _W_CATEGORY          # 15 — original category was valid
            else:
                score += int(_W_CATEGORY * 0.7)  # 10 — reclassified but resolved

        # --- Actor attribution (10 pts) ---
        actors = str(row.get("actor_canonical_codes", ""))
        if actors and actors not in ("", "nan", "None"):
            actor_list = [a for a in actors.split("|") if a and a != "UNKNOWN_ACTOR"]
            if actor_list:
                score += _W_ACTOR             # 10 — at least one known actor
            else:
                score += int(_W_ACTOR * 0.3)  # 3 — only UNKNOWN_ACTOR

        # --- Casualty completeness (10 pts) ---
        fat = _safe_int(row.get("fatalities"))
        inj = _safe_int(row.get("injured"))
        abd = _safe_int(row.get("abducted_count"))
        cat_upper = cat.upper()
        if fat > 0 or inj > 0 or abd > 0:
            score += _W_CASUALTY              # 10
        elif cat_upper in ("ARMED_CLASH", "INFRASTRUCTURE"):
            score += int(_W_CASUALTY * 0.7)   # 7 — zero casualties plausible
        else:
            score += int(_W_CASUALTY * 0.2)   # 2 — suspicious zero

        # --- Source reliability (15 pts) ---
        rel = _safe_int(row.get("source_reliability"), default=1)
        # Map 1–5 → 0–15 (linear)
        score += int((rel - 1) / 4 * _W_RELIABILITY)

        # --- Description quality (5 pts) ---
        desc = str(row.get("description", ""))
        if desc and desc not in ("nan", "None", "") and len(desc) > 20:
            score += _W_DESCRIPTION           # 5
        elif desc and len(desc) > 5:
            score += int(_W_DESCRIPTION * 0.4)  # 2

        # --- Flag deductions ---
        for flag, deduction in _FLAG_DEDUCTIONS.items():
            if flag in flags:
                score -= deduction

        return max(0, min(100, score))


def _safe_int(val, default: int = 0) -> int:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return default
    try:
        return int(float(str(val)))
    except (ValueError, TypeError):
        return default
