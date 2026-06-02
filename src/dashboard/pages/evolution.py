# src/dashboard/pages/evolution.py
"""
Evolution Timeline page — phase-by-phase conflict analysis.

Sections:
  1. Phase timeline swimlane (horizontal Gantt-style)
  2. Phase comparison table (incidents, fatalities, abducted per phase)
  3. Phase detail cards (click a phase to expand)
  4. Terrorism vs banditry evolution stacked area chart
"""

from __future__ import annotations

import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from src.dashboard.state import (
    fetch_phase_comparison, fetch_terrorism_vs_banditry,
    PHASE_ORDER, PHASE_DATE_RANGES,
)
from src.dashboard.theme import PHASE_COLOURS, MACRO_GROUP_COLOURS
from src.dashboard.sidebar import FilterState
from src.ingestion.normalizers.conflict_phase import get_phase_description


def render(filters: FilterState) -> None:
    st.markdown('<div class="section-header">⚡ Conflict Evolution Timeline</div>',
                unsafe_allow_html=True)

    template = "plotly_dark" if filters.dark_mode else "plotly_white"

    with st.spinner("Loading evolution data…"):
        df_phase = fetch_phase_comparison(
            filters.date_from, filters.date_to, filters.categories
        )
        df_tvb = fetch_terrorism_vs_banditry(
            filters.date_from, filters.date_to, filters.states
        )

    # ── Phase swimlane ────────────────────────────────────────────────
    st.markdown('<div class="section-header">Phase Timeline</div>',
                unsafe_allow_html=True)

    gantt_rows = []
    for phase in PHASE_ORDER:
        pf, pt = PHASE_DATE_RANGES[phase]
        gantt_rows.append({
            "Phase":  phase.replace("_", " ").title(),
            "Start":  pf,
            "Finish": pt,
            "Colour": PHASE_COLOURS.get(phase, "#888"),
        })
    gantt_df = pd.DataFrame(gantt_rows)

    fig_gantt = px.timeline(
        gantt_df, x_start="Start", x_end="Finish", y="Phase",
        color="Phase",
        color_discrete_map={r["Phase"]: r["Colour"] for _, r in gantt_df.iterrows()},
        template=template,
    )
    fig_gantt.update_layout(
        height=280, margin=dict(l=0, r=0, t=10, b=0),
        showlegend=False,
        yaxis=dict(autorange="reversed"),
        xaxis=dict(title=""),
    )
    fig_gantt.update_traces(marker_line_width=0)
    st.plotly_chart(fig_gantt, use_container_width=True)

    # ── Phase comparison metrics ──────────────────────────────────────
    if not df_phase.empty:
        st.markdown('<div class="section-header">Phase Comparison</div>',
                    unsafe_allow_html=True)

        # Radar chart: incidents, fatalities, abducted per phase
        phases_in_data = df_phase["conflict_phase"].tolist()
        categories_radar = ["incidents", "fatalities", "abducted_count",
                            "unique_states", "unique_lgas"]

        fig_radar = go.Figure()
        for _, row in df_phase.iterrows():
            phase = row["conflict_phase"]
            if phase not in filters.phases:
                continue
            vals = [
                float(row.get("incidents",      0) or 0),
                float(row.get("fatalities",     0) or 0),
                float(row.get("abducted_count", 0) or 0),
                float(row.get("unique_states",  0) or 0),
                float(row.get("unique_lgas",    0) or 0),
            ]
            fig_radar.add_trace(go.Scatterpolar(
                r=vals,
                theta=["Incidents", "Fatalities", "Abducted",
                       "States Affected", "LGAs Affected"],
                fill="toself",
                name=phase.replace("_", " ").title(),
                line_color=PHASE_COLOURS.get(phase, "#888"),
                opacity=0.6,
            ))

        fig_radar.update_layout(
            template=template,
            polar=dict(radialaxis=dict(visible=True, showticklabels=False)),
            height=380,
            margin=dict(l=20, r=20, t=20, b=20),
            legend=dict(font=dict(size=10)),
        )
        st.plotly_chart(fig_radar, use_container_width=True)

        # Phase detail table
        display_cols = ["conflict_phase", "incidents", "fatalities",
                        "abducted_count", "unique_states", "incidents_per_month",
                        "avg_source_reliability"]
        display_cols = [c for c in display_cols if c in df_phase.columns]
        st.dataframe(
            df_phase[display_cols].rename(columns={
                "conflict_phase":       "Phase",
                "incidents":            "Incidents",
                "fatalities":           "Fatalities",
                "abducted_count":       "Abducted",
                "unique_states":        "States",
                "incidents_per_month":  "Inc/Month",
                "avg_source_reliability": "Avg Reliability",
            }),
            use_container_width=True,
            hide_index=True,
        )

        # Phase description expanders
        st.markdown('<div class="section-header">Phase Descriptions</div>',
                    unsafe_allow_html=True)
        cols = st.columns(2)
        for i, phase in enumerate(PHASE_ORDER):
            with cols[i % 2]:
                colour = PHASE_COLOURS.get(phase, "#888")
                with st.expander(
                    f"{'●'} {phase.replace('_', ' ').title()}",
                    expanded=(phase == "PEAK"),
                ):
                    st.markdown(
                        f'<span style="color:{colour};font-size:12px;">'
                        f'{get_phase_description(phase)}</span>',
                        unsafe_allow_html=True,
                    )
                    row = df_phase[df_phase["conflict_phase"] == phase]
                    if not row.empty:
                        r = row.iloc[0]
                        st.metric("Incidents",  f"{int(r.get('incidents',0)):,}")
                        st.metric("Fatalities", f"{int(r.get('fatalities',0)):,}")
                        st.metric("Abducted",   f"{int(r.get('abducted_count',0)):,}")

    # ── Terrorism vs banditry stacked area ────────────────────────────
    if not df_tvb.empty:
        st.markdown('<div class="section-header">Terrorism vs Banditry Evolution</div>',
                    unsafe_allow_html=True)

        df_tvb["year"] = df_tvb["period"].astype(str).str[:4].astype(int)
        pivot = df_tvb.pivot_table(
            index="year", columns="macro_group",
            values="incidents", aggfunc="sum", fill_value=0,
        ).reset_index()

        fig_area = go.Figure()
        for group in ["TERRORISM", "BANDITRY", "KIDNAPPING", "ARMED_CLASH", "INFRASTRUCTURE"]:
            if group not in pivot.columns:
                continue
            fig_area.add_trace(go.Scatter(
                x=pivot["year"], y=pivot[group],
                name=group.replace("_", " ").title(),
                mode="lines",
                stackgroup="one",
                line=dict(width=0.5),
                fillcolor=MACRO_GROUP_COLOURS.get(group, "#888"),
                line_color=MACRO_GROUP_COLOURS.get(group, "#888"),
                hovertemplate=f"<b>%{{x}}</b><br>{group}: %{{y:,}}<extra></extra>",
            ))

        fig_area.update_layout(
            template=template,
            height=360,
            margin=dict(l=0, r=0, t=10, b=0),
            yaxis=dict(title="Incidents"),
            xaxis=dict(title="Year", dtick=1, tickangle=-45),
            legend=dict(orientation="h", yanchor="bottom", y=1.02,
                        xanchor="right", x=1),
            hovermode="x unified",
        )
        st.plotly_chart(fig_area, use_container_width=True)
