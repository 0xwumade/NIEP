# src/gis/heat_map.py
"""
HeatMap — incident density heatmaps (static and time-animated).

Two modes:
  1. Static heatmap  — all incidents in a date range
  2. Animated heatmap — folium.plugins.HeatMapWithTime, one frame per year

HeatMapWithTime renders a sequence of heatmap frames and provides a
play/pause button and time slider in the browser.  Each frame is a
list of [lat, lon, weight] points for that year.

Weight strategy:
  - Default weight = 1.0 per incident
  - Fatality-weighted: weight = 1 + fatalities * 2
  - Abduction-weighted: weight = 1 + abducted_count * 1.5
  - Severity-weighted: weight = severity_weight from incident_categories

Performance:
  - For datasets > 50,000 points, coordinates are rounded to 3dp
    before passing to HeatMap (reduces unique point count significantly)
  - HeatMapWithTime frames are pre-computed and serialised as JSON lists
"""

from __future__ import annotations

from typing import Optional

import folium
import folium.plugins as plugins
import geopandas as gpd
import pandas as pd

from src.gis.constants import (
    NIGERIA_CENTER, NIGERIA_ZOOM, DEFAULT_TILE, HEATMAP_GRADIENT
)
from src.gis.gis_logger import get_logger

log = get_logger("heat_map")

# Severity weights by category (mirrors incident_categories.severity_weight)
_SEVERITY_WEIGHTS: dict[str, float] = {
    "BOKO_HARAM":       1.0,
    "ISWAP":            1.0,
    "SCHOOL_ABDUCTION": 0.9,
    "KIDNAPPING":       0.8,
    "CIVILIAN_ATTACK":  0.75,
    "BANDITRY":         0.7,
    "INFRASTRUCTURE":   0.7,
    "HIGHWAY_ATTACK":   0.65,
    "ARMED_CLASH":      0.6,
}


