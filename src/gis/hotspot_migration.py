# src/gis/hotspot_migration.py
"""
HotspotMigration — visualises how insecurity hotspots shift over time.

Approach:
  1. Divide the full timeline into configurable time windows
     (default: 2-year windows → 2009–2010, 2011–2012, ..., 2025–2026)
  2. For each window, compute the weighted centroid of all incidents
     (weighted by fatalities + abducted_count)
  3. Draw arrows (PolyLine with arrowhead) connecting consecutive centroids
  4. Draw a circle at each centroid sized by incident count in that window
  5. Optionally draw top-N hotspot LGA centroids per window

This produces a "migration trail" showing how the centre of gravity
of insecurity has shifted — e.g. from Borno (2009–2015) toward
Zamfara/Katsina (2020+).

Separate migration trails can be drawn per category group:
  - TERRORISM trail: North-East → Lake Chad Basin
  - BANDITRY trail:  North-West emergence and spread
  - KIDNAPPING trail: nationwide diffusion

Arrow rendering:
  Folium does not natively support arrowheads on polylines.
  We use a PolyLine with a custom DivIcon at the midpoint to simulate
  a directional arrow.  For production use, folium.plugins.AntPath
  provides animated flowing arrows.
"""

from __future__ import annotations

from typing import Optional

import folium
import folium.plugins as plugins
import geopandas as gpd
import numpy as np
import pandas as pd

from src.gis.constants import (
    NIGERIA_CENTER, NIGERIA_ZOOM, DEFAULT_TILE,
    MACRO_GROUP_COLOURS, PHASE_COLOURS,
)
from src.gis.gis_logger import get_logger

log = get_logger("hotspot_migration")


class HotspotMigration:
    """
    Visualises hotspot migration across time windows.

    Usage:
        hm = HotspotMigration()
        m = hm.build(incidents_gdf, window_years=2)
        m = hm.build_by_category_group(incidents_gdf, window_years=3)
    """

    def build(
        self,
        gdf:          gpd.GeoDataFrame,
        window_years: int  = 2,
        weight_by:    str  = "fatalities",   # "fatalities" | "abducted_count" | "incidents"
        title:        str  = "Nigeria Insecurity Hotspot Migration",
        top_n_lgas:   int  = 5,
    ) -> folium.Map:
        """
        Build a hotspot migration map showing centroid shift over time.

        Args:
            gdf:          Incident GeoDataFrame.
            window_years: Size of each time window in years.
            weight_by:    Column used to weight the centroid calculation.
            title:        Map title.
            top_n_lgas:   Number of top hotspot LGAs to mark per window.

        Returns:
            folium.Map with migration trail and hotspot markers.
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if gdf.empty or "year" not in gdf.columns:
            return m

        windows = _build_time_windows(gdf, window_years)
        centroids = []

        for (start_yr, end_yr), window_gdf in windows.items():
            if window_gdf.empty:
                continue

            centroid = _weighted_centroid(window_gdf, weight_by)
            if centroid is None:
                continue

            n_incidents = len(window_gdf)
            radius = max(8, min(30, n_incidents / 50))

            centroids.append({
                "label":      f"{start_yr}–{end_yr}",
                "lat":        centroid[0],
                "lon":        centroid[1],
                "incidents":  n_incidents,
                "fatalities": int(window_gdf["fatalities"].sum()) if "fatalities" in window_gdf.columns else 0,
                "radius":     radius,
            })

            # Top-N hotspot LGAs for this window
            if "lga_name" in window_gdf.columns:
                top_lgas = (
                    window_gdf.groupby(["lga_name","state_name"])
                    .agg(incidents=("incident_id","count"))
                    .nlargest(top_n_lgas, "incidents")
                    .reset_index()
                )
                for _, lga_row in top_lgas.iterrows():
                    lga_gdf = window_gdf[window_gdf["lga_name"] == lga_row["lga_name"]]
                    lga_lat = lga_gdf["latitude"].mean() if "latitude" in lga_gdf.columns else None
                    lga_lon = lga_gdf["longitude"].mean() if "longitude" in lga_gdf.columns else None
                    if lga_lat is None or pd.isna(lga_lat):
                        continue
                    folium.CircleMarker(
                        location=[lga_lat, lga_lon],
                        radius=4,
                        color="#333333",
                        fill=True,
                        fill_color="#FFFF00",
                        fill_opacity=0.6,
                        weight=1,
                        tooltip=(
                            f"{lga_row['lga_name']}, {lga_row['state_name']} "
                            f"({start_yr}–{end_yr}): {lga_row['incidents']} incidents"
                        ),
                    ).add_to(m)

        # Draw migration trail
        if len(centroids) >= 2:
            _draw_migration_trail(m, centroids)

        # Draw centroid markers
        for i, c in enumerate(centroids):
            colour = _window_colour(i, len(centroids))
            folium.CircleMarker(
                location=[c["lat"], c["lon"]],
                radius=c["radius"],
                color="#000000",
                fill=True,
                fill_color=colour,
                fill_opacity=0.85,
                weight=2,
                popup=folium.Popup(
                    f"<b>{c['label']}</b><br>"
                    f"Incidents: {c['incidents']}<br>"
                    f"Fatalities: {c['fatalities']}<br>"
                    f"Centroid: {c['lat']:.3f}°N, {c['lon']:.3f}°E",
                    max_width=200,
                ),
                tooltip=f"{c['label']}: {c['incidents']} incidents",
            ).add_to(m)

            # Window label
            folium.Marker(
                location=[c["lat"] + 0.15, c["lon"]],
                icon=folium.DivIcon(
                    html=f'<div style="font-size:10px;font-weight:bold;'
                         f'color:#000;white-space:nowrap;">{c["label"]}</div>',
                    icon_size=(60, 20),
                    icon_anchor=(30, 0),
                ),
            ).add_to(m)

        _add_title_html(m, title)
        log.info("Hotspot migration map built: %d windows", len(centroids))
        return m

    def build_by_category_group(
        self,
        gdf:          gpd.GeoDataFrame,
        window_years: int = 3,
        title:        str = "Nigeria Insecurity Migration by Category Group",
    ) -> folium.Map:
        """
        Build separate migration trails per category group on one map.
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
            else []
        )

        for group in sorted(groups):
            group_gdf = gdf[gdf["category_group"] == group]
            if len(group_gdf) < 10:
                continue

            windows   = _build_time_windows(group_gdf, window_years)
            centroids = []
            colour    = MACRO_GROUP_COLOURS.get(group, "#808080")

            for (start_yr, end_yr), window_gdf in windows.items():
                if window_gdf.empty:
                    continue
                centroid = _weighted_centroid(window_gdf, "fatalities")
                if centroid is None:
                    continue
                centroids.append({
                    "label":     f"{start_yr}–{end_yr}",
                    "lat":       centroid[0],
                    "lon":       centroid[1],
                    "incidents": len(window_gdf),
                })

            if len(centroids) < 2:
                continue

            # Draw trail for this group
            coords = [[c["lat"], c["lon"]] for c in centroids]
            plugins.AntPath(
                locations=coords,
                color=colour,
                weight=3,
                opacity=0.8,
                delay=800,
                dash_array=[10, 20],
                name=f"{group.replace('_',' ').title()} Migration",
            ).add_to(m)

            # Endpoint marker
            last = centroids[-1]
            folium.CircleMarker(
                location=[last["lat"], last["lon"]],
                radius=8,
                color=colour,
                fill=True,
                fill_color=colour,
                fill_opacity=0.9,
                weight=2,
                tooltip=f"{group}: current centroid",
            ).add_to(m)

        _add_title_html(m, title)
        folium.LayerControl(collapsed=False).add_to(m)

        log.info("Category group migration map built: %d groups", len(groups))
        return m


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_time_windows(
    gdf:          gpd.GeoDataFrame,
    window_years: int,
) -> dict[tuple[int, int], gpd.GeoDataFrame]:
    """Partition incidents into consecutive year windows."""
    if "year" not in gdf.columns:
        return {}
    years = sorted(gdf["year"].dropna().unique().astype(int))
    if not years:
        return {}
    min_yr, max_yr = min(years), max(years)
    windows = {}
    start = min_yr
    while start <= max_yr:
        end = start + window_years - 1
        mask = (gdf["year"] >= start) & (gdf["year"] <= end)
        windows[(start, end)] = gdf[mask]
        start += window_years
    return windows


