# src/dashboard/sidebar.py
"""
Sidebar filter panel — shared across all dashboard pages.

Returns a FilterState dataclass consumed by every page component.
All filter widgets are rendered here so the sidebar is consistent
regardless of which page is active.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional

import streamlit as st

from src.dashboard.state import (
    ALL_CATEGORIES, ALL_STATES, PHASE_ORDER, PHASE_DATE_RANGES,
    DATE_MIN, DATE_MAX,
)
from src.dashboard.theme import PHASE_COLOURS


@dataclass
class FilterState:
    date_from:      str
    date_to:        str
    categories:     list[str]
    states:         list[str]
    phases:         list[str]
    dark_mode:      bool = True
    freq:           str  = "Y"


def render_sidebar() -> FilterState:
    """
    Render the sidebar filter panel and return the current FilterState.
    Called once at the top of app.py before page routing.
    """
    with st.sidebar:
        # ── Logo / title ──────────────────────────────────────────────
        st.markdown(
            """
            <div style="text-align:center;padding:12px 0 8px 0;">
                <div style="font-size:22px;font-weight:800;color:#DC143C;
                            letter-spacing:1px;">🛡 NCIP</div>
                <div style="font-size:11px;color:#8B949E;margin-top:2px;">
                    Nigeria Conflict Intelligence Platform
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.divider()

        # ── Dark mode toggle ──────────────────────────────────────────
        dark_mode = st.toggle("Dark mode", value=True, key="dark_mode_toggle")

        st.divider()

        # ── Date range ────────────────────────────────────────────────
        st.markdown("**📅 Date Range**")
        col1, col2 = st.columns(2)
        with col1:
            date_from = st.date_input(
                "From", value=DATE_MIN, min_value=DATE_MIN, max_value=DATE_MAX,
                key="filter_date_from", label_visibility="collapsed",
            )
        with col2:
            date_to = st.date_input(
                "To", value=DATE_MAX, min_value=DATE_MIN, max_value=DATE_MAX,
                key="filter_date_to", label_visibility="collapsed",
            )

        # Quick phase presets
        st.markdown("<small>Quick phase presets:</small>", unsafe_allow_html=True)
        preset_cols = st.columns(2)
        for i, phase in enumerate(["PEAK", "BANDITRY_SURGE", "ISWAP_DOMINANCE", "MULTI_FRONT"]):
            col = preset_cols[i % 2]
            with col:
                if st.button(
                    phase.replace("_", " ").title(),
                    key=f"preset_{phase}",
                    use_container_width=True,
                ):
                    pf, pt = PHASE_DATE_RANGES[phase]
                    st.session_state["filter_date_from"] = date.fromisoformat(pf)
                    st.session_state["filter_date_to"]   = date.fromisoformat(pt)
                    st.rerun()

        st.divider()

        # ── Category filter ───────────────────────────────────────────
        st.markdown("**🏷 Incident Categories**")
        select_all_cats = st.checkbox("All categories", value=True, key="all_cats")
        if select_all_cats:
            categories = ALL_CATEGORIES
        else:
            categories = st.multiselect(
                "Select categories",
                options=ALL_CATEGORIES,
                default=ALL_CATEGORIES[:3],
                key="filter_categories",
                label_visibility="collapsed",
            )

        st.divider()

        # ── State filter ──────────────────────────────────────────────
        st.markdown("**📍 States**")
        select_all_states = st.checkbox("All states", value=True, key="all_states")
        if select_all_states:
            states = ALL_STATES
        else:
            states = st.multiselect(
                "Select states",
                options=ALL_STATES,
                default=["Borno", "Zamfara", "Katsina"],
                key="filter_states",
                label_visibility="collapsed",
            )

        st.divider()

        # ── Phase filter ──────────────────────────────────────────────
        st.markdown("**⚡ Conflict Phases**")
        select_all_phases = st.checkbox("All phases", value=True, key="all_phases")
        if select_all_phases:
            phases = PHASE_ORDER
        else:
            phases = st.multiselect(
                "Select phases",
                options=PHASE_ORDER,
                default=PHASE_ORDER,
                key="filter_phases",
                label_visibility="collapsed",
                format_func=lambda p: p.replace("_", " ").title(),
            )

        st.divider()

        # ── Frequency ─────────────────────────────────────────────────
        freq = st.selectbox(
            "Chart frequency",
            options=["Y", "Q", "M"],
            format_func=lambda f: {"Y": "Annual", "Q": "Quarterly", "M": "Monthly"}[f],
            key="filter_freq",
        )

        st.divider()

        # ── Data provenance disclaimer ────────────────────────────────
        st.markdown(
            """
            <div class="disclaimer">
                ⚠️ Risk scores are historical analytics metrics,
                not predictive forecasts. Data coverage varies by
                source and time period. Early-period (2009–2012)
                records may be incomplete.
            </div>
            """,
            unsafe_allow_html=True,
        )

    return FilterState(
        date_from  = date_from.isoformat(),
        date_to    = date_to.isoformat(),
        categories = categories,
        states     = states,
        phases     = phases,
        dark_mode  = dark_mode,
        freq       = freq,
    )
