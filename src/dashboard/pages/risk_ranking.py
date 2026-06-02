# src/dashboard/pages/risk_ranking.py
"""
Risk Ranking page — state and LGA-level historical risk scores.

Sections:
  1. Disclaimer (risk scores are NOT predictions)
  2. Top-20 LGA risk ranking (horizontal bar)
  3. State-level incident ranking (choropleth-style bar)
  4. Risk score methodology expander
  5. Full ranking table (sortable)
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.express as px
import pandas as pd
import streamlit as st

from src.dashboard.state import fetch_hotspot_ranking, fetch_regional_spread
from src.dashboard.sidebar import FilterState


def render(filters: FilterState) -> None:
    st.markdown('<div class="section-header">⚠️ State & LGA Risk Ranking</div>',
                unsafe_allow_html=True)

    # ── Mandatory disclaimer ──────────────────────────────────────────
    st.markdown(
        """
        <div class="disclaimer">
        ⚠️ <strong>Important:</strong> Risk scores on this page are
        <strong>historical analytics metrics</strong>, not predictive forecasts.
        They reflect past incident patterns weighted by recency and severity.
        They do not predict future attacks and should not be used as the sole
        basis for operational security decisions.
        </div>
        """,
        unsafe_allow_html=True,
    )

    template = "plotly_dark" if filters.dark_mode else "plotly_white"

    # ── Controls ──────────────────────────────────────────────────────
    col1, col2, col3 = st.columns(3)
    with col1:
        top_n = st.slider("Top N LGAs", 5, 50, 20, key="risk_top_n")
    with col2:
        half_life = st.slider("Recency half-life (days)", 30, 365, 180, step=30,
                              key="risk_half_life")
    with col3:
        metric = st.selectbox(
            "Rank by",
            ["composite_risk_score", "incidents", "fatalities", "abducted_count"],
            format_func=lambda m: m.replace("_", " ").title(),
            key="risk_metric",
        )

    with st.spinner("Computing risk scores…"):
        df_lga   = fetch_hotspot_ranking(
            filters.date_from, filters.date_to,
            filters.categories, top_n,
        )
        df_state = fetch_regional_spread(
            filters.date_from, filters.date_to, filters.categories
        )

    # ── LGA risk ranking ──────────────────────────────────────────────
    if not df_lga.empty:
        st.markdown('<div class="section-header">Top LGAs by Risk Score</div>',
                    unsafe_allow_html=True)

        sort_col = metric if metric in df_lga.columns else "composite_risk_score"
        df_plot  = df_lga.sort_values(sort_col, ascending=True).tail(top_n)

        # Colour bars by geopolitical zone
        zone_colours = {
            "NORTH_EAST":    "#DC143C",
            "NORTH_WEST":    "#800080",
            "NORTH_CENTRAL": "#FF8C00",
            "SOUTH_EAST":    "#2E8B57",
            "SOUTH_SOUTH":   "#4169E1",
            "SOUTH_WEST":    "#20B2AA",
        }
        bar_colours = [
            zone_colours.get(str(z), "#888888")
            for z in df_plot.get("geopolitical_zone", [""] * len(df_plot))
        ]

        label_col = (
            df_plot["lga_name"] + ", " + df_plot["state_name"]
            if "state_name" in df_plot.columns
            else df_plot["lga_name"]
        )

        fig = go.Figure(go.Bar(
            x=df_plot[sort_col],
            y=label_col,
            orientation="h",
            marker_color=bar_colours,
            hovertemplate=(
                "<b>%{y}</b><br>"
                + sort_col.replace("_", " ").title() + ": %{x:.2f}"
                + "<extra></extra>"
            ),
        ))
        fig.update_layout(
            template=template,
            height=max(350, top_n * 22),
            margin=dict(l=0, r=0, t=10, b=0),
            xaxis=dict(title=sort_col.replace("_", " ").title()),
            yaxis=dict(title="", autorange="reversed"),
        )
        st.plotly_chart(fig, use_container_width=True)

        # Zone colour legend
        st.markdown(
            " &nbsp; ".join(
                f'<span style="color:{c};font-size:12px;">■ {z.replace("_"," ").title()}</span>'
                for z, c in zone_colours.items()
            ),
            unsafe_allow_html=True,
        )

    # ── State ranking ─────────────────────────────────────────────────
    if not df_state.empty:
        st.markdown('<div class="section-header">State-Level Incident Ranking</div>',
                    unsafe_allow_html=True)

        df_s = df_state.sort_values("incidents", ascending=False).head(20)
        fig2 = px.bar(
            df_s,
            x="incidents", y="state_name",
            orientation="h",
            color="geopolitical_zone",
            color_discrete_map={
                "NORTH_EAST":    "#DC143C",
                "NORTH_WEST":    "#800080",
                "NORTH_CENTRAL": "#FF8C00",
                "SOUTH_EAST":    "#2E8B57",
                "SOUTH_SOUTH":   "#4169E1",
                "SOUTH_WEST":    "#20B2AA",
            },
            template=template,
            labels={"incidents": "Total Incidents", "state_name": "State",
                    "geopolitical_zone": "Zone"},
            hover_data=["fatalities", "abducted_count"],
        )
        fig2.update_layout(
            height=520,
            margin=dict(l=0, r=0, t=10, b=0),
            yaxis=dict(autorange="reversed"),
            legend=dict(title="Zone", font=dict(size=10)),
        )
        st.plotly_chart(fig2, use_container_width=True)

    # ── Methodology expander ──────────────────────────────────────────
    with st.expander("📐 Risk Score Methodology", expanded=False):
        st.markdown("""
        **Formula:**
        ```
        composite_risk_score = raw_risk_score × recency_score / 100

        raw_risk_score  = incidents × 1.0
                        + fatalities × 2.0
                        + abducted_count × 1.5

        recency_score   = exp(−days_since_last_incident / half_life) × 100
        ```

        **Component weights:**
        | Component | Weight | Rationale |
        |-----------|--------|-----------|
        | Incident count | 1.0 | Baseline frequency |
        | Fatalities | 2.0 | Higher severity |
        | Abductions | 1.5 | Significant humanitarian impact |
        | Recency decay | exp(−d/h) | Recent incidents weighted higher |

        **Half-life default:** 180 days — adjustable via the slider above.

        **What this score is NOT:**
        - Not a prediction of future incidents
        - Not a real-time threat assessment
        - Not a substitute for professional security analysis

        All weights and the formula are fully auditable and configurable.
        """)

    # ── Full table ────────────────────────────────────────────────────
    if not df_lga.empty:
        st.markdown('<div class="section-header">Full LGA Risk Table</div>',
                    unsafe_allow_html=True)

        display_cols = [c for c in [
            "lga_name", "state_name", "geopolitical_zone",
            "incidents", "fatalities", "abducted_count",
            "days_since_last", "recency_score",
            "raw_risk_score", "composite_risk_score",
        ] if c in df_lga.columns]

        st.dataframe(
            df_lga[display_cols].rename(columns={
                "lga_name":             "LGA",
                "state_name":           "State",
                "geopolitical_zone":    "Zone",
                "incidents":            "Incidents",
                "fatalities":           "Fatalities",
                "abducted_count":       "Abducted",
                "days_since_last":      "Days Since Last",
                "recency_score":        "Recency Score",
                "raw_risk_score":       "Raw Risk",
                "composite_risk_score": "Composite Risk",
            }),
            use_container_width=True,
        )
