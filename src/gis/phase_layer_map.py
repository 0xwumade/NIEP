# src/gis/phase_layer_map.py
"""
PhaseLayerMap — phase-based layer toggling for terrorism spread tracking.

Layer design:
  One FeatureGroup per conflict phase, each containing:
    - CircleMarker points for incidents in that phase
    - Colour from PHASE_COLOURS constant
    - Popup with incident details + phase description

LayerControl allows analysts to:
  - Show/hide individual phases
  - Compare spatial footprints across phases
  - Track terrorism spread from North-East (EMERGENCE) to nationwide (MULTI_FRONT)

Terrorism spread tracking:
  - EMERGENCE (2009–2011): Borno/Yobe/Bauchi cluster
  - ESCALATION (2012–2013): expansion to Kano, Kaduna, FCT
  - PEAK (2014–2015): maximum geographic spread
  - FRAGMENTATION (2015–2016): contraction + suicide bombing shift
  - ISWAP_DOMINANCE (2016–2021): Lake Chad Basin focus
  - BANDITRY_SURGE (2020+): North-West emergence (separate layer)
  - MULTI_FRONT (2023+): nationwide spread

Each phase layer is shown/hidden independently.
Default: only PEAK and MULTI_FRONT shown on load.
"""

from __future__ import annotations

from typing import Optional

import folium
import geopandas as gpd
import pandas as pd

from src.gis.constants import (
    NIGERIA_CENTER, NIGERIA_ZOOM, DEFAULT_TILE,
    PHASE_COLOURS, CATEGORY_COLOURS,
)
from src.ingestion.normalizers.conflict_phase import (
    VALID_PHASES, get_phase_description
)
from src.gis.gis_logger import get_logger

log = get_logger("phase_layer_map")

# Phases shown by default on map load
_DEFAULT_VISIBLE_PHASES = {"PEAK", "MULTI_FRONT", "BANDITRY_SURGE"}


