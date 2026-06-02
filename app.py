# app.py
# =============================================================================
# NCIP — Streamlit application entry point
#
# Run locally:
#   streamlit run app.py
#
# Run via Docker:
#   docker compose up app
# =============================================================================

import sys
from pathlib import Path

# Ensure project root is on sys.path so all src.* imports resolve
sys.path.insert(0, str(Path(__file__).resolve().parent))

# Load .env before any src imports touch environment variables
from dotenv import load_dotenv
load_dotenv(override=False)   # override=False: real env vars take precedence

import streamlit as st

from src.dashboard.theme  import DARK_CSS, LIGHT_CSS
from src.dashboard.sidebar import render_sidebar

# ---------------------------------------------------------------------------
# Page configuration — must be the first Streamlit call
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="NCIP — Nigeria Conflict Intelligence Platform",
    page_icon="🛡",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "Get Help":    None,
        "Report a bug": None,
        "About": (
            "**Nigeria Conflict Intelligence Platform (NCIP)**\n\n"
            "Geospatial insecurity evolution system covering 2009–2026.\n\n"
            "Risk scores are historical analytics metrics, not predictive forecasts."
        ),
    },
)

# ---------------------------------------------------------------------------
# Sidebar filters (shared across all pages)
# ---------------------------------------------------------------------------
filters = render_sidebar()

# ---------------------------------------------------------------------------
# Theme injection
# ---------------------------------------------------------------------------
st.markdown(DARK_CSS if filters.dark_mode else LIGHT_CSS, unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Page routing via top-level tabs
# ---------------------------------------------------------------------------
tab_overview, tab_evolution, tab_gis, tab_kidnapping, tab_actors, tab_risk = st.tabs([
    "📊 Overview",
    "⚡ Evolution",
    "🗺 GIS Maps",
    "🔴 Kidnapping",
    "👥 Actors",
    "⚠️ Risk Ranking",
])

with tab_overview:
    from src.dashboard.pages.overview import render as render_overview
    render_overview(filters)

with tab_evolution:
    from src.dashboard.pages.evolution import render as render_evolution
    render_evolution(filters)

with tab_gis:
    from src.dashboard.pages.gis_map import render as render_gis
    render_gis(filters)

with tab_kidnapping:
    from src.dashboard.pages.kidnapping import render as render_kidnapping
    render_kidnapping(filters)

with tab_actors:
    from src.dashboard.pages.actors import render as render_actors
    render_actors(filters)

with tab_risk:
    from src.dashboard.pages.risk_ranking import render as render_risk
    render_risk(filters)
