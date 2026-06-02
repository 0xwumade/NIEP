# src/gis/exporter.py
"""
MapExporter — saves Folium maps to HTML and GeoDataFrames to GeoJSON/Shapefile.

Output directory: data/maps/ (HTML) and data/maps/geojson/ (GeoJSON)

File naming convention:
  ncip_{map_type}_{YYYY-MM-DD}.html
  ncip_{map_type}_{YYYY-MM-DD}.geojson

The exporter also writes a manifest JSON listing all produced files.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import folium
import geopandas as gpd

from src.gis.constants import MAP_OUTPUT_DIR, GEOJSON_OUTPUT_DIR
from src.gis.gis_logger import get_logger

log = get_logger("exporter")


class MapExporter:
    """
    Saves Folium maps and GeoDataFrames to disk.

    Usage:
        exporter = MapExporter()
        path = exporter.save_map(m, "choropleth_annual")
        path = exporter.save_geojson(gdf, "incidents_2014")
    """

    def __init__(
        self,
        map_dir:     str | Path = MAP_OUTPUT_DIR,
        geojson_dir: str | Path = GEOJSON_OUTPUT_DIR,
    ) -> None:
        self._map_dir     = Path(map_dir)
        self._geojson_dir = Path(geojson_dir)
        self._map_dir.mkdir(parents=True, exist_ok=True)
        self._geojson_dir.mkdir(parents=True, exist_ok=True)
        self._manifest: list[dict] = []

    def save_map(
        self,
        m:        folium.Map,
        map_type: str,
        tag:      Optional[str] = None,
    ) -> Path:
        """
        Save a Folium map as a self-contained HTML file.

        Args:
            m:        folium.Map object.
            map_type: Short descriptor (e.g. 'choropleth_annual', 'heatmap_animated').
            tag:      Optional extra tag appended to filename.

        Returns:
            Path to the saved HTML file.
        """
        today    = date.today().isoformat()
        filename = f"ncip_{map_type}_{today}"
        if tag:
            filename += f"_{tag}"
        filename += ".html"

        path = self._map_dir / filename
        m.save(str(path))

        self._manifest.append({
            "type":      "html_map",
            "map_type":  map_type,
            "path":      str(path),
            "saved_at":  datetime.now(timezone.utc).isoformat(),
        })

        log.info("Map saved: %s", path)
        return path

    def save_geojson(
        self,
        gdf:      gpd.GeoDataFrame,
        name:     str,
        tag:      Optional[str] = None,
    ) -> Path:
        """
        Save a GeoDataFrame as a GeoJSON file (RFC 7946, EPSG:4326).

        Args:
            gdf:  GeoDataFrame to export.
            name: Short descriptor.
            tag:  Optional extra tag.

        Returns:
            Path to the saved GeoJSON file.
        """
        today    = date.today().isoformat()
        filename = f"ncip_{name}_{today}"
        if tag:
            filename += f"_{tag}"
        filename += ".geojson"

        path = self._geojson_dir / filename

        # Ensure CRS is WGS84
        if gdf.crs is not None and str(gdf.crs) != "EPSG:4326":
            gdf = gdf.to_crs("EPSG:4326")

        gdf.to_file(str(path), driver="GeoJSON")

        self._manifest.append({
            "type":     "geojson",
            "name":     name,
            "path":     str(path),
            "features": len(gdf),
            "saved_at": datetime.now(timezone.utc).isoformat(),
        })

        log.info("GeoJSON saved: %s (%d features)", path, len(gdf))
        return path

    def save_shapefile(
        self,
        gdf:  gpd.GeoDataFrame,
        name: str,
    ) -> Path:
        """
        Save a GeoDataFrame as an ESRI Shapefile (QGIS-compatible).
        Includes companion .prj file with WGS84 CRS definition.
        """
        today = date.today().isoformat()
        out_dir = self._geojson_dir / f"ncip_{name}_{today}"
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"ncip_{name}.shp"

        if gdf.crs is not None and str(gdf.crs) != "EPSG:4326":
            gdf = gdf.to_crs("EPSG:4326")

        gdf.to_file(str(path), driver="ESRI Shapefile")
        log.info("Shapefile saved: %s", path)
        return path

    def write_manifest(self) -> Path:
        """Write a JSON manifest of all exported files."""
        path = self._map_dir / "export_manifest.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "generated_at": datetime.now(timezone.utc).isoformat(),
                    "exports":      self._manifest,
                },
                f, indent=2, default=str,
            )
        log.info("Manifest written: %s (%d entries)", path, len(self._manifest))
        return path
