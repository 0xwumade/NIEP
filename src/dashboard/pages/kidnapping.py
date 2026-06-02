# src/dashboard/pages/kidnapping.py
"""
Kidnapping & School Abduction page.

Sections:
  1. KPI row — total abducted, still missing, school abductions, top state
  2. Annual abduction trend (bar + line)
  3. Outcome breakdown (released / escaped / killed / missing) stacked bar
  4. School abduction deep-dive table
  5. State-level abduction heatmap (bar chart)
"""

from __future__ import annotations

import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from src.dashboard.state import (
    fetch_kidnapping_trends, fetch_school_abduction,
)
from src.dashboard.theme import PHASE_COLOURS, CATEGORY_COLOURS
from src.dashboard.sidebar import FilterState


def render(filters: FilterState) -> None:
    st.markdown('<div class="section-header">🔴 Kidnapping & School Abduction Analysis</div>',
                unsafe_allow_html=True)

    template = "plotly_dark" if filters.dark_mode else "plotly_white"

    with st.spinner("Loading kidnapping data…"):
        df_k  = fetch_kidnapping_trends(filters.date_from, filters.date_to, filters.states)
        df_sa = fetch_school_abduction(filters.date_from, filters.date_to)

    if df_k.empty:
        st.info("No kidnapping data for selected filters.")
        return

    # ── KPI row ───────────────────────────────────────────────────────
    total_abducted = int(df_k["abducted_count"].sum())
    total_missing  = int(df_k["still_missing"].sum())
    total_inc      = int(df_k["incidents"].sum())
    top_state      = (
        df_k.groupby("state_name")["abducted_count"].sum().idxmax()
        if "state_name" in df_k.columns else "N/A"
    )

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Abducted",   f"{total_abducted:,}")
    c2.metric("Still Missing",    f"{total_missing:,}",
              delta=f"{total_missing/max(total_abducted,1)*100:.1f}% unaccounted",
              delta_color="inverse")
    c3.metric("Kidnapping Incidents", f"{total_inc:,}")
    c4.metric("Highest-Risk State",   top_state)

    st.divider()

    # ── Annual abduction trend ────────────────────────────────────────
    st.markdown('<div class="section-header">Annual Abduction Trend</div>',
                unsafe_allow_html=True)

    df_k["year"] = df_k["period"].astype(str).str[:4].astype(int)
    annual = df_k.groupby("year").agg(
        abducted_count=("abducted_count", "sum"),
        still_missing =("still_missing",  "sum"),
        incidents     =("incidents",      "sum"),
    ).reset_index()

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=annual["year"], y=annual["abducted_count"],
        name="Total Abducted",
        marker_color="#FF8C00",
        opacity=0.85,
        hovertemplate="<b>%{x}</b><br>Abducted: %{y:,}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=annual["year"], y=annual["still_missing"],
        name="Still Missing",
        mode="lines+markers",
        line=dict(color="#DC143C", width=2, dash="dot"),
        marker=dict(size=6),
        hovertemplate="<b>%{x}</b><br>Still Missing: %{y:,}<extra></extra>",
    ))
    fig.update_layout(
        template=template, height=340,
        margin=dict(l=0, r=0, t=10, b=0),
        yaxis=dict(title="Persons"),
        xaxis=dict(title="Year", dtick=1, tickangle=-45),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── Outcome breakdown ─────────────────────────────────────────────
    st.markdown('<div class="section-header">Abduction Outcomes</div>',
                unsafe_allow_html=True)

    outcome_annual = df_k.groupby("year").agg(
        released=("abducted_released", "sum"),
        escaped =("abducted_escaped",  "sum"),
        killed  =("abducted_killed",   "sum"),
        missing =("still_missing",     "sum"),
    ).reset_index()

    fig2 = go.Figure()
    for col, colour, label in [
        ("released", "#2E8B57", "Released"),
        ("escaped",  "#4169E1", "Escaped"),
        ("killed",   "#8B0000", "Killed in captivity"),
        ("missing",  "#DC143C", "Still Missing"),
    ]:
        fig2.add_trace(go.Bar(
            x=outcome_annual["year"], y=outcome_annual[col],
            name=label, marker_color=colour,
            hovertemplate=f"<b>%{{x}}</b><br>{label}: %{{y:,}}<extra></extra>",
        ))

    fig2.update_layout(
        template=template, barmode="stack", height=300,
        margin=dict(l=0, r=0, t=10, b=0),
        yaxis=dict(title="Persons"),
        xaxis=dict(title="Year", dtick=1, tickangle=-45),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    st.plotly_chart(fig2, use_container_width=True)

    # ── State breakdown ───────────────────────────────────────────────
    if "state_name" in df_k.columns:
        st.markdown('<div class="section-header">Abductions by State</div>',
                    unsafe_allow_html=True)
        state_agg = (
            df_k.groupby("state_name")["abducted_count"]
            .sum().sort_values(ascending=True).tail(15)
        )
        fig3 = go.Figure(go.Bar(
            x=state_agg.values, y=state_agg.index,
            orientation="h",
            marker_color="#FF8C00",
            hovertemplate="<b>%{y}</b><br>Abducted: %{x:,}<extra></extra>",
        ))
        fig3.update_layout(
            template=template, height=380,
            margin=dict(l=0, r=0, t=10, b=0),
            xaxis=dict(title="Total Abducted"),
            yaxis=dict(title=""),
        )
        st.plotly_chart(fig3, use_container_width=True)

    # ── School abduction table ────────────────────────────────────────
    if not df_sa.empty:
        st.markdown('<div class="section-header">School Abduction Detail</div>',
                    unsafe_allow_html=True)
        st.dataframe(
            df_sa.rename(columns={
                "year":              "Year",
                "month":             "Month",
                "state_name":        "State",
                "incidents":         "Incidents",
                "abducted_count":    "Abducted",
                "abducted_released": "Released",
                "abducted_escaped":  "Escaped",
                "abducted_killed":   "Killed",
                "still_missing":     "Still Missing",
            }),
            use_container_width=True,
            hide_index=True,
        )

    # ── Disclaimer ────────────────────────────────────────────────────
    st.markdown(
        '<div class="disclaimer">⚠️ Abduction counts are derived from '
        'reported incidents. Actual numbers may be higher due to underreporting, '
        'particularly in remote LGAs. "Still Missing" is computed as '
        'abducted − released − escaped − killed and may not reflect '
        'current status for older incidents.</div>',
        unsafe_allow_html=True,
    )