def _weighted_centroid(
    gdf:       gpd.GeoDataFrame,
    weight_by: str,
) -> Optional[tuple[float, float]]:
    """Compute the weighted centroid of incident points."""
    lat_col = "latitude"  if "latitude"  in gdf.columns else None
    lon_col = "longitude" if "longitude" in gdf.columns else None

    if lat_col is None:
        if gdf.geometry is not None and not gdf.geometry.is_empty.all():
            lats = gdf.geometry.y.dropna()
            lons = gdf.geometry.x.dropna()
            if len(lats) == 0:
                return None
            return float(lats.mean()), float(lons.mean())
        return None

    df = gdf[[lat_col, lon_col]].copy()
    df = df.dropna()
    if df.empty:
        return None

    if weight_by in gdf.columns:
        weights = pd.to_numeric(gdf.loc[df.index, weight_by], errors="coerce").fillna(1.0)
        weights = weights.clip(lower=1.0)
    else:
        weights = pd.Series(1.0, index=df.index)

    total_w = weights.sum()
    if total_w == 0:
        return None

    lat = float((df[lat_col] * weights).sum() / total_w)
    lon = float((df[lon_col] * weights).sum() / total_w)
    return lat, lon


def _draw_migration_trail(m: folium.Map, centroids: list[dict]) -> None:
    """Draw an animated AntPath trail connecting centroids in order."""
    coords = [[c["lat"], c["lon"]] for c in centroids]
    plugins.AntPath(
        locations=coords,
        color="#CC0000",
        weight=3,
        opacity=0.7,
        delay=1000,
        dash_array=[10, 20],
        name="Migration Trail",
    ).add_to(m)


def _window_colour(index: int, total: int) -> str:
    """Interpolate from yellow (early) to dark red (recent)."""
    ratio = index / max(total - 1, 1)
    r = int(255)
    g = int(255 * (1 - ratio))
    b = 0
    return f"#{r:02X}{g:02X}{b:02X}"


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
