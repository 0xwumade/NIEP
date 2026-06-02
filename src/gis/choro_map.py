# src/gis/choro_map.py
"""
ChoroMap — LGA/state choropleth maps with time-slider animation.

Two modes:
  1. Static choropleth  — single time window, one metric
  2. Animated choropleth — year-by-year frames using folium.plugins.TimeSliderChoropleth

The animated map uses TimeSliderChoropleth which accepts a GeoJSON
FeatureCollection where each feature has a styledict keyed by Unix
timestamp.  This allows the browser to animate through years without
reloading the page.

Layer design:
  - Base layer: CartoDB Positron (clean, light background)
  - Choropleth layer: YlOrRd colour scale (incidents), Reds (fatalities),
    Purples (abductions)
  - Tooltip: boundary name, incident count, fatalities, abducted
  - Legend: colour scale with min/max labels
  - Phase annotation: vertical line markers on the time slider
    (not natively supported by Folium — implemented as JS injection)
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Optional

import branca.colormap as cm
import folium
import folium.plugins as plugins
import geopandas as gpd
import pandas as pd

from src.gis.constants import (
    NIGERIA_CENTER, NIGERIA_ZOOM, DEFAULT_TILE,
    CHOROPLETH_COLORMAP, FATALITY_COLORMAP, ABDUCTION_COLORMAP,
)
from src.gis.gis_logger import get_logger

log = get_logger("choro_map")

_METRIC_COLORMAPS = {
    "incidents":      CHOROPLETH_COLORMAP,
    "fatalities":     FATALITY_COLORMAP,
    "abducted_count": ABDUCTION_COLORMAP,
}

_METRIC_LABELS = {
    "incidents":      "Incidents",
    "fatalities":     "Fatalities",
    "abducted_count": "Persons Abducted",
}


class ChoroMap:
    """
    Builds choropleth maps from aggregated boundary GeoDataFrames.

    Usage:
        choro = ChoroMap()

        # Static map for a single year
        m = choro.build_static(agg_gdf, metric="incidents", year=2014)

        # Animated map with time slider (2009–2026)
        m = choro.build_animated(snapshots_dict, metric="incidents")
    """

    def build_static(
        self,
        agg_gdf:    gpd.GeoDataFrame,
        metric:     str = "incidents",
        year:       Optional[int] = None,
        title:      str = "",
        boundary_name_col: str = "boundary_name",
    ) -> folium.Map:
        """
        Build a static choropleth map for a single time window.

        Args:
            agg_gdf:   Boundaries GeoDataFrame with aggregated metric column.
            metric:    Column to visualise ('incidents', 'fatalities', 'abducted_count').
            year:      Year label for the map title.
            title:     Map title string.
            boundary_name_col: Column containing boundary names for tooltip.

        Returns:
            folium.Map object (call .save(path) to write HTML).
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if agg_gdf.empty or metric not in agg_gdf.columns:
            log.warning("Empty GeoDataFrame or missing metric '%s'", metric)
            return m

        # Build colour scale
        values = agg_gdf[metric].fillna(0)
        vmin, vmax = float(values.min()), float(values.max())
        if vmax == 0:
            vmax = 1.0

        colormap = cm.linear.__dict__.get(
            _METRIC_COLORMAPS.get(metric, CHOROPLETH_COLORMAP),
            cm.linear.YlOrRd_09
        ).scale(vmin, vmax)
        colormap.caption = _METRIC_LABELS.get(metric, metric)

        # GeoJSON layer with style function
        geojson_data = json.loads(agg_gdf.to_json())

        def style_fn(feature):
            val = feature["properties"].get(metric, 0) or 0
            return {
                "fillColor":   colormap(val),
                "color":       "#555555",
                "weight":      0.8,
                "fillOpacity": 0.75,
            }

        tooltip_fields = [boundary_name_col, metric, "fatalities", "abducted_count"]
        tooltip_aliases = [
            "Area:", _METRIC_LABELS.get(metric, metric) + ":",
            "Fatalities:", "Abducted:"
        ]
        # Only include fields that exist
        tooltip_fields  = [f for f in tooltip_fields  if f in agg_gdf.columns]
        tooltip_aliases = tooltip_aliases[:len(tooltip_fields)]

        folium.GeoJson(
            geojson_data,
            name=f"{_METRIC_LABELS.get(metric, metric)} {year or ''}".strip(),
            style_function=style_fn,
            tooltip=folium.GeoJsonTooltip(
                fields=tooltip_fields,
                aliases=tooltip_aliases,
                localize=True,
                sticky=False,
            ),
        ).add_to(m)

        colormap.add_to(m)

        # Title
        title_str = title or f"Nigeria Insecurity — {_METRIC_LABELS.get(metric, metric)}"
        if year:
            title_str += f" ({year})"
        _add_title(m, title_str)

        folium.LayerControl().add_to(m)
        log.info("Static choropleth built: metric=%s, year=%s, features=%d",
                 metric, year, len(agg_gdf))
        return m

    def build_animated(
        self,
        snapshots:  dict[int, gpd.GeoDataFrame],
        metric:     str = "incidents",
        boundary_name_col: str = "boundary_name",
        title:      str = "Nigeria Insecurity Evolution 2009–2026",
    ) -> folium.Map:
        """
        Build an animated choropleth with a time slider (year-by-year).

        Uses folium.plugins.TimeSliderChoropleth which renders all years
        client-side and animates via a JavaScript time slider.

        Args:
            snapshots: Dict {year: aggregated_gdf} from GISDataLoader.build_annual_snapshots()
            metric:    Column to animate.
            boundary_name_col: Column for boundary names.
            title:     Map title.

        Returns:
            folium.Map with embedded TimeSliderChoropleth.
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if not snapshots:
            log.warning("No snapshots provided for animated choropleth")
            return m

        # Build global colour scale across all years
        all_values = pd.concat(
            [gdf[metric].fillna(0) for gdf in snapshots.values() if metric in gdf.columns]
        )
        vmin = float(all_values.min())
        vmax = float(all_values.max()) or 1.0

        colormap = cm.linear.__dict__.get(
            _METRIC_COLORMAPS.get(metric, CHOROPLETH_COLORMAP),
            cm.linear.YlOrRd_09
        ).scale(vmin, vmax)
        colormap.caption = _METRIC_LABELS.get(metric, metric)

        # Build styledict: {feature_id: {unix_timestamp: {color, opacity}}}
        # TimeSliderChoropleth requires features to have consistent IDs across years.
        # We use boundary_name as the feature ID.
        first_gdf = next(iter(snapshots.values()))
        geojson_data = json.loads(first_gdf.to_json())

        # Assign stable feature IDs from boundary names
        for feat in geojson_data["features"]:
            feat["id"] = feat["properties"].get(boundary_name_col, "unknown")

        styledict: dict[str, dict] = {}
        for year, gdf in sorted(snapshots.items()):
            # Jan 1 of each year as Unix timestamp
            ts = int(datetime(year, 1, 1).timestamp())
            for _, row in gdf.iterrows():
                fid = str(row.get(boundary_name_col, "unknown"))
                val = float(row.get(metric, 0) or 0)
                colour = colormap(val)
                if fid not in styledict:
                    styledict[fid] = {}
                styledict[fid][ts] = {
                    "color":   colour,
                    "opacity": 0.8,
                }

        plugins.TimeSliderChoropleth(
            data=json.dumps(geojson_data),
            styledict=styledict,
            name=f"Animated {_METRIC_LABELS.get(metric, metric)}",
        ).add_to(m)

        colormap.add_to(m)
        _add_title(m, title)
        _add_phase_annotations(m)
        folium.LayerControl().add_to(m)

        log.info("Animated choropleth built: metric=%s, years=%d",
                 metric, len(snapshots))
        return m


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _add_title(m: folium.Map, title: str) -> None:
    """Inject a floating title box into the map HTML."""
    title_html = f"""
    <div style="position: fixed; top: 10px; left: 50%; transform: translateX(-50%);
                z-index: 1000; background: rgba(255,255,255,0.9);
                padding: 8px 16px; border-radius: 4px;
                font-family: Arial, sans-serif; font-size: 14px; font-weight: bold;
                box-shadow: 0 2px 6px rgba(0,0,0,0.3);">
        {title}
    </div>
    """
    m.get_root().html.add_child(folium.Element(title_html))


def _add_phase_annotations(m: folium.Map) -> None:
    """
    Inject a phase legend into the map.
    Shows the 8 conflict phases with their colour codes.
    """
    from src.gis.constants import PHASE_COLOURS
    from src.ingestion.normalizers.conflict_phase import get_phase_description

    items = "".join(
        f'<div style="display:flex;align-items:center;margin:2px 0;">'
        f'<div style="width:14px;height:14px;background:{colour};'
        f'border:1px solid #999;margin-right:6px;flex-shrink:0;"></div>'
        f'<span style="font-size:11px;">{phase.replace("_"," ").title()}</span>'
        f'</div>'
        for phase, colour in PHASE_COLOURS.items()
        if phase != "UNKNOWN"
    )
    legend_html = f"""
    <div style="position: fixed; bottom: 30px; left: 10px; z-index: 1000;
                background: rgba(255,255,255,0.92); padding: 10px;
                border-radius: 4px; font-family: Arial, sans-serif;
                box-shadow: 0 2px 6px rgba(0,0,0,0.3); min-width: 180px;">
        <div style="font-weight:bold;font-size:12px;margin-bottom:6px;">
            Conflict Phases
        </div>
        {items}
    </div>
    """
    m.get_root().html.add_child(folium.Element(legend_html))
