# src/gis/data_loader.py
"""
GISDataLoader — fetches spatial data from the database and boundary files.

Responsibilities:
  - Load incident point data as a GeoPandas GeoDataFrame (POINT geometry)
  - Load Nigerian state/LGA boundary polygons as GeoDataFrame (MULTIPOLYGON)
  - Merge incident aggregations onto boundary GeoDataFrames for choropleth
  - Load pre-cleaned CSV/Parquet files from data/processed/ as fallback
  - Spatial join: assign incidents to LGA/state polygons

All geometry is in EPSG:4326 (WGS84) — matches the DB schema.

Performance:
  - Boundary data is cached in memory after first load (small, stable)
  - Incident data is loaded with column projection (only needed columns)
  - Large datasets are chunked via SQL LIMIT/OFFSET when needed
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point
from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.storage.db import get_engine
from src.gis.gis_logger import get_logger

log = get_logger("data_loader")

# In-memory boundary cache (loaded once per process)
_BOUNDARY_CACHE: dict[int, gpd.GeoDataFrame] = {}

# Nigeria EPSG
_CRS = "EPSG:4326"


class GISDataLoader:
    """
    Loads spatial data for GIS visualisation.

    Usage:
        loader = GISDataLoader()
        incidents_gdf = loader.load_incidents(date_from="2014-01-01", date_to="2015-12-31")
        state_gdf     = loader.load_boundaries(admin_level=1)
        merged_gdf    = loader.merge_incidents_to_boundaries(incidents_gdf, state_gdf, metric="incidents")
    """

    def __init__(self, engine: Optional[Engine] = None) -> None:
        self._engine = engine or get_engine(role="analytics")

    # ------------------------------------------------------------------
    # Incident point data
    # ------------------------------------------------------------------

    def load_incidents(
        self,
        date_from:      str            = "2009-07-26",
        date_to:        str            = "2026-12-31",
        category_codes: Optional[list] = None,
        states:         Optional[list] = None,
        columns:        Optional[list] = None,
        limit:          Optional[int]  = None,
    ) -> gpd.GeoDataFrame:
        """
        Load incident records as a GeoDataFrame with POINT geometry.

        Returns GeoDataFrame with columns:
            incident_id | incident_date | year | month | category_code
            | category_group | state_name | lga_name | geopolitical_zone
            | fatalities | injured | abducted_count | source_reliability
            | conflict_phase | latitude | longitude | geometry (POINT)

        The conflict_phase is extracted from the notes "[phase:X]" tag.
        """
        sql = text("""
            SELECT
                i.incident_id::TEXT,
                i.incident_date,
                EXTRACT(YEAR  FROM i.incident_date)::INT    AS year,
                EXTRACT(MONTH FROM i.incident_date)::INT    AS month,
                c.category_code,
                c.category_group,
                i.state_name,
                i.lga_name,
                i.geopolitical_zone,
                i.fatalities,
                i.injured,
                i.abducted_count,
                i.source_reliability,
                COALESCE(
                    SUBSTRING(i.notes FROM '\\[phase:([A-Z_]+)\\]'),
                    'UNKNOWN'
                )                                           AS conflict_phase,
                l.latitude::FLOAT,
                l.longitude::FLOAT
            FROM ncip.incidents i
            JOIN ncip.incident_categories c ON c.category_id = i.category_id
            JOIN ncip.locations           l ON l.location_id = i.location_id
            WHERE i.is_duplicate = FALSE
              AND i.incident_date BETWEEN :date_from AND :date_to
              AND (:category_codes IS NULL OR c.category_code = ANY(:category_codes))
              AND (:states IS NULL         OR i.state_name    = ANY(:states))
            ORDER BY i.incident_date
        """ + (f" LIMIT {int(limit)}" if limit else ""))

        try:
            with self._engine.connect() as conn:
                result = conn.execute(sql, {
                    "date_from":      date_from,
                    "date_to":        date_to,
                    "category_codes": category_codes,
                    "states":         states,
                })
                rows = result.fetchall()
                cols = list(result.keys())

            df = pd.DataFrame(rows, columns=cols)
            if df.empty:
                log.warning("No incidents found for date range %s – %s", date_from, date_to)
                return gpd.GeoDataFrame(columns=cols + ["geometry"], crs=_CRS)

            # Build geometry from lat/lon
            geometry = [
                Point(row["longitude"], row["latitude"])
                for _, row in df.iterrows()
            ]
            gdf = gpd.GeoDataFrame(df, geometry=geometry, crs=_CRS)
            log.info("Loaded %d incident points (%s – %s)", len(gdf), date_from, date_to)
            return gdf

        except Exception as exc:
            log.error("Failed to load incidents: %s", exc, exc_info=True)
            return gpd.GeoDataFrame(crs=_CRS)

    def load_incidents_from_file(self, path: str | Path) -> gpd.GeoDataFrame:
        """
        Load incidents from a cleaned CSV or Parquet file (DB fallback).
        Expects latitude and longitude columns.
        """
        path = Path(path)
        if path.suffix == ".parquet":
            df = pd.read_parquet(path)
        else:
            df = pd.read_csv(path, dtype={"incident_id": str})

        df["latitude"]  = pd.to_numeric(df["latitude"],  errors="coerce")
        df["longitude"] = pd.to_numeric(df["longitude"], errors="coerce")
        df = df.dropna(subset=["latitude", "longitude"])

        geometry = [Point(row["longitude"], row["latitude"]) for _, row in df.iterrows()]
        gdf = gpd.GeoDataFrame(df, geometry=geometry, crs=_CRS)
        log.info("Loaded %d incidents from file: %s", len(gdf), path.name)
        return gdf

    # ------------------------------------------------------------------
    # Boundary polygons
    # ------------------------------------------------------------------

    def load_boundaries(
        self,
        admin_level: int = 1,   # 1 = state, 2 = LGA
    ) -> gpd.GeoDataFrame:
        """
        Load Nigerian administrative boundary polygons from the database.

        Returns GeoDataFrame with columns:
            boundary_id | boundary_name | parent_name | geopolitical_zone
            | area_km2 | geometry (MULTIPOLYGON)

        Results are cached in memory after first load.
        """
        if admin_level in _BOUNDARY_CACHE:
            return _BOUNDARY_CACHE[admin_level].copy()

        sql = text("""
            SELECT
                boundary_id,
                boundary_name,
                parent_name,
                geopolitical_zone,
                area_km2,
                ST_AsGeoJSON(geom)::TEXT    AS geom_json
            FROM ncip.boundaries
            WHERE admin_level = :level
            ORDER BY boundary_name
        """)

        try:
            with self._engine.connect() as conn:
                result = conn.execute(sql, {"level": admin_level})
                rows   = result.fetchall()
                cols   = list(result.keys())

            df = pd.DataFrame(rows, columns=cols)
            if df.empty:
                log.warning("No boundaries found for admin_level=%d", admin_level)
                return gpd.GeoDataFrame(crs=_CRS)

            # Parse GeoJSON geometry strings
            import json
            from shapely.geometry import shape
            df["geometry"] = df["geom_json"].apply(
                lambda g: shape(json.loads(g)) if g else None
            )
            df = df.drop(columns=["geom_json"])
            gdf = gpd.GeoDataFrame(df, geometry="geometry", crs=_CRS)

            _BOUNDARY_CACHE[admin_level] = gdf
            log.info("Loaded %d boundaries (admin_level=%d)", len(gdf), admin_level)
            return gdf.copy()

        except Exception as exc:
            log.error("Failed to load boundaries: %s", exc, exc_info=True)
            return gpd.GeoDataFrame(crs=_CRS)

    def load_boundaries_from_file(self, path: str | Path) -> gpd.GeoDataFrame:
        """
        Load boundaries from a GeoJSON or Shapefile (DB fallback).
        Used when the database is not available.
        """
        path = Path(path)
        gdf = gpd.read_file(str(path))
        if gdf.crs is None:
            gdf = gdf.set_crs(_CRS)
        elif str(gdf.crs) != _CRS:
            gdf = gdf.to_crs(_CRS)
        log.info("Loaded %d boundaries from file: %s", len(gdf), path.name)
        return gdf

    # ------------------------------------------------------------------
    # Aggregation helpers
    # ------------------------------------------------------------------

    def aggregate_by_boundary(
        self,
        incidents_gdf:  gpd.GeoDataFrame,
        boundaries_gdf: gpd.GeoDataFrame,
        boundary_name_col: str = "boundary_name",
        metric:         str   = "incidents",
        year:           Optional[int] = None,
        category_codes: Optional[list] = None,
    ) -> gpd.GeoDataFrame:
        """
        Aggregate incident counts onto boundary polygons.

        Returns boundaries_gdf with added columns:
            incidents | fatalities | abducted_count | [metric]_normalised

        Used by ChoroMap to build choropleth layers.
        """
        df = incidents_gdf.copy()

        if year is not None:
            df = df[df["year"] == year]
        if category_codes:
            df = df[df["category_code"].isin(category_codes)]

        if df.empty:
            result = boundaries_gdf.copy()
            result["incidents"]     = 0
            result["fatalities"]    = 0
            result["abducted_count"]= 0
            return result

        # Aggregate by state or LGA name
        join_col = "state_name" if "state_name" in df.columns else "lga_name"
        agg = (
            df.groupby(join_col)
            .agg(
                incidents     = ("incident_id", "count"),
                fatalities    = ("fatalities",  "sum"),
                abducted_count= ("abducted_count","sum"),
            )
            .reset_index()
            .rename(columns={join_col: boundary_name_col})
        )

        result = boundaries_gdf.merge(agg, on=boundary_name_col, how="left")
        result[["incidents","fatalities","abducted_count"]] = (
            result[["incidents","fatalities","abducted_count"]].fillna(0).astype(int)
        )

        # Normalise metric for choropleth colour scale
        col = metric if metric in result.columns else "incidents"
        max_val = result[col].max()
        result[f"{col}_normalised"] = (
            result[col] / max_val if max_val > 0 else 0
        ).round(4)

        return result

    def build_annual_snapshots(
        self,
        incidents_gdf:  gpd.GeoDataFrame,
        boundaries_gdf: gpd.GeoDataFrame,
        metric:         str = "incidents",
        boundary_name_col: str = "boundary_name",
    ) -> dict[int, gpd.GeoDataFrame]:
        """
        Build a dict of {year: aggregated_gdf} for time-slider animation.

        Each value is a boundaries GeoDataFrame with incident counts
        for that year merged in.  Used by ChoroMap.build_animated().
        """
        years = sorted(incidents_gdf["year"].dropna().unique().astype(int))
        snapshots: dict[int, gpd.GeoDataFrame] = {}
        for year in years:
            snapshots[year] = self.aggregate_by_boundary(
                incidents_gdf, boundaries_gdf,
                boundary_name_col=boundary_name_col,
                metric=metric,
                year=year,
            )
        log.info("Built %d annual snapshots (%d – %d)", len(snapshots),
                 min(years) if years else 0, max(years) if years else 0)
        return snapshots