class HeatMap:
    """
    Builds incident density heatmaps.

    Usage:
        hm = HeatMap()

        # Static heatmap
        m = hm.build_static(incidents_gdf, weight_by="fatalities")

        # Animated heatmap (year-by-year)
        m = hm.build_animated(incidents_gdf, weight_by="incidents")
    """

    def build_static(
        self,
        gdf:        gpd.GeoDataFrame,
        weight_by:  str   = "incidents",   # "incidents" | "fatalities" | "abducted_count" | "severity"
        radius:     int   = 15,
        blur:       int   = 10,
        title:      str   = "Nigeria Incident Density Heatmap",
        min_opacity: float = 0.3,
    ) -> folium.Map:
        """
        Build a static heatmap for all incidents in the GeoDataFrame.

        Args:
            gdf:       Incident GeoDataFrame with latitude/longitude columns.
            weight_by: Weighting strategy for heatmap intensity.
            radius:    Heatmap point radius in pixels.
            blur:      Heatmap blur radius in pixels.
            title:     Map title.
            min_opacity: Minimum opacity for heatmap layer.

        Returns:
            folium.Map with HeatMap layer.
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if gdf.empty:
            log.warning("Empty GeoDataFrame — returning empty heatmap")
            return m

        points = _build_weighted_points(gdf, weight_by)
        if not points:
            return m

        plugins.HeatMap(
            points,
            name=title,
            radius=radius,
            blur=blur,
            gradient=HEATMAP_GRADIENT,
            min_opacity=min_opacity,
        ).add_to(m)

        _add_title_html(m, title)
        folium.LayerControl().add_to(m)

        log.info("Static heatmap built: %d points, weight_by=%s", len(points), weight_by)
        return m

    def build_animated(
        self,
        gdf:        gpd.GeoDataFrame,
        weight_by:  str   = "incidents",
        radius:     int   = 15,
        blur:       int   = 10,
        title:      str   = "Nigeria Incident Density — Animated (2009–2026)",
        auto_play:  bool  = False,
    ) -> folium.Map:
        """
        Build an animated heatmap with a year-by-year time slider.

        Uses folium.plugins.HeatMapWithTime.
        Each frame = one year of incidents.

        Args:
            gdf:       Incident GeoDataFrame with 'year' column.
            weight_by: Weighting strategy.
            radius:    Heatmap point radius.
            blur:      Heatmap blur radius.
            title:     Map title.
            auto_play: Whether the animation plays automatically on load.

        Returns:
            folium.Map with HeatMapWithTime layer.
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if gdf.empty or "year" not in gdf.columns:
            log.warning("Empty GeoDataFrame or missing 'year' column")
            return m

        years = sorted(gdf["year"].dropna().unique().astype(int))
        frames: list[list] = []
        index_labels: list[str] = []

        for year in years:
            year_gdf = gdf[gdf["year"] == year]
            points   = _build_weighted_points(year_gdf, weight_by)
            frames.append(points if points else [[0, 0, 0]])  # empty frame placeholder
            index_labels.append(str(year))

        plugins.HeatMapWithTime(
            frames,
            index=index_labels,
            name=title,
            radius=radius,
            blur=blur,
            gradient=HEATMAP_GRADIENT,
            min_opacity=0.2,
            max_opacity=0.8,
            auto_play=auto_play,
            display_index=True,
        ).add_to(m)

        _add_title_html(m, title)
        folium.LayerControl().add_to(m)

        log.info("Animated heatmap built: %d years, weight_by=%s", len(years), weight_by)
        return m

    def build_category_heatmaps(
        self,
        gdf:    gpd.GeoDataFrame,
        title:  str = "Nigeria Insecurity by Category",
    ) -> folium.Map:
        """
        Build a map with one heatmap layer per category group,
        toggled via LayerControl.

        Useful for comparing terrorism vs banditry spatial footprints.
        """
        from src.gis.constants import MACRO_GROUP_COLOURS

        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if gdf.empty:
            return m

        groups = gdf["category_group"].dropna().unique() if "category_group" in gdf.columns else []

        for group in sorted(groups):
            group_gdf = gdf[gdf["category_group"] == group]
            points    = _build_weighted_points(group_gdf, "incidents")
            if not points:
                continue

            # Per-group gradient using the group colour
            base_colour = MACRO_GROUP_COLOURS.get(group, "#FF0000")
            gradient = {0.0: "#FFFFFF", 0.4: base_colour + "88",
                        0.7: base_colour, 1.0: base_colour}

            plugins.HeatMap(
                points,
                name=group.replace("_", " ").title(),
                radius=12,
                blur=8,
                gradient=gradient,
                min_opacity=0.3,
                show=group == "TERRORISM",  # only terrorism shown by default
            ).add_to(m)

        _add_title_html(m, title)
        folium.LayerControl(collapsed=False).add_to(m)

        log.info("Category heatmaps built: %d groups", len(groups))
        return m


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_weighted_points(
    gdf:       gpd.GeoDataFrame,
    weight_by: str,
) -> list[list]:
    """
    Build a list of [lat, lon, weight] for HeatMap input.

    Rounds coordinates to 3dp for performance on large datasets.
    """
    if gdf.empty:
        return []

    lat_col = "latitude"  if "latitude"  in gdf.columns else None
    lon_col = "longitude" if "longitude" in gdf.columns else None

    if lat_col is None or lon_col is None:
        # Fall back to geometry centroid
        gdf = gdf.copy()
        gdf["latitude"]  = gdf.geometry.y
        gdf["longitude"] = gdf.geometry.x
        lat_col, lon_col = "latitude", "longitude"

    points = []
    for _, row in gdf.iterrows():
        lat = row.get(lat_col)
        lon = row.get(lon_col)
        if pd.isna(lat) or pd.isna(lon):
            continue

        # Compute weight
        if weight_by == "fatalities":
            w = 1.0 + float(row.get("fatalities", 0) or 0) * 2.0
        elif weight_by == "abducted_count":
            w = 1.0 + float(row.get("abducted_count", 0) or 0) * 1.5
        elif weight_by == "severity":
            cat = str(row.get("category_code", ""))
            w = _SEVERITY_WEIGHTS.get(cat, 0.5)
        else:
            w = 1.0

        points.append([round(float(lat), 3), round(float(lon), 3), w])

    return points


def _add_title_html(m: folium.Map, title: str) -> None:
    html = f"""
    <div style="position:fixed;top:10px;left:50%;transform:translateX(-50%);
                z-index:1000;background:rgba(255,255,255,0.9);
                padding:8px 16px;border-radius:4px;
                font-family:Arial,sans-serif;font-size:14px;font-weight:bold;
                box-shadow:0 2px 6px rgba(0,0,0,0.3);">
        {title}
    </div>
    """
    m.get_root().html.add_child(folium.Element(html))
