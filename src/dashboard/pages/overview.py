# src/dashboard/pages/overview.py
"""
Overview page — KPI summary cards + annual incident timeline.

Sections:
  1. KPI row: total incidents, total fatalities, total abducted, active states
  2. Annual incident bar chart with phase colour bands
  3. Category breakdown stacked bar (% share per year)
  4. Data coverage table
"""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from src.dashboard.state import (
    fetch_attacks_per_year, fetch_category_breakdown, fetch_data_coverage,
)
from src.dashboard.theme import CATEGORY_COLOURS, PHASE_COLOURS
from src.dashboard.sidebar import FilterState
from src.ingestion.normalizers.conflict_phase import get_phase_description

# Phase bands for chart annotation
_PHASE_BANDS = [
    ("EMERGENCE",       2009, 2011),
    ("ESCALATION",      2012, 2013),
    ("PEAK",            2014, 2015),
    ("FRAGMENTATION",   2015, 2016),
    ("ISWAP_DOMINANCE", 2016, 2021),
    ("JAS_COLLAPSE",    2021, 2022),
    ("MULTI_FRONT",     2023, 2026),
]


def render(filters: FilterState) -> None:
    st.markdown('<div class="section-header">📊 Platform Overview</div>',
                unsafe_allow_html=True)

    template = "plotly_dark" if filters.dark_mode else "plotly_white"

    # ── Data fetch ────────────────────────────────────────────────────
    with st.spinner("Loading overview data…"):
        df_year = fetch_attacks_per_year(
            filters.date_from, filters.date_to,
            filters.categories, filters.states,
        )
        df_cat  = fetch_category_breakdown(filters.date_from, filters.date_to)
        df_cov  = fetch_data_coverage()

    # ── KPI cards ─────────────────────────────────────────────────────
    if not df_year.empty:
        total_inc = int(df_year["incidents"].sum())
        total_fat = int(df_year["fatalities"].sum())
        total_abd = int(df_year["abducted_count"].sum())
        peak_year = int(df_year.loc[df_year["incidents"].idxmax(), "year"])
        peak_inc  = int(df_year["incidents"].max())

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total Incidents",  f"{total_inc:,}")
        c2.metric("Total Fatalities", f"{total_fat:,}")
        c3.metric("Total Abducted",   f"{total_abd:,}")
        c4.metric("Peak Year",        f"{peak_year}",
                  delta=f"{peak_inc:,} incidents", delta_color="inverse")
    else:
        st.info("No data for selected filters.")
        return

    st.divider()

    # ── Annual incident timeline ───────────────────────────────────────
    st.markdown('<div class="section-header">📈 Annual Incident Timeline (2009–2026)</div>',
                unsafe_allow_html=True)

    fig = go.Figure()

    # Phase background bands
    for phase, yr_start, yr_end in _PHASE_BANDS:
        colour = PHASE_COLOURS.get(phase, "#333")
        fig.add_vrect(
            x0=yr_start - 0.5, x1=yr_end + 0.5,
            fillcolor=colour, opacity=0.08,
            layer="below", line_width=0,
            annotation_text=phase.replace("_", " ").title(),
            annotation_position="top left",
            annotation_font_size=9,
            annotation_font_color=colour,
        )

    # Incident bars
    fig.add_trace(go.Bar(
        x=df_year["year"], y=df_year["incidents"],
        name="Incidents",
        marker_color="#DC143C",
        opacity=0.85,
        hovertemplate="<b>%{x}</b><br>Incidents: %{y:,}<extra></extra>",
    ))

    # Fatality line
    fig.add_trace(go.Scatter(
        x=df_year["year"], y=df_year["fatalities"],
        name="Fatalities",
        mode="lines+markers",
        line=dict(color="#FF8C00", width=2),
        marker=dict(size=5),
        yaxis="y2",
        hovertemplate="<b>%{x}</b><br>Fatalities: %{y:,}<extra></extra>",
    ))

    fig.update_layout(
        template=template,
        height=380,
        margin=dict(l=0, r=0, t=30, b=0),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        yaxis=dict(title="Incidents", showgrid=True, gridcolor="#30363D"),
        yaxis2=dict(title="Fatalities", overlaying="y", side="right",
                    showgrid=False),
        xaxis=dict(title="Year", dtick=1, tickangle=-45),
        bargap=0.15,
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── Category breakdown stacked bar ────────────────────────────────
    if not df_cat.empty:
        st.markdown('<div class="section-header">🏷 Category Share by Year</div>',
                    unsafe_allow_html=True)

        pivot = df_cat.pivot_table(
            index="year", columns="category_code",
            values="pct_of_year_total", aggfunc="sum", fill_value=0,
        ).reset_index()

        fig2 = go.Figure()
        for cat in [c for c in df_cat["category_code"].unique() if c in CATEGORY_COLOURS]:
            if cat not in pivot.columns:
                continue
            fig2.add_trace(go.Bar(
                x=pivot["year"], y=pivot[cat],
                name=cat.replace("_", " ").title(),
                marker_color=CATEGORY_COLOURS[cat],
                hovertemplate=f"<b>%{{x}}</b><br>{cat}: %{{y:.1f}}%<extra></extra>",
            ))

        fig2.update_layout(
            template=template,
            barmode="stack",
            height=320,
            margin=dict(l=0, r=0, t=10, b=0),
            yaxis=dict(title="% of Year Total", range=[0, 100]),
            xaxis=dict(title="Year", dtick=1, tickangle=-45),
            legend=dict(orientation="h", yanchor="bottom", y=1.02,
                        xanchor="right", x=1, font=dict(size=10)),
            hovermode="x unified",
        )
        st.plotly_chart(fig2, use_container_width=True)

    # ── Data coverage ─────────────────────────────────────────────────
    if not df_cov.empty:
        st.markdown('<div class="section-header">📋 Data Sources</div>',
                    unsafe_allow_html=True)
        st.dataframe(
            df_cov[["source_name", "records", "date_min", "date_max", "avg_reliability"]]
            .rename(columns={
                "source_name":      "Source",
                "records":          "Records",
                "date_min":         "From",
                "date_max":         "To",
                "avg_reliability":  "Avg Reliability (1–5)",
            }),
            use_container_width=True,
            hide_index=True,
        )
