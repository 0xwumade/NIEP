# src/gis/__init__.py
"""
NCIP GIS Visualisation Module.

Produces self-contained HTML maps and GeoJSON exports for:
  - Animated time-evolution maps (year-by-year choropleth)
  - Hotspot migration visualisation (centroid shift tracking)
  - Kidnapping cluster maps (MarkerCluster + heatmap)
  - Terrorism spread tracking (phase-coloured point maps)
  - Phase-based layer toggling (LayerControl per conflict phase)

Public surface:
    GISDataLoader      — fetches spatial data from DB + boundaries
    ChoroMap           — LGA/state choropleth with time slider
    HeatMap            — incident density heatmap (static + animated)
    ClusterMap         — MarkerCluster for kidnapping/school abductions
    PhaseLayerMap      — phase-toggled incident layers
    HotspotMigration   — centroid-shift arrows across time windows
    MapExporter        — saves HTML + GeoJSON to data/maps/

Typical usage:
    from src.gis import GISDataLoader, ChoroMap, MapExporter

    loader = GISDataLoader()
    gdf    = loader.load_incidents()
    bounds = loader.load_boundaries(admin_level=1)

    m = ChoroMap().build(gdf, bounds, metric="incidents", freq="Y")
    MapExporter().save(m, "choropleth_annual")
"""

from .data_loader      import GISDataLoader
from .choro_map        import ChoroMap
from .heat_map         import HeatMap
from .cluster_map      import ClusterMap
from .phase_layer_map  import PhaseLayerMap
from .hotspot_migration import HotspotMigration
from .exporter         import MapExporter

__all__ = [
    "GISDataLoader",
    "ChoroMap",
    "HeatMap",
    "ClusterMap",
    "PhaseLayerMap",
    "HotspotMigration",
    "MapExporter",
]
