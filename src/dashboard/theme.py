# src/dashboard/theme.py
"""
Dashboard theme constants — colours, fonts, Plotly templates.

Dark mode is the default.  All chart colours are drawn from the same
palette as src/gis/constants.py so maps and charts are visually consistent.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Plotly template names
# ---------------------------------------------------------------------------
PLOTLY_DARK  = "plotly_dark"
PLOTLY_LIGHT = "plotly_white"

# ---------------------------------------------------------------------------
# Phase colours (mirrors gis/constants.py — single source of truth)
# ---------------------------------------------------------------------------
PHASE_COLOURS: dict[str, str] = {
    "EMERGENCE":        "#FFF3CD",
    "ESCALATION":       "#FFD700",
    "PEAK":             "#FF4500",
    "FRAGMENTATION":    "#FF8C00",
    "ISWAP_DOMINANCE":  "#DC143C",
    "JAS_COLLAPSE":     "#8B0000",
    "BANDITRY_SURGE":   "#800080",
    "MULTI_FRONT":      "#4B0082",
    "UNKNOWN":          "#AAAAAA",
}

CATEGORY_COLOURS: dict[str, str] = {
    "BOKO_HARAM":       "#DC143C",
    "ISWAP":            "#8B0000",
    "KIDNAPPING":       "#FF8C00",
    "SCHOOL_ABDUCTION": "#FF4500",
    "BANDITRY":         "#800080",
    "HIGHWAY_ATTACK":   "#9400D3",
    "CIVILIAN_ATTACK":  "#FF6347",
    "ARMED_CLASH":      "#4169E1",
    "INFRASTRUCTURE":   "#2E8B57",
}

MACRO_GROUP_COLOURS: dict[str, str] = {
    "TERRORISM":        "#DC143C",
    "BANDITRY":         "#800080",
    "KIDNAPPING":       "#FF8C00",
    "ARMED_CLASH":      "#4169E1",
    "INFRASTRUCTURE":   "#2E8B57",
    "OTHER":            "#808080",
}

# ---------------------------------------------------------------------------
# Streamlit custom CSS (injected via st.markdown)
# ---------------------------------------------------------------------------
DARK_CSS = """
<style>
/* ── Global ── */
html, body, [data-testid="stAppViewContainer"] {
    background-color: #0E1117;
    color: #FAFAFA;
}
[data-testid="stSidebar"] {
    background-color: #161B22;
    border-right: 1px solid #30363D;
}
[data-testid="stSidebar"] .css-1d391kg { color: #FAFAFA; }

/* ── Metric cards ── */
[data-testid="metric-container"] {
    background: #161B22;
    border: 1px solid #30363D;
    border-radius: 8px;
    padding: 12px 16px;
}
[data-testid="metric-container"] label { color: #8B949E; font-size: 12px; }
[data-testid="metric-container"] [data-testid="stMetricValue"] {
    color: #FAFAFA; font-size: 28px; font-weight: 700;
}
[data-testid="metric-container"] [data-testid="stMetricDelta"] { font-size: 13px; }

/* ── Section headers ── */
.section-header {
    font-size: 18px; font-weight: 700; color: #E6EDF3;
    border-left: 4px solid #DC143C;
    padding-left: 10px; margin: 16px 0 8px 0;
}

/* ── Phase badge ── */
.phase-badge {
    display: inline-block;
    padding: 3px 10px; border-radius: 12px;
    font-size: 11px; font-weight: 600;
    color: #fff; margin: 2px;
}

/* ── Disclaimer ── */
.disclaimer {
    background: #1C2128; border: 1px solid #30363D;
    border-radius: 6px; padding: 10px 14px;
    font-size: 12px; color: #8B949E; margin-top: 8px;
}

/* ── Folium map container ── */
iframe { border-radius: 8px; border: 1px solid #30363D; }

/* ── Dataframe ── */
[data-testid="stDataFrame"] { border-radius: 8px; }

/* ── Tabs ── */
[data-testid="stTabs"] button {
    color: #8B949E; font-size: 13px;
}
[data-testid="stTabs"] button[aria-selected="true"] {
    color: #FAFAFA; border-bottom: 2px solid #DC143C;
}
</style>
"""

LIGHT_CSS = """
<style>
[data-testid="stSidebar"] { background-color: #F6F8FA; }
.section-header {
    font-size: 18px; font-weight: 700; color: #24292F;
    border-left: 4px solid #DC143C;
    padding-left: 10px; margin: 16px 0 8px 0;
}
.disclaimer {
    background: #F6F8FA; border: 1px solid #D0D7DE;
    border-radius: 6px; padding: 10px 14px;
    font-size: 12px; color: #57606A; margin-top: 8px;
}
</style>
"""
