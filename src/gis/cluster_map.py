# src/gis/cluster_map.py
"""
ClusterMap — MarkerCluster maps for kidnapping and school abduction incidents.

Layer design:
  - MarkerCluster: groups nearby incidents into numbered cluster icons
    that expand on zoom.  Colour-coded by category group.
  - Individual markers: circle markers sized by abducted_count,
    coloured by category_code.
  - Popup: incident date, location, category, fatalities, abducted count,
    conflict phase, source reliability.
  - Optional heatmap overlay on the same map.

Kidnapping-specific features:
  - Marker size proportional to abducted_count (min 6px, max 30px)
  - School abduction markers use a distinct icon (graduation cap emoji)
  - Outcome overlay: released/escaped/killed shown in popup
  - "Still missing" count highlighted in red in popup

Performance:
  - For > 5,000 points, use FastMarkerCluster instead of MarkerCluster
  - Popup HTML is pre-rendered as a string (avoids per-marker JS overhead)
"""

from __future__ import annotations

from typing import Optional

import folium
import folium.plugins as plugins
import geopandas as gpd
import pandas as pd

from src.gis.constants import (
    NIGERIA_CENTER, NIGERIA_ZOOM, DEFAULT_TILE,
    CATEGORY_COLOURS, CLUSTER_ICON_COLOURS,
)
from src.gis.gis_logger import get_logger

log = get_logger("cluster_map")

_MIN_RADIUS = 6
_MAX_RADIUS = 30


class ClusterMap:
    """
    Builds MarkerCluster maps for kidnapping and school abduction incidents.

    Usage:
        cm = ClusterMap()
        m = cm.build_kidnapping_clusters(incidents_gdf)
        m = cm.build_all_incidents_clusters(incidents_gdf)
    """

    def build_kidnapping_clusters(
        self,
        gdf:   gpd.GeoDataFrame,
        title: str = "Nigeria Kidnapping & School Abduction Clusters (2009–2026)",
        show_heatmap: bool = True,
    ) -> folium.Map:
        """
        Build a MarkerCluster map for kidnapping and school abduction incidents.

        Markers are sized by abducted_count and coloured by category.
        School abductions use a distinct visual style.

        Args:
            gdf:          Incident GeoDataFrame (pre-filtered or full dataset).
            title:        Map title.
            show_heatmap: If True, add a heatmap overlay layer.

        Returns:
            folium.Map with MarkerCluster and optional heatmap.
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        # Filter to kidnapping categories
        kidnap_cats = {"KIDNAPPING", "SCHOOL_ABDUCTION"}
        if "category_code" in gdf.columns:
            kdf = gdf[gdf["category_code"].isin(kidnap_cats)].copy()
        else:
            kdf = gdf.copy()

        if kdf.empty:
            log.warning("No kidnapping incidents found")
            _add_title_html(m, title)
            return m

        # Compute abducted_count range for radius scaling
        max_abducted = float(kdf["abducted_count"].max()) if "abducted_count" in kdf.columns else 1.0
        max_abducted = max(max_abducted, 1.0)

        # Separate layers for kidnapping vs school abduction
        for cat_code, layer_name, show in [
            ("SCHOOL_ABDUCTION", "School Abductions", True),
            ("KIDNAPPING",       "Kidnappings",       True),
        ]:
            cat_gdf = kdf[kdf["category_code"] == cat_code] if "category_code" in kdf.columns else kdf

            if cat_gdf.empty:
                continue

            # Use FastMarkerCluster for large datasets
            cluster_cls = (
                plugins.FastMarkerCluster
                if len(cat_gdf) > 5000
                else plugins.MarkerCluster
            )
            cluster = cluster_cls(name=layer_name, show=show)

            for _, row in cat_gdf.iterrows():
                lat = _safe_float(row.get("latitude") or (row.geometry.y if row.geometry else None))
                lon = _safe_float(row.get("longitude") or (row.geometry.x if row.geometry else None))
                if lat is None or lon is None:
                    continue

                abducted = int(row.get("abducted_count", 0) or 0)
                radius   = _scale_radius(abducted, max_abducted)
                colour   = CATEGORY_COLOURS.get(cat_code, "#FF8C00")
                popup_html = _build_kidnap_popup(row)

                folium.CircleMarker(
                    location=[lat, lon],
                    radius=radius,
                    color=colour,
                    fill=True,
                    fill_color=colour,
                    fill_opacity=0.7,
                    weight=1.5,
                    popup=folium.Popup(popup_html, max_width=320),
                    tooltip=f"{cat_code.replace('_',' ').title()} — {abducted} abducted",
                ).add_to(cluster)

            cluster.add_to(m)

        # Optional heatmap overlay (abduction-weighted)
        if show_heatmap:
            from src.gis.heat_map import HeatMap, _build_weighted_points
            points = _build_weighted_points(kdf, "abducted_count")
            if points:
                plugins.HeatMap(
                    points,
                    name="Abduction Intensity Heatmap",
                    radius=18,
                    blur=12,
                    min_opacity=0.2,
                    show=False,  # hidden by default; toggle via LayerControl
                ).add_to(m)

        _add_title_html(m, title)
        folium.LayerControl(collapsed=False).add_to(m)

        log.info("Kidnapping cluster map built: %d incidents", len(kdf))
        return m

    def build_all_incidents_clusters(
        self,
        gdf:   gpd.GeoDataFrame,
        title: str = "Nigeria Insecurity Incidents — All Categories",
    ) -> folium.Map:
        """
        Build a MarkerCluster map for all incident categories.
        One cluster layer per category group, toggled via LayerControl.
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if gdf.empty:
            return m

        groups = (
            gdf["category_group"].dropna().unique()
            if "category_group" in gdf.columns
            else ["ALL"]
        )

        for group in sorted(groups):
            group_gdf = (
                gdf[gdf["category_group"] == group]
                if "category_group" in gdf.columns
                else gdf
            )
            if group_gdf.empty:
                continue

            icon_colour = CLUSTER_ICON_COLOURS.get(group, "gray")
            cluster = plugins.MarkerCluster(
                name=group.replace("_", " ").title(),
                show=True,
            )

            for _, row in group_gdf.iterrows():
                lat = _safe_float(row.get("latitude") or (row.geometry.y if row.geometry else None))
                lon = _safe_float(row.get("longitude") or (row.geometry.x if row.geometry else None))
                if lat is None or lon is None:
                    continue

                cat_code = str(row.get("category_code", ""))
                colour   = CATEGORY_COLOURS.get(cat_code, "#808080")
                popup_html = _build_incident_popup(row)

                folium.CircleMarker(
                    location=[lat, lon],
                    radius=6,
                    color=colour,
                    fill=True,
                    fill_color=colour,
                    fill_opacity=0.75,
                    weight=1,
                    popup=folium.Popup(popup_html, max_width=300),
                    tooltip=f"{cat_code.replace('_',' ').title()} — {row.get('incident_date','')}",
                ).add_to(cluster)

            cluster.add_to(m)

        _add_title_html(m, title)
        folium.LayerControl(collapsed=False).add_to(m)

        log.info("All-incidents cluster map built: %d incidents, %d groups",
                 len(gdf), len(groups))
        return m


