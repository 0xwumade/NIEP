# src/gis/constants.py
"""
GIS module constants — colours, Nigeria bounds, phase palettes, layer config.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Nigeria geographic centre and default zoom
# ---------------------------------------------------------------------------
NIGERIA_CENTER   = [9.0820, 8.6753]   # [lat, lon]
NIGERIA_ZOOM     = 6
NIGERIA_ZOOM_MAX = 12

# Nigeria bounding box [south, west, north, east]
NIGERIA_BOUNDS = [[3.0, 2.5], [14.0, 15.0]]

# ---------------------------------------------------------------------------
# Conflict phase colour palette
# Consistent across all map types so analysts can cross-reference.
# ---------------------------------------------------------------------------
PHASE_COLOURS: dict[str, str] = {
    "EMERGENCE":        "#FFF3CD",   # pale yellow
    "ESCALATION":       "#FFD700",   # gold
    "PEAK":             "#FF4500",   # orange-red
    "FRAGMENTATION":    "#FF8C00",   # dark orange
    "ISWAP_DOMINANCE":  "#DC143C",   # crimson
    "JAS_COLLAPSE":     "#8B0000",   # dark red
    "BANDITRY_SURGE":   "#800080",   # purple
    "MULTI_FRONT":      "#4B0082",   # indigo
    "UNKNOWN":          "#AAAAAA",   # grey
}

# ---------------------------------------------------------------------------
# Category colour palette
# ---------------------------------------------------------------------------
CATEGORY_COLOURS: dict[str, str] = {
    "BOKO_HARAM":       "#DC143C",   # crimson
    "ISWAP":            "#8B0000",   # dark red
    "KIDNAPPING":       "#FF8C00",   # dark orange
    "SCHOOL_ABDUCTION": "#FF4500",   # orange-red
    "BANDITRY":         "#800080",   # purple
    "HIGHWAY_ATTACK":   "#9400D3",   # violet
    "CIVILIAN_ATTACK":  "#FF6347",   # tomato
    "ARMED_CLASH":      "#4169E1",   # royal blue
    "INFRASTRUCTURE":   "#2E8B57",   # sea green
    "UNKNOWN":          "#808080",   # grey
}

# ---------------------------------------------------------------------------
# Macro-group colour palette (for terrorism vs banditry maps)
# ---------------------------------------------------------------------------
MACRO_GROUP_COLOURS: dict[str, str] = {
    "TERRORISM":        "#DC143C",
    "BANDITRY":         "#800080",
    "KIDNAPPING":       "#FF8C00",
    "ARMED_CLASH":      "#4169E1",
    "INFRASTRUCTURE":   "#2E8B57",
    "OTHER":            "#808080",
}

# ---------------------------------------------------------------------------
# Choropleth colour scales (Brewer sequential)
# Used by folium.Choropleth colormap parameter.
# ---------------------------------------------------------------------------
CHOROPLETH_COLORMAP = "YlOrRd"   # yellow → orange → red (incidents)
FATALITY_COLORMAP   = "Reds"
ABDUCTION_COLORMAP  = "Purples"

# ---------------------------------------------------------------------------
# Heatmap gradient (Folium HeatMap)
# ---------------------------------------------------------------------------
HEATMAP_GRADIENT = {
    0.0:  "#FFFFFF",
    0.25: "#FFFF00",
    0.5:  "#FF8C00",
    0.75: "#FF0000",
    1.0:  "#8B0000",
}

# ---------------------------------------------------------------------------
# Cluster icon colours by category group
# ---------------------------------------------------------------------------
CLUSTER_ICON_COLOURS: dict[str, str] = {
    "TERRORISM":    "red",
    "KIDNAPPING":   "orange",
    "BANDITRY":     "purple",
    "ARMED_CLASH":  "blue",
    "INFRASTRUCTURE":"green",
    "OTHER":        "gray",
}

# ---------------------------------------------------------------------------
# Map tile providers (open-source only)
# ---------------------------------------------------------------------------
TILE_PROVIDERS = {
    "cartodb_dark":   "CartoDB dark_matter",
    "cartodb_light":  "CartoDB positron",
    "openstreetmap":  "OpenStreetMap",
    "stamen_terrain": "Stamen Terrain",
}

DEFAULT_TILE = "CartoDB positron"

# ---------------------------------------------------------------------------
# Output paths
# ---------------------------------------------------------------------------
MAP_OUTPUT_DIR  = "data/maps"
GEOJSON_OUTPUT_DIR = "data/maps/geojson"