class PhaseLayerMap:
    """
    Builds a phase-toggled incident map for terrorism spread tracking.

    Usage:
        plm = PhaseLayerMap()
        m = plm.build(incidents_gdf)
        m = plm.build_terrorism_spread(incidents_gdf)
    """

    def build(
        self,
        gdf:              gpd.GeoDataFrame,
        title:            str            = "Nigeria Insecurity — Phase-Based Layers",
        visible_phases:   Optional[set]  = None,
        category_filter:  Optional[list] = None,
    ) -> folium.Map:
        """
        Build a map with one layer per conflict phase.

        Args:
            gdf:             Incident GeoDataFrame with 'conflict_phase' column.
            title:           Map title.
            visible_phases:  Set of phase codes shown on load.
                             Defaults to PEAK, MULTI_FRONT, BANDITRY_SURGE.
            category_filter: Optional list of category_codes to include.

        Returns:
            folium.Map with phase FeatureGroups and LayerControl.
        """
        m = folium.Map(
            location=NIGERIA_CENTER,
            zoom_start=NIGERIA_ZOOM,
            tiles=DEFAULT_TILE,
        )

        if gdf.empty:
            return m

        if visible_phases is None:
            visible_phases = _DEFAULT_VISIBLE_PHASES

        if category_filter and "category_code" in gdf.columns:
            gdf = gdf[gdf["category_code"].isin(category_filter)]

        # Phase order for LayerControl display
        phase_order = [
            "EMERGENCE", "ESCALATION", "PEAK", "FRAGMENTATION",
            "ISWAP_DOMINANCE", "JAS_COLLAPSE", "BANDITRY_SURGE", "MULTI_FRONT",
        ]

        for phase in phase_order:
            if "conflict_phase" in gdf.columns:
                phase_gdf = gdf[gdf["conflict_phase"] == phase]
            else:
                continue

            if phase_gdf.empty:
                continue

            colour  = PHASE_COLOURS.get(phase, "#808080")
            show    = phase in visible_phases
            desc    = get_phase_description(phase)
            layer   = folium.FeatureGroup(
                name=f"{phase.replace('_',' ').title()} ({len(phase_gdf)})",
                show=show,
            )

            for _, row in phase_gdf.iterrows():
                lat = _safe_float(row.get("latitude") or
                                  (row.geometry.y if row.geometry else None))
                lon = _safe_float(row.get("longitude") or
                                  (row.geometry.x if row.geometry else None))
                if lat is None or lon is None:
                    continue

                cat_code = str(row.get("category_code", ""))
                # Use category colour for fill, phase colour for border
                fill_colour   = CATEGORY_COLOURS.get(cat_code, colour)
                border_colour = colour

                popup_html = _build_phase_popup(row, phase, desc)

                folium.CircleMarker(
                    location=[lat, lon],
                    radius=5,
                    color=border_colour,
                    fill=True,
                    fill_color=fill_colour,
                    fill_opacity=0.7,
                    weight=1.5,
                    popup=folium.Popup(popup_html, max_width=300),
                    tooltip=(
                        f"{phase.replace('_',' ').title()} | "
                        f"{cat_code.replace('_',' ').title()} | "
                        f"{row.get('incident_date','')}"
                    ),
                ).add_to(layer)

            layer.add_to(m)

        _add_phase_legend(m)
        _add_title_html(m, title)
        folium.LayerControl(collapsed=False).add_to(m)

        log.info("Phase layer map built: %d incidents across %d phases",
                 len(gdf), len(phase_order))
        return m

    def build_terrorism_spread(
        self,
        gdf:   gpd.GeoDataFrame,
        title: str = "Nigeria Terrorism Spread Tracking (2009–2026)",
    ) -> folium.Map:
        """
        Build a terrorism-focused spread tracking map.

        Filters to TERRORISM and ARMED_CLASH category groups.
        Adds a convex hull overlay per phase to show geographic footprint.
        """
        terror_groups = {"TERRORISM", "ARMED_CLASH"}
        if "category_group" in gdf.columns:
            terror_gdf = gdf[gdf["category_group"].isin(terror_groups)].copy()
        else:
            terror_gdf = gdf.copy()

        m = self.build(
            terror_gdf,
            title=title,
            visible_phases={"EMERGENCE", "PEAK", "ISWAP_DOMINANCE", "MULTI_FRONT"},
        )

        # Add convex hull footprint per phase
        phase_order = [
            "EMERGENCE", "ESCALATION", "PEAK", "FRAGMENTATION",
            "ISWAP_DOMINANCE", "JAS_COLLAPSE",
        ]
        for phase in phase_order:
            if "conflict_phase" not in terror_gdf.columns:
                break
            phase_gdf = terror_gdf[terror_gdf["conflict_phase"] == phase]
            if len(phase_gdf) < 3:
                continue

            try:
                hull = phase_gdf.geometry.unary_union.convex_hull
                if hull is None or hull.is_empty:
                    continue

                colour = PHASE_COLOURS.get(phase, "#808080")
                folium.GeoJson(
                    hull.__geo_interface__,
                    name=f"{phase.replace('_',' ').title()} Footprint",
                    style_function=lambda _, c=colour: {
                        "fillColor":   c,
                        "color":       c,
                        "weight":      2,
                        "fillOpacity": 0.08,
                        "dashArray":   "5, 5",
                    },
                    show=False,  # hidden by default; toggle to compare footprints
                ).add_to(m)
            except Exception as exc:
                log.debug("Convex hull failed for phase %s: %s", phase, exc)

        log.info("Terrorism spread map built: %d incidents", len(terror_gdf))
        return m


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_phase_popup(row: pd.Series, phase: str, desc: str) -> str:
    return f"""
    <div style="font-family:Arial,sans-serif;font-size:12px;min-width:240px;">
        <b style="font-size:13px;">{str(row.get("category_code","")).replace("_"," ").title()}</b><br>
        <span style="background:{PHASE_COLOURS.get(phase,'#ccc')};
                     padding:2px 6px;border-radius:3px;font-size:11px;color:#fff;">
            {phase.replace("_"," ").title()}
        </span><br>
        <hr style="margin:4px 0;">
        <b>Date:</b> {row.get("incident_date","")}<br>
        <b>Location:</b> {row.get("lga_name","")}, {row.get("state_name","")}<br>
        <b>Fatalities:</b> {int(row.get("fatalities",0) or 0)}<br>
        <b>Abducted:</b> {int(row.get("abducted_count",0) or 0)}<br>
        <hr style="margin:4px 0;">
        <small style="color:#555;">{desc}</small>
    </div>
    """


def _add_phase_legend(m: folium.Map) -> None:
    items = "".join(
        f'<div style="display:flex;align-items:center;margin:2px 0;">'
        f'<div style="width:14px;height:14px;background:{PHASE_COLOURS.get(p,"#ccc")};'
        f'border:1px solid #999;margin-right:6px;flex-shrink:0;border-radius:50%;"></div>'
        f'<span style="font-size:11px;">{p.replace("_"," ").title()}</span>'
        f'</div>'
        for p in ["EMERGENCE","ESCALATION","PEAK","FRAGMENTATION",
                  "ISWAP_DOMINANCE","JAS_COLLAPSE","BANDITRY_SURGE","MULTI_FRONT"]
    )
    html = f"""
    <div style="position:fixed;bottom:30px;left:10px;z-index:1000;
                background:rgba(255,255,255,0.92);padding:10px;
                border-radius:4px;font-family:Arial,sans-serif;
                box-shadow:0 2px 6px rgba(0,0,0,0.3);min-width:180px;">
        <div style="font-weight:bold;font-size:12px;margin-bottom:6px;">
            Conflict Phases
        </div>
        {items}
    </div>
    """
    m.get_root().html.add_child(folium.Element(html))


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


def _safe_float(val) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        return f if not pd.isna(f) else None
    except (TypeError, ValueError):
        return None