# ---------------------------------------------------------------------------
# Popup builders
# ---------------------------------------------------------------------------

def _build_kidnap_popup(row: pd.Series) -> str:
    abducted  = int(row.get("abducted_count",   0) or 0)
    released  = int(row.get("abducted_released",0) or 0)
    escaped   = int(row.get("abducted_escaped", 0) or 0)
    killed    = int(row.get("abducted_killed",  0) or 0)
    missing   = max(0, abducted - released - escaped - killed)
    fat       = int(row.get("fatalities", 0) or 0)
    phase     = str(row.get("conflict_phase", ""))
    rel       = int(row.get("source_reliability", 0) or 0)

    missing_style = 'color:#CC0000;font-weight:bold;' if missing > 0 else ''

    return f"""
    <div style="font-family:Arial,sans-serif;font-size:12px;min-width:240px;">
        <b style="font-size:13px;">{str(row.get("category_code","")).replace("_"," ").title()}</b><br>
        <hr style="margin:4px 0;">
        <b>Date:</b> {row.get("incident_date","")}<br>
        <b>Location:</b> {row.get("lga_name","")}, {row.get("state_name","")}<br>
        <b>Phase:</b> {phase.replace("_"," ").title()}<br>
        <hr style="margin:4px 0;">
        <b>Abducted:</b> {abducted}<br>
        <b>Released:</b> {released} &nbsp;
        <b>Escaped:</b> {escaped} &nbsp;
        <b>Killed:</b> {killed}<br>
        <b style="{missing_style}">Still Missing: {missing}</b><br>
        <b>Fatalities:</b> {fat}<br>
        <hr style="margin:4px 0;">
        <b>Source Reliability:</b> {rel}/5<br>
        <small style="color:#666;">{str(row.get("description",""))[:120]}</small>
    </div>
    """


def _build_incident_popup(row: pd.Series) -> str:
    return f"""
    <div style="font-family:Arial,sans-serif;font-size:12px;min-width:220px;">
        <b>{str(row.get("category_code","")).replace("_"," ").title()}</b><br>
        <hr style="margin:4px 0;">
        <b>Date:</b> {row.get("incident_date","")}<br>
        <b>Location:</b> {row.get("lga_name","")}, {row.get("state_name","")}<br>
        <b>Phase:</b> {str(row.get("conflict_phase","")).replace("_"," ").title()}<br>
        <b>Fatalities:</b> {int(row.get("fatalities",0) or 0)}<br>
        <b>Abducted:</b> {int(row.get("abducted_count",0) or 0)}<br>
        <small style="color:#666;">{str(row.get("description",""))[:100]}</small>
    </div>
    """


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _scale_radius(value: int, max_value: float) -> float:
    """Scale a value to a marker radius between _MIN_RADIUS and _MAX_RADIUS."""
    if max_value <= 0:
        return _MIN_RADIUS
    ratio = min(value / max_value, 1.0)
    return _MIN_RADIUS + ratio * (_MAX_RADIUS - _MIN_RADIUS)


def _safe_float(val) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return f if not pd.isna(f) else None
    except (TypeError, ValueError):
        return None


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
