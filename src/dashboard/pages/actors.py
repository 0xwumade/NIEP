# src/dashboard/pages/actors.py
"""
Actor Evolution page.

Sections:
  1. Actor activity timeline — annual incidents per actor (line chart)
  2. Actor share stacked bar — % of total incidents per year
  3. Boko Haram → ISWAP split visualisation (annotated)
  4. Actor comparison table
"""

from __future__ import annotations

import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from src.dashboard.state import fetch_actor_timelines
from src.dashboard.theme import PHASE_COLOURS
from src.dashboard.sidebar import FilterState

# Canonical actor display names and colours
_ACTOR_META: dict[str, dict] = {
    "BOKO_HARAM_JAS": {"label": "Boko Haram (JAS)",                  "colour": "#DC143C"},
    "ISWAP":          {"label": "ISWAP",                              "colour": "#8B0000"},
    "NIGERIAN_ARMY":  {"label": "Nigerian Army",                      "colour": "#4169E1"},
    "NIGERIAN_POLICE":{"label": "Nigeria Police",                     "colour": "#1E90FF"},
    "CJTF":           {"label": "Civilian JTF",                       "colour": "#2E8B57"},
    "BANDITS_NW":     {"label": "North-West Bandits",                 "colour": "#800080"},
    "UNKNOWN_ACTOR":  {"label": "Unknown Actor",                      "colour": "#808080"},
}

# Key annotated events for the timeline
_ANNOTATIONS = [
    (2011, "UN HQ bombing"),
    (2014, "Chibok abduction"),
    (2015, "ISIS pledge"),
    (2016, "ISWAP split"),
    (2021, "Shekau killed"),
]


