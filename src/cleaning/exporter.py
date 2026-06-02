# src/cleaning/exporter.py
"""
Clean Dataset Exporter.

Writes the cleaned DataFrame to one or more output formats:
  - CSV          (always produced; human-readable)
  - Parquet      (optional; columnar, efficient for analytics)
  - GeoJSON      (optional; requires latitude/longitude columns)

Output file naming convention:
  ncip_clean_{YYYY-MM-DD}_{N}records.{ext}

Output directory: data/processed/ (default, configurable)

The exporter also writes a companion metadata JSON file:
  ncip_clean_{YYYY-MM-DD}_metadata.json

Metadata includes:
  - export timestamp
  - record count
  - date range
  - quality score distribution
  - anomaly count
  - column list
  - cleaning pipeline version
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import pandas as pd

from src.cleaning.cleaning_logger import get_logger

log = get_logger("exporter")

_DEFAULT_OUTPUT_DIR = Path("data/processed")
_PIPELINE_VERSION   = "1.0.0"


class CleanDataExporter:
    """
    Exports a cleaned DataFrame to disk.

    Usage:
        exporter = CleanDataExporter(output_dir="data/processed")
        paths = exporter.export(clean_df, formats=["csv", "parquet", "geojson"])
    """

    def __init__(self, output_dir: str | Path = _DEFAULT_OUTPUT_DIR) -> None:
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)

    def export(
        self,
        df:      pd.DataFrame,
        formats: list[str] = None,
        tag:     Optional[str] = None,
    ) -> dict[str, Path]:
        """
        Export the cleaned DataFrame.

        Args:
            df:      Cleaned DataFrame (output of CleaningPipeline.run).
            formats: List of formats to export. Options: 'csv', 'parquet', 'geojson'.
                     Defaults to ['csv'].
            tag:     Optional tag appended to filenames (e.g. 'acled_2023').

        Returns:
            Dict mapping format name → output file Path.
        """
        if formats is None:
            formats = ["csv"]

        today     = date.today().isoformat()
        n         = len(df)
        stem      = f"ncip_clean_{today}_{n}records"
        if tag:
            stem = f"ncip_clean_{today}_{tag}_{n}records"

        output_paths: dict[str, Path] = {}

        for fmt in formats:
            fmt = fmt.lower().strip()
            try:
                if fmt == "csv":
                    path = self._export_csv(df, stem)
                elif fmt == "parquet":
                    path = self._export_parquet(df, stem)
                elif fmt == "geojson":
                    path = self._export_geojson(df, stem)
                else:
                    log.warning("Unknown export format '%s' — skipped", fmt)
                    continue
                output_paths[fmt] = path
                log.info("Exported %s → %s", fmt.upper(), path)
            except Exception as exc:
                log.error("Export to %s failed: %s", fmt, exc, exc_info=True)

        # Write metadata
        meta_path = self._write_metadata(df, stem, output_paths)
        output_paths["metadata"] = meta_path

        return output_paths

    # ------------------------------------------------------------------
    # Format writers
    # ------------------------------------------------------------------

    def _export_csv(self, df: pd.DataFrame, stem: str) -> Path:
        path = self._output_dir / f"{stem}.csv"
        # Convert categorical columns to string for CSV compatibility
        out = df.copy()
        for col in out.select_dtypes(include="category").columns:
            out[col] = out[col].astype(str)
        out.to_csv(path, index=False, encoding="utf-8")
        return path

    def _export_parquet(self, df: pd.DataFrame, stem: str) -> Path:
        path = self._output_dir / f"{stem}.parquet"
        df.to_parquet(path, index=False, engine="pyarrow")
        return path

    def _export_geojson(self, df: pd.DataFrame, stem: str) -> Path:
        """Export as GeoJSON FeatureCollection (RFC 7946)."""
        path = self._output_dir / f"{stem}.geojson"

        if "latitude" not in df.columns or "longitude" not in df.columns:
            raise ValueError("DataFrame must have latitude and longitude columns for GeoJSON export")

        features = []
        for _, row in df.iterrows():
            lat = row.get("latitude")
            lon = row.get("longitude")
            if pd.isna(lat) or pd.isna(lon):
                continue

            # Build properties (exclude geometry columns)
            props = {}
            for col in df.columns:
                if col in ("latitude", "longitude"):
                    continue
                val = row[col]
                if pd.isna(val):
                    props[col] = None
                elif hasattr(val, "item"):
                    props[col] = val.item()  # numpy scalar → Python native
                else:
                    props[col] = str(val) if not isinstance(val, (int, float, bool, str)) else val

            features.append({
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [float(lon), float(lat)],
                },
                "properties": props,
            })

        geojson = {
            "type": "FeatureCollection",
            "features": features,
            "metadata": {
                "generated": datetime.utcnow().isoformat() + "Z",
                "crs": "EPSG:4326",
                "feature_count": len(features),
            },
        }

        with open(path, "w", encoding="utf-8") as f:
            json.dump(geojson, f, ensure_ascii=False, default=str)

        return path

    def _write_metadata(
        self,
        df:           pd.DataFrame,
        stem:         str,
        output_paths: dict[str, Path],
    ) -> Path:
        path = self._output_dir / f"{stem}_metadata.json"

        # Date range
        date_range = {"min": None, "max": None}
        if "incident_date" in df.columns:
            dates = pd.to_datetime(df["incident_date"], errors="coerce").dropna()
            if len(dates):
                date_range = {
                    "min": dates.min().date().isoformat(),
                    "max": dates.max().date().isoformat(),
                }

        # Quality score distribution
        quality_dist: dict = {}
        if "dq_score" in df.columns:
            scores = pd.to_numeric(df["dq_score"], errors="coerce").dropna()
            if len(scores):
                quality_dist = {
                    "mean":  round(float(scores.mean()), 1),
                    "min":   int(scores.min()),
                    "max":   int(scores.max()),
                    "p25":   int(scores.quantile(0.25)),
                    "p75":   int(scores.quantile(0.75)),
                    "grade_A": int((df.get("dq_grade") == "A").sum()),
                    "grade_B": int((df.get("dq_grade") == "B").sum()),
                    "grade_C": int((df.get("dq_grade") == "C").sum()),
                    "grade_D": int((df.get("dq_grade") == "D").sum()),
                    "grade_F": int((df.get("dq_grade") == "F").sum()),
                }

        metadata = {
            "export_timestamp":   datetime.utcnow().isoformat() + "Z",
            "pipeline_version":   _PIPELINE_VERSION,
            "record_count":       len(df),
            "date_range":         date_range,
            "quality_scores":     quality_dist,
            "anomaly_count":      int(df["dq_is_anomaly"].sum()) if "dq_is_anomaly" in df.columns else 0,
            "columns":            list(df.columns),
            "output_files":       {fmt: str(p) for fmt, p in output_paths.items()},
        }

        with open(path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, default=str)

        return path
