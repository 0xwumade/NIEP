# src/dashboard/pages/gis_map.py
"""
GIS Maps page — interactive Folium maps embedded in Streamlit.

Map types (tab-based):
  1. Incident Heatmap (animated year-by-year)
  2. Kidnapping Clusters (MarkerCluster)
  3. Phase Layer Map (toggle by conflict phase)
  4. Hotspot Migration (centroid trail)

Each map is built on demand and cached in session_state to avoid
rebuilding on every widget interaction.
"""

from __future__ import annotations

import streamlit as st
from streamlit_folium import st_folium

from src.dashboard.sidebar import FilterState
from src.dashboard.state import get_gis_loader


def render(filters: FilterState) -> None:
    st.markdown('<div class="section-header">🗺 Interactive GIS Maps</div>',
                unsafe_allow_html=True)

    loader = get_gis_loader()
    if loader is None:
        st.error("GIS data loader unavailable. Check database connection.")
        return

    tab1, tab2, tab3, tab4 = st.tabs([
        "🔥 Heatmap", "📍 Kidnapping Clusters",
        "⚡ Phase Layers", "📈 Hotspot Migration",
    ])

    # ── Tab 1: Animated heatmap ───────────────────────────────────────
    with tab1:
        st.markdown("**Incident density heatmap — animated year by year**")
        weight_by = st.selectbox(
            "Weight by",
            ["incidents", "fatalities", "abducted_count"],
            format_func=lambda x: x.replace("_", " ").title(),
            key="heatmap_weight",
        )
        if st.button("Build Heatmap", key="btn_heatmap"):
            with st.spinner("Loading incidents and building heatmap…"):
                gdf = loader.load_incidents(
                    date_from=filters.date_from,
                    date_to=filters.date_to,
                    category_codes=filters.categories or None,
                    states=filters.states or None,
                )
                if gdf.empty:
                    st.warning("No incidents found for selected filters.")
                else:
                    from src.gis import HeatMap
                    m = HeatMap().build_animated(gdf, weight_by=weight_by)
                    st.session_state["map_heatmap"] = m

        if "map_heatmap" in st.session_state:
            st_folium(st.session_state["map_heatmap"],
                      width="100%", height=520, returned_objects=[])
        else:
            st.info("Click **Build Heatmap** to generate the animated map.")

    # ── Tab 2: Kidnapping clusters ────────────────────────────────────
    with tab2:
        st.markdown("**Kidnapping and school abduction cluster map**")
        show_heatmap_overlay = st.checkbox(
            "Show abduction intensity overlay", value=True, key="kidnap_overlay"
        )
        if st.button("Build Cluster Map", key="btn_clusters"):
            with st.spinner("Loading kidnapping incidents…"):
                gdf = loader.load_incidents(
                    date_from=filters.date_from,
                    date_to=filters.date_to,
                    category_codes=["KIDNAPPING", "SCHOOL_ABDUCTION"],
                    states=filters.states or None,
                )
                if gdf.empty:
                    st.warning("No kidnapping incidents found.")
                else:
                    from src.gis import ClusterMap
                    m = ClusterMap().build_kidnapping_clusters(
                        gdf, show_heatmap=show_heatmap_overlay
                    )
                    st.session_state["map_clusters"] = m

        if "map_clusters" in st.session_state:
            st_folium(st.session_state["map_clusters"],
                      width="100%", height=520, returned_objects=[])
        else:
            st.info("Click **Build Cluster Map** to generate the kidnapping map.")

    # ── Tab 3: Phase layer map ────────────────────────────────────────
    with tab3:
        st.markdown("**Phase-based incident layers — toggle phases via the layer control**")
        map_mode = st.radio(
            "Map mode",
            ["All phases", "Terrorism spread tracking"],
            horizontal=True,
            key="phase_map_mode",
        )
        if st.button("Build Phase Map", key="btn_phase"):
            with st.spinner("Loading incidents for phase map…"):
                gdf = loader.load_incidents(
                    date_from=filters.date_from,
                    date_to=filters.date_to,
                    category_codes=filters.categories or None,
                    states=filters.states or None,
                )
                if gdf.empty:
                    st.warning("No incidents found.")
                else:
                    from src.gis import PhaseLayerMap
                    plm = PhaseLayerMap()
                    if map_mode == "Terrorism spread tracking":
                        m = plm.build_terrorism_spread(gdf)
                    else:
                        m = plm.build(gdf)
                    st.session_state["map_phase"] = m

        if "map_phase" in st.session_state:
            st_folium(st.session_state["map_phase"],
                      width="100%", height=520, returned_objects=[])
        else:
            st.info("Click **Build Phase Map** to generate the phase layer map.")

    # ── Tab 4: Hotspot migration ──────────────────────────────────────
    with tab4:
        st.markdown("**Hotspot migration — weighted centroid trail across time windows**")
        col1, col2 = st.columns(2)
        with col1:
            window_years = st.slider("Window size (years)", 1, 5, 2, key="migration_window")
        with col2:
            migration_mode = st.radio(
                "Trail type",
                ["Overall", "By category group"],
                horizontal=True,
                key="migration_mode",
            )
        if st.button("Build Migration Map", key="btn_migration"):
            with st.spinner("Computing hotspot migration…"):
                gdf = loader.load_incidents(
                    date_from=filters.date_from,
                    date_to=filters.date_to,
                    category_codes=filters.categories or None,
                    states=filters.states or None,
                )
                if gdf.empty:
                    st.warning("No incidents found.")
                else:
                    from src.gis import HotspotMigration
                    hm = HotspotMigration()
                    if migration_mode == "By category group":
                        m = hm.build_by_category_group(gdf, window_years=window_years)
                    else:
                        m = hm.build(gdf, window_years=window_years)
                    st.session_state["map_migration"] = m

        if "map_migration" in st.session_state:
            st_folium(st.session_state["map_migration"],
                      width="100%", height=520, returned_objects=[])
        else:
            st.info("Click **Build Migration Map** to generate the hotspot trail.")
