# src/dashboard/state.py
"""
Shared session state and cached data loaders.

All expensive data fetches are wrapped in @st.cache_data so they run
once per session (or once per TTL) and are shared across pages.

The AnalyticsEngine and GISDataLoader are instantiated once and stored
in st.session_state to avoid re-creating DB connections on every rerender.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
DATE_MIN = date(2009, 7, 26)
DATE_MAX = date.today()

ALL_CATEGORIES = [
    "BOKO_HARAM", "ISWAP", "KIDNAPPING", "SCHOOL_ABDUCTION",
    "BANDITRY", "HIGHWAY_ATTACK", "CIVILIAN_ATTACK",
    "ARMED_CLASH", "INFRASTRUCTURE",
]

ALL_STATES = [
    "Abia","Adamawa","Akwa Ibom","Anambra","Bauchi","Bayelsa","Benue",
    "Borno","Cross River","Delta","Ebonyi","Edo","Ekiti","Enugu","FCT",
    "Gombe","Imo","Jigawa","Kaduna","Kano","Katsina","Kebbi","Kogi",
    "Kwara","Lagos","Nasarawa","Niger","Ogun","Ondo","Osun","Oyo",
    "Plateau","Rivers","Sokoto","Taraba","Yobe","Zamfara",
]

PHASE_ORDER = [
    "EMERGENCE","ESCALATION","PEAK","FRAGMENTATION",
    "ISWAP_DOMINANCE","JAS_COLLAPSE","BANDITRY_SURGE","MULTI_FRONT",
]

PHASE_DATE_RANGES = {
    "EMERGENCE":        ("2009-07-26", "2011-12-31"),
    "ESCALATION":       ("2012-01-01", "2013-12-31"),
    "PEAK":             ("2014-01-01", "2015-05-31"),
    "FRAGMENTATION":    ("2015-06-01", "2016-08-01"),
    "ISWAP_DOMINANCE":  ("2016-08-02", "2021-05-31"),
    "JAS_COLLAPSE":     ("2021-06-01", "2022-12-31"),
    "BANDITRY_SURGE":   ("2020-01-01", "2022-12-31"),
    "MULTI_FRONT":      ("2023-01-01", DATE_MAX.isoformat()),
}

# ---------------------------------------------------------------------------
# Engine singleton
# ---------------------------------------------------------------------------

def get_analytics_engine():
    """Return a cached AnalyticsEngine instance."""
    if "analytics_engine" not in st.session_state:
        try:
            from src.analytics import AnalyticsEngine
            st.session_state["analytics_engine"] = AnalyticsEngine(use_cache=True)
            st.session_state["engine_error"] = None
        except Exception as exc:
            st.session_state["analytics_engine"] = None
            st.session_state["engine_error"] = str(exc)
    return st.session_state["analytics_engine"]


def get_gis_loader():
    """Return a cached GISDataLoader instance."""
    if "gis_loader" not in st.session_state:
        try:
            from src.gis import GISDataLoader
            st.session_state["gis_loader"] = GISDataLoader()
        except Exception as exc:
            st.session_state["gis_loader"] = None
    return st.session_state["gis_loader"]


# ---------------------------------------------------------------------------
# Cached data fetchers (TTL = 1 hour)
# ---------------------------------------------------------------------------

@st.cache_data(ttl=3600, show_spinner=False)
def fetch_attacks_per_year(date_from: str, date_to: str,
                            categories: Optional[list], states: Optional[list]) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.attacks_per_year(date_from, date_to, categories or None, states or None)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_phase_comparison(date_from: str, date_to: str,
                            categories: Optional[list]) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.phase_comparison(date_from, date_to, categories or None)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_terrorism_vs_banditry(date_from: str, date_to: str,
                                 states: Optional[list]) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.terrorism_vs_banditry(date_from, date_to, states or None, freq="Y")


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_kidnapping_trends(date_from: str, date_to: str,
                             states: Optional[list]) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.kidnapping_trends(date_from, date_to, states or None, freq="Y")


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_actor_timelines(date_from: str, date_to: str,
                           actor_codes: Optional[list]) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.actor_timelines(date_from, date_to, actor_codes or None, freq="Y")


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_regional_spread(date_from: str, date_to: str,
                           categories: Optional[list]) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.regional_spread(date_from, date_to, categories or None, group_by="state")


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_hotspot_ranking(date_from: str, date_to: str,
                           categories: Optional[list], top_n: int = 20) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.hotspot_ranking(date_from, date_to, categories or None, top_n=top_n)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_casualty_trends(date_from: str, date_to: str,
                           categories: Optional[list], states: Optional[list]) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.casualty_trends(date_from, date_to, categories or None, states or None, freq="Y")


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_category_breakdown(date_from: str, date_to: str) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.category_breakdown(date_from, date_to)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_school_abduction(date_from: str, date_to: str) -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.school_abduction_detail(date_from, date_to)


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_data_coverage() -> pd.DataFrame:
    engine = get_analytics_engine()
    if engine is None:
        return pd.DataFrame()
    return engine.data_coverage()