def render(filters: FilterState) -> None:
    st.markdown('<div class="section-header">👥 Actor Evolution (2009–2026)</div>',
                unsafe_allow_html=True)

    template = "plotly_dark" if filters.dark_mode else "plotly_white"

    # Actor selector
    selected_actors = st.multiselect(
        "Select actors to display",
        options=list(_ACTOR_META.keys()),
        default=["BOKO_HARAM_JAS", "ISWAP", "BANDITS_NW", "CJTF"],
        format_func=lambda a: _ACTOR_META.get(a, {}).get("label", a),
        key="actor_selector",
    )

    with st.spinner("Loading actor data…"):
        df = fetch_actor_timelines(
            filters.date_from, filters.date_to,
            selected_actors if selected_actors else None,
        )

    if df.empty:
        st.info("No actor data for selected filters. Ensure the ingestion pipeline "
                "has run and incident_actors records exist.")
        return

    df["year"] = df["period"].astype(str).str[:4].astype(int)

    # ── Annual activity timeline ──────────────────────────────────────
    st.markdown('<div class="section-header">Annual Activity Timeline</div>',
                unsafe_allow_html=True)

    metric = st.radio(
        "Metric", ["incidents", "fatalities", "abducted_count"],
        horizontal=True,
        format_func=lambda m: m.replace("_", " ").title(),
        key="actor_metric",
    )

    fig = go.Figure()

    for actor_code in selected_actors:
        actor_df = df[df["actor_code"] == actor_code]
        if actor_df.empty:
            continue
        meta   = _ACTOR_META.get(actor_code, {"label": actor_code, "colour": "#888"})
        annual = actor_df.groupby("year")[metric].sum().reset_index()

        fig.add_trace(go.Scatter(
            x=annual["year"],
            y=annual[metric],
            name=meta["label"],
            mode="lines+markers",
            line=dict(color=meta["colour"], width=2),
            marker=dict(size=6),
            hovertemplate=f"<b>%{{x}}</b><br>{meta['label']}: %{{y:,}}<extra></extra>",
        ))

    # Phase background bands
    _PHASE_BANDS = [
        ("EMERGENCE",       2009, 2011, "#FFF3CD"),
        ("PEAK",            2014, 2015, "#FF4500"),
        ("ISWAP_DOMINANCE", 2016, 2021, "#DC143C"),
        ("BANDITRY_SURGE",  2020, 2022, "#800080"),
    ]
    for phase, yr_s, yr_e, colour in _PHASE_BANDS:
        fig.add_vrect(
            x0=yr_s - 0.4, x1=yr_e + 0.4,
            fillcolor=colour, opacity=0.06,
            layer="below", line_width=0,
        )

    # Key event annotations
    for yr, label in _ANNOTATIONS:
        fig.add_vline(
            x=yr, line_dash="dot", line_color="#AAAAAA", line_width=1,
            annotation_text=label,
            annotation_position="top",
            annotation_font_size=9,
            annotation_font_color="#AAAAAA",
        )

    fig.update_layout(
        template=template,
        height=400,
        margin=dict(l=0, r=0, t=30, b=0),
        yaxis=dict(title=metric.replace("_", " ").title()),
        xaxis=dict(title="Year", dtick=1, tickangle=-45),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    st.plotly_chart(fig, use_container_width=True)

    # ── Actor share stacked bar ───────────────────────────────────────
    st.markdown('<div class="section-header">Actor Share of Incidents by Year</div>',
                unsafe_allow_html=True)

    pivot = df.pivot_table(
        index="year", columns="actor_code",
        values="incidents", aggfunc="sum", fill_value=0,
    ).reset_index()

    fig2 = go.Figure()
    for actor_code in selected_actors:
        if actor_code not in pivot.columns:
            continue
        meta = _ACTOR_META.get(actor_code, {"label": actor_code, "colour": "#888"})
        fig2.add_trace(go.Bar(
            x=pivot["year"],
            y=pivot[actor_code],
            name=meta["label"],
            marker_color=meta["colour"],
            hovertemplate=f"<b>%{{x}}</b><br>{meta['label']}: %{{y:,}}<extra></extra>",
        ))

    fig2.update_layout(
        template=template,
        barmode="stack",
        height=320,
        margin=dict(l=0, r=0, t=10, b=0),
        yaxis=dict(title="Incidents"),
        xaxis=dict(title="Year", dtick=1, tickangle=-45),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    st.plotly_chart(fig2, use_container_width=True)

    # ── Boko Haram / ISWAP split callout ─────────────────────────────
    st.markdown('<div class="section-header">Boko Haram → ISWAP Evolution</div>',
                unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("""
        **Key dates in the split:**
        - **Jul 2009** — Maiduguri uprising; Boko Haram (JAS) emerges
        - **Mar 2015** — Boko Haram pledges allegiance to ISIS
        - **Aug 2016** — ISIS appoints Barnawi as ISWAP leader; Shekau retains JAS
        - **Jun 2021** — Shekau killed; JAS largely absorbed into ISWAP
        """)
    with col2:
        bh_total   = int(df[df["actor_code"] == "BOKO_HARAM_JAS"]["incidents"].sum())
        iswap_total= int(df[df["actor_code"] == "ISWAP"]["incidents"].sum())
        st.metric("Boko Haram (JAS) incidents", f"{bh_total:,}")
        st.metric("ISWAP incidents",             f"{iswap_total:,}")

    # ── Comparison table ──────────────────────────────────────────────
    st.markdown('<div class="section-header">Actor Summary Table</div>',
                unsafe_allow_html=True)

    summary = (
        df.groupby(["actor_code", "actor_name"])
        .agg(
            incidents     =("incidents",      "sum"),
            fatalities    =("fatalities",     "sum"),
            abducted_count=("abducted_count", "sum"),
        )
        .reset_index()
        .sort_values("incidents", ascending=False)
    )
    summary["actor_code"] = summary["actor_code"].map(
        lambda a: _ACTOR_META.get(a, {}).get("label", a)
    )
    st.dataframe(
        summary.rename(columns={
            "actor_code":    "Actor",
            "actor_name":    "Full Name",
            "incidents":     "Incidents",
            "fatalities":    "Fatalities",
            "abducted_count":"Abducted",
        }),
        use_container_width=True,
        hide_index=True,
    )
