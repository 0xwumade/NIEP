# src/analytics/engine.py
"""
AnalyticsEngine — main entry point for all NCIP analytics queries.

Every public method:
  1. Checks the cache (CacheManager.get)
  2. On miss: runs the SQL query via the ncip_analytics role
  3. Post-processes the raw result with Pandas
  4. Stores the result in cache
  5. Returns a clean DataFrame

All methods accept common filter parameters:
  date_from     : str  "YYYY-MM-DD"  (default: "2009-07-26")
  date_to       : str  "YYYY-MM-DD"  (default: today)
  category_codes: list[str] | None   (default: all categories)
  states        : list[str] | None   (default: all states)

Frequency parameter (freq) follows Pandas offset aliases:
  "Y" = annual, "Q" = quarterly, "M" = monthly, "W" = weekly
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.storage.db import get_engine
from src.analytics.cache   import CacheManager
from src.analytics.queries import (
    Q_ATTACKS_PER_YEAR,
    Q_ATTACKS_PER_MONTH,
    Q_PHASE_COMPARISON,
    Q_KIDNAPPING_TRENDS,
    Q_TERRORISM_VS_BANDITRY,
    Q_ACTOR_TIMELINES,
    Q_REGIONAL_SPREAD_STATE,
    Q_REGIONAL_SPREAD_LGA,
    Q_CASUALTY_TRENDS,
    Q_HOTSPOT_RANKING,
    Q_CATEGORY_BREAKDOWN_YEAR,
    Q_SCHOOL_ABDUCTION_DETAIL,
    Q_ZONE_COMPARISON,
    Q_DATA_COVERAGE,
)
from src.analytics.analytics_logger import get_logger
from src.ingestion.normalizers.conflict_phase import (
    VALID_PHASES, get_phase_description
)

log = get_logger("engine")

_DEFAULT_DATE_FROM = "2009-07-26"
_DEFAULT_DATE_TO   = date.today().isoformat()


class AnalyticsEngine:
    """
    Central analytics engine for the NCIP platform.

    Uses the ncip_analytics database role (read-only on incidents,
    read-write on analytics_cache).
    """

    def __init__(
        self,
        engine:           Optional[Engine] = None,
        cache_ttl_hours:  Optional[int]    = 24,
        use_cache:        bool             = True,
    ) -> None:
        self._engine    = engine or get_engine(role="analytics")
        self._cache     = CacheManager(self._engine, default_ttl_hours=cache_ttl_hours)
        self._use_cache = use_cache

    # ------------------------------------------------------------------
    # 1. Attacks per year
    # ------------------------------------------------------------------

    def attacks_per_year(
        self,
        date_from:      str            = _DEFAULT_DATE_FROM,
        date_to:        str            = _DEFAULT_DATE_TO,
        category_codes: Optional[list] = None,
        states:         Optional[list] = None,
    ) -> pd.DataFrame:
        """
        Annual incident counts with fatalities, injured, and abducted.

        Returns DataFrame with columns:
            year | incidents | fatalities | injured | abducted_count

        Insight potential:
            - Identify peak years (2014–2015 Boko Haram peak)
            - Measure post-MNJTF decline (2015–2016)
            - Track banditry surge (2020–2022)
            - Compare pre/post ISWAP split (2016)
        """
        params = self._base_params(date_from, date_to, category_codes, states)
        key    = self._cache.make_key("attacks_per_year", params)

        df = self._cached_query(key, Q_ATTACKS_PER_YEAR, params)
        if df.empty:
            return df
        df = _ensure_year_range(df, date_from, date_to)
        if df.empty or "year" not in df.columns:
            return df
        df["year"] = df["year"].astype(int)
        df = df.sort_values("year").reset_index(drop=True)

        # Add year-over-year change columns
        for col in ("incidents", "fatalities", "abducted_count"):
            if col in df.columns:
                df[f"{col}_yoy_pct"] = df[col].pct_change().mul(100).round(1)

        log.info("attacks_per_year: %d years returned", len(df))
        return df

    # ------------------------------------------------------------------
    # 2. Monthly time-series (resampled to any Pandas frequency)
    # ------------------------------------------------------------------

    def monthly_timeseries(
        self,
        date_from:      str            = _DEFAULT_DATE_FROM,
        date_to:        str            = _DEFAULT_DATE_TO,
        category_codes: Optional[list] = None,
        states:         Optional[list] = None,
        freq:           str            = "M",
    ) -> pd.DataFrame:
        """
        Incident counts resampled to the requested frequency.

        Returns DataFrame with columns:
            period | category_code | category_group
            | incidents | fatalities | injured | abducted_count

        Insight potential:
            - Monthly seasonality patterns
            - Ramadan-period attack spikes
            - Dry-season vs wet-season banditry cycles
        """
        params = self._base_params(date_from, date_to, category_codes, states)
        key    = self._cache.make_key(f"monthly_timeseries_{freq}", params)

        df = self._cached_query(key, Q_ATTACKS_PER_MONTH, params)
        if df.empty:
            return df

        df["period"] = pd.to_datetime(
            df["year"].astype(str) + "-" + df["month"].astype(str).str.zfill(2) + "-01"
        ).dt.to_period(freq)

        # Resample: sum numeric columns per period + category
        numeric_cols = ["incidents", "fatalities", "injured", "abducted_count"]
        df = (
            df.groupby(["period", "category_code", "category_group"])[numeric_cols]
            .sum()
            .reset_index()
        )
        df = df.sort_values(["period", "category_code"]).reset_index(drop=True)
        log.info("monthly_timeseries(%s): %d rows", freq, len(df))
        return df

    # ------------------------------------------------------------------
    # 3. Phase-based comparison
    # ------------------------------------------------------------------

    def phase_comparison(
        self,
        date_from:      str            = _DEFAULT_DATE_FROM,
        date_to:        str            = _DEFAULT_DATE_TO,
        category_codes: Optional[list] = None,
        metrics:        Optional[list] = None,
    ) -> pd.DataFrame:
        """
        Aggregate metrics grouped by conflict phase.

        Returns DataFrame with columns:
            conflict_phase | phase_description | incidents | fatalities
            | injured | abducted_count | unique_states | unique_lgas
            | avg_source_reliability | incidents_per_month

        Insight potential:
            - PEAK phase (2014–2015) had highest fatalities per incident
            - BANDITRY_SURGE shows highest abduction counts
            - ISWAP_DOMINANCE shows geographic spread to Lake Chad Basin
            - EMERGENCE phase data is sparse (reliability caveat)
        """
        params = self._base_params(date_from, date_to, category_codes, None)
        key    = self._cache.make_key("phase_comparison", params)

        df = self._cached_query(key, Q_PHASE_COMPARISON, params)
        if df.empty:
            return df

        # Add phase descriptions
        df["phase_description"] = df["conflict_phase"].map(get_phase_description)

        # Add incidents per month (approximate: phase duration in months)
        phase_durations = {
            "EMERGENCE":       29,   # Jul 2009 – Dec 2011
            "ESCALATION":      24,   # Jan 2012 – Dec 2013
            "PEAK":            17,   # Jan 2014 – May 2015
            "FRAGMENTATION":   14,   # Jun 2015 – Aug 2016
            "ISWAP_DOMINANCE": 57,   # Aug 2016 – May 2021
            "JAS_COLLAPSE":    18,   # Jun 2021 – Dec 2022
            "BANDITRY_SURGE":  36,   # Jan 2020 – Dec 2022 (overlapping)
            "MULTI_FRONT":     None, # ongoing
        }
        df["phase_duration_months"] = df["conflict_phase"].map(phase_durations)
        df["incidents_per_month"] = (
            df["incidents"] / df["phase_duration_months"].replace(0, None)
        ).round(1)

        # Enforce phase order
        phase_order = list(VALID_PHASES)
        ordered = ["EMERGENCE","ESCALATION","PEAK","FRAGMENTATION",
                   "ISWAP_DOMINANCE","JAS_COLLAPSE","BANDITRY_SURGE","MULTI_FRONT"]
        df["_sort"] = df["conflict_phase"].map(
            {p: i for i, p in enumerate(ordered)}
        ).fillna(99)
        df = df.sort_values("_sort").drop(columns=["_sort"]).reset_index(drop=True)

        log.info("phase_comparison: %d phases returned", len(df))
        return df

    # ------------------------------------------------------------------
    # 4. Kidnapping trends
    # ------------------------------------------------------------------

    def kidnapping_trends(
        self,
        date_from:  str            = _DEFAULT_DATE_FROM,
        date_to:    str            = _DEFAULT_DATE_TO,
        states:     Optional[list] = None,
        freq:       str            = "Y",
    ) -> pd.DataFrame:
        """
        Kidnapping and school abduction trends over time.

        Returns DataFrame with columns:
            period | state_name | geopolitical_zone | incidents
            | abducted_count | abducted_released | abducted_escaped
            | abducted_killed | fatalities | still_missing (computed)

        Insight potential:
            - Chibok abduction spike (April 2014)
            - Kankara/Kagara/Tegina school abductions (2020–2021)
            - North-West vs North-East abduction geography shift
            - Release/escape/death outcomes over time
        """
        params = self._base_params(date_from, date_to, None, states)
        key    = self._cache.make_key(f"kidnapping_trends_{freq}", params)

        df = self._cached_query(key, Q_KIDNAPPING_TRENDS, params)
        if df.empty:
            return df

        df["period"] = pd.to_datetime(
            df["year"].astype(str) + "-" + df["month"].astype(str).str.zfill(2) + "-01"
        ).dt.to_period(freq)

        numeric_cols = ["incidents","abducted_count","abducted_released",
                        "abducted_escaped","abducted_killed","fatalities"]
        df = (
            df.groupby(["period","state_name","geopolitical_zone"])[numeric_cols]
            .sum()
            .reset_index()
        )
        df["still_missing"] = (
            df["abducted_count"]
            - df["abducted_released"]
            - df["abducted_escaped"]
            - df["abducted_killed"]
        ).clip(lower=0)

        df = df.sort_values(["period","abducted_count"], ascending=[True, False])
        log.info("kidnapping_trends(%s): %d rows", freq, len(df))
        return df

    # ------------------------------------------------------------------
    # 5. Terrorism vs banditry evolution
    # ------------------------------------------------------------------

    def terrorism_vs_banditry(
        self,
        date_from:  str            = _DEFAULT_DATE_FROM,
        date_to:    str            = _DEFAULT_DATE_TO,
        states:     Optional[list] = None,
        freq:       str            = "Y",
    ) -> pd.DataFrame:
        """
        Annual evolution of terrorism vs banditry vs other macro-groups.

        Returns DataFrame with columns:
            period | macro_group | incidents | fatalities
            | abducted_count | avg_reliability | share_pct

        Insight potential:
            - Terrorism dominated 2009–2019 (North-East)
            - Banditry surpassed terrorism in incident count from 2020
            - Kidnapping as a standalone economy emerged post-2016
            - Infrastructure attacks correlate with oil price cycles
        """
        params = self._base_params(date_from, date_to, None, states)
        key    = self._cache.make_key(f"terrorism_vs_banditry_{freq}", params)

        df = self._cached_query(key, Q_TERRORISM_VS_BANDITRY, params)
        if df.empty:
            return df

        df["period"] = pd.to_datetime(df["year"].astype(str) + "-01-01").dt.to_period(freq)

        numeric_cols = ["incidents","fatalities","abducted_count"]
        df = (
            df.groupby(["period","macro_group"])
            .agg({**{c: "sum" for c in numeric_cols}, "avg_reliability": "mean"})
            .reset_index()
        )

        # Add share percentage per period
        period_totals = df.groupby("period")["incidents"].transform("sum")
        df["share_pct"] = (df["incidents"] / period_totals.replace(0, None) * 100).round(1)

        df = df.sort_values(["period","incidents"], ascending=[True, False])
        log.info("terrorism_vs_banditry(%s): %d rows", freq, len(df))
        return df

    # ------------------------------------------------------------------
    # 6. Actor activity timelines
    # ------------------------------------------------------------------

    def actor_timelines(
        self,
        date_from:   str            = _DEFAULT_DATE_FROM,
        date_to:     str            = _DEFAULT_DATE_TO,
        actor_codes: Optional[list] = None,
        states:      Optional[list] = None,
        freq:        str            = "Y",
    ) -> pd.DataFrame:
        """
        Activity timeline per actor (incidents, fatalities, abductions).

        Returns DataFrame with columns:
            period | actor_code | actor_name | actor_type
            | incidents | fatalities | abducted_count | active_months

        Insight potential:
            - Boko Haram peak activity 2014–2015
            - ISWAP emergence post-2016 split
            - CJTF activity correlates with army offensives
            - Bandit group activity surge 2019–2022
            - Actor dormancy periods (counter-insurgency effectiveness)
        """
        params = {
            **self._base_params(date_from, date_to, None, states),
            "actor_codes": actor_codes,
        }
        key = self._cache.make_key(f"actor_timelines_{freq}", params)

        df = self._cached_query(key, Q_ACTOR_TIMELINES, params)
        if df.empty:
            return df

        df["period"] = pd.to_datetime(
            df["year"].astype(str) + "-" + df["month"].astype(str).str.zfill(2) + "-01"
        ).dt.to_period(freq)

        numeric_cols = ["incidents","fatalities","abducted_count"]
        df = (
            df.groupby(["period","actor_code","actor_name","actor_type"])[numeric_cols]
            .sum()
            .reset_index()
        )

        # Add active months count (months with at least 1 incident per period)
        monthly_active = (
            self._cached_query(
                self._cache.make_key("actor_timelines_M", params),
                Q_ACTOR_TIMELINES,
                params,
            )
            .groupby(["actor_code"])
            .size()
            .reset_index(name="active_months")
        )
        df = df.merge(monthly_active, on="actor_code", how="left")

        df = df.sort_values(["period","incidents"], ascending=[True, False])
        log.info("actor_timelines(%s): %d rows", freq, len(df))
        return df

    # ------------------------------------------------------------------
    # 7. Regional spread analysis
    # ------------------------------------------------------------------

    def regional_spread(
        self,
        date_from:      str            = _DEFAULT_DATE_FROM,
        date_to:        str            = _DEFAULT_DATE_TO,
        category_codes: Optional[list] = None,
        group_by:       str            = "state",   # "state" | "lga" | "zone"
        top_n:          int            = 37,
    ) -> pd.DataFrame:
        """
        Geographic distribution of incidents.

        group_by="state"  → all 37 states + FCT ranked by incidents
        group_by="lga"    → top N LGAs with density (incidents/km²)
        group_by="zone"   → 6 geopolitical zones over time

        Returns DataFrame varies by group_by — see Q_REGIONAL_SPREAD_* queries.

        Insight potential:
            - Borno dominates North-East incident counts
            - Zamfara/Katsina lead North-West banditry
            - Geographic spread from North-East to North-West (2018–2020)
            - Southern states show infrastructure attack concentration
        """
        params = {
            **self._base_params(date_from, date_to, category_codes, None),
            "top_n": top_n,
        }

        if group_by == "lga":
            key = self._cache.make_key(f"regional_spread_lga_{top_n}", params)
            df  = self._cached_query(key, Q_REGIONAL_SPREAD_LGA, params)
        elif group_by == "zone":
            key = self._cache.make_key("zone_comparison", params)
            df  = self._cached_query(key, Q_ZONE_COMPARISON, params)
        else:
            key = self._cache.make_key("regional_spread_state", params)
            df  = self._cached_query(key, Q_REGIONAL_SPREAD_STATE, params)

        log.info("regional_spread(%s): %d rows", group_by, len(df))
        return df

    # ------------------------------------------------------------------
    # 8. Fatality and abduction trends
    # ------------------------------------------------------------------

    def casualty_trends(
        self,
        date_from:      str            = _DEFAULT_DATE_FROM,
        date_to:        str            = _DEFAULT_DATE_TO,
        category_codes: Optional[list] = None,
        states:         Optional[list] = None,
        freq:           str            = "Y",
    ) -> pd.DataFrame:
        """
        Fatality, injury, and abduction trends over time by category.

        Returns DataFrame with columns:
            period | category_code | category_group | fatalities
            | injured | abducted_count | case_fatality_rate
            | fatalities_rolling_3 | abducted_rolling_3

        Insight potential:
            - Case fatality rate highest during PEAK phase (2014–2015)
            - Abduction counts spike in BANDITRY_SURGE (2020–2022)
            - Infrastructure attacks show low fatality but high economic cost
            - Rolling averages smooth out reporting gaps in early years
        """
        params = self._base_params(date_from, date_to, category_codes, states)
        key    = self._cache.make_key(f"casualty_trends_{freq}", params)

        df = self._cached_query(key, Q_CASUALTY_TRENDS, params)
        if df.empty:
            return df

        df["period"] = pd.to_datetime(
            df["year"].astype(str) + "-" + df["month"].astype(str).str.zfill(2) + "-01"
        ).dt.to_period(freq)

        numeric_cols = ["fatalities","injured","abducted_count"]
        df = (
            df.groupby(["period","category_code","category_group"])
            .agg({**{c: "sum" for c in numeric_cols}, "case_fatality_rate": "mean"})
            .reset_index()
        )

        # Rolling 3-period averages (per category)
        df = df.sort_values(["category_code","period"])
        for col in ("fatalities","abducted_count"):
            df[f"{col}_rolling_3"] = (
                df.groupby("category_code")[col]
                .transform(lambda x: x.rolling(3, min_periods=1).mean().round(1))
            )

        df = df.sort_values(["period","fatalities"], ascending=[True, False])
        log.info("casualty_trends(%s): %d rows", freq, len(df))
        return df

    # ------------------------------------------------------------------
    # 9. Hotspot ranking
    # ------------------------------------------------------------------

    def hotspot_ranking(
        self,
        date_from:        str            = _DEFAULT_DATE_FROM,
        date_to:          str            = _DEFAULT_DATE_TO,
        category_codes:   Optional[list] = None,
        top_n:            int            = 20,
        half_life_days:   int            = 180,
        fatality_weight:  float          = 2.0,
        abduction_weight: float          = 1.5,
    ) -> pd.DataFrame:
        """
        Top N LGAs ranked by a composite risk score.

        Risk score = (incidents * 1.0) + (fatalities * fatality_weight)
                   + (abducted * abduction_weight)
        Recency score = exp(-days_since_last / half_life_days) * 100

        Returns DataFrame with columns:
            lga_name | state_name | geopolitical_zone | incidents
            | fatalities | abducted_count | days_since_last
            | recency_score | raw_risk_score | composite_risk_score

        Insight potential:
            - Identifies current high-risk LGAs for resource allocation
            - Recency score distinguishes historically high vs currently active
            - Composite score balances frequency, severity, and recency
        """
        params = {
            **self._base_params(date_from, date_to, category_codes, None),
            "top_n":            top_n,
            "half_life_days":   half_life_days,
            "fatality_weight":  fatality_weight,
            "abduction_weight": abduction_weight,
        }
        key = self._cache.make_key(f"hotspot_ranking_{top_n}", params)

        df = self._cached_query(key, Q_HOTSPOT_RANKING, params)
        if df.empty:
            return df

        # Composite risk = raw_risk * recency_score / 100
        df["composite_risk_score"] = (
            df["raw_risk_score"] * df["recency_score"] / 100
        ).round(2)

        df = df.sort_values("composite_risk_score", ascending=False).reset_index(drop=True)
        df.index = df.index + 1  # 1-based rank
        df.index.name = "rank"

        log.info("hotspot_ranking: top %d LGAs returned", len(df))
        return df

    # ------------------------------------------------------------------
    # 10. Category breakdown by year
    # ------------------------------------------------------------------

    def category_breakdown(
        self,
        date_from:  str = _DEFAULT_DATE_FROM,
        date_to:    str = _DEFAULT_DATE_TO,
    ) -> pd.DataFrame:
        """
        Incident count per category per year with percentage share.

        Returns DataFrame with columns:
            year | category_code | category_name | category_group
            | incidents | fatalities | abducted_count | pct_of_year_total

        Insight potential:
            - BOKO_HARAM dominated 2009–2015; ISWAP took over 2016+
            - BANDITRY share grew from <5% (2015) to >40% (2021)
            - SCHOOL_ABDUCTION spikes in 2014 (Chibok) and 2020–2021
        """
        params = self._base_params(date_from, date_to, None, None)
        key    = self._cache.make_key("category_breakdown", params)
        df     = self._cached_query(key, Q_CATEGORY_BREAKDOWN_YEAR, params)
        log.info("category_breakdown: %d rows", len(df))
        return df

    # ------------------------------------------------------------------
    # 11. School abduction deep dive
    # ------------------------------------------------------------------

    def school_abduction_detail(
        self,
        date_from: str = _DEFAULT_DATE_FROM,
        date_to:   str = _DEFAULT_DATE_TO,
    ) -> pd.DataFrame:
        """
        Detailed school abduction analysis with outcome tracking.

        Returns DataFrame with columns:
            year | month | state_name | incidents | abducted_count
            | abducted_released | abducted_escaped | abducted_killed
            | still_missing

        Insight potential:
            - Chibok (276 abducted, 2014): most still missing
            - Kankara (344 abducted, 2020): most released within days
            - Outcome rates differ by actor (ISWAP vs bandits)
        """
        params = self._base_params(date_from, date_to, None, None)
        key    = self._cache.make_key("school_abduction_detail", params)
        df     = self._cached_query(key, Q_SCHOOL_ABDUCTION_DETAIL, params)
        log.info("school_abduction_detail: %d rows", len(df))
        return df

    # ------------------------------------------------------------------
    # 12. Data coverage summary
    # ------------------------------------------------------------------

    def data_coverage(self) -> pd.DataFrame:
        """
        Source-level data coverage summary for provenance reporting.

        Returns DataFrame with columns:
            source_code | source_name | records | date_min | date_max
            | avg_reliability
        """
        key = self._cache.make_key("data_coverage", {})
        df  = self._cached_query(key, Q_DATA_COVERAGE, {})
        log.info("data_coverage: %d sources", len(df))
        return df

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _base_params(
        self,
        date_from:      str,
        date_to:        str,
        category_codes: Optional[list],
        states:         Optional[list],
    ) -> dict:
        return {
            "date_from":      date_from or _DEFAULT_DATE_FROM,
            "date_to":        date_to   or _DEFAULT_DATE_TO,
            "category_codes": category_codes,
            "states":         states,
        }

    def _cached_query(self, key: str, sql: str, params: dict) -> pd.DataFrame:
        """Check cache, run query on miss, store result."""
        if self._use_cache:
            cached = self._cache.get(key)
            if cached is not None:
                return cached

        df = self._run_query(sql, params)

        if self._use_cache and not df.empty:
            self._cache.store(key, df, filter_params=params)

        return df

    def _run_query(self, sql: str, params: dict) -> pd.DataFrame:
        """Execute a parameterised SQL query and return a DataFrame."""
        # Convert list params to PostgreSQL arrays
        bound = {}
        for k, v in params.items():
            if isinstance(v, list):
                bound[k] = v if v else None
            else:
                bound[k] = v

        try:
            with self._engine.connect() as conn:
                result = conn.execute(text(sql), bound)
                rows   = result.fetchall()
                cols   = list(result.keys())
            df = pd.DataFrame(rows, columns=cols)
            log.debug("Query returned %d rows", len(df))
            return df
        except Exception as exc:
            log.error("Query failed: %s", exc, exc_info=True)
            return pd.DataFrame()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ensure_year_range(df: pd.DataFrame, date_from: str, date_to: str) -> pd.DataFrame:
    """Fill missing years with zeros so time-series have no gaps."""
    if df.empty or "year" not in df.columns:
        return df
    year_min = int(date_from[:4])
    year_max = int(date_to[:4])
    all_years = pd.DataFrame({"year": range(year_min, year_max + 1)})
    df = all_years.merge(df, on="year", how="left")
    numeric_cols = df.select_dtypes(include="number").columns.difference(["year"])
    df[numeric_cols] = df[numeric_cols].fillna(0)
    return df
