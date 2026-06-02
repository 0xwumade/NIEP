# src/ingestion/extractors/base.py
"""
Abstract base class for all source-specific extractors.

Each extractor is responsible for:
  1. Reading a raw file (CSV, Excel, GeoJSON) into a Pandas DataFrame.
  2. Mapping source-specific column names to NormalizedRecord fields.
  3. Yielding NormalizedRecord objects one at a time.

The extractor does NOT validate, deduplicate, or write to the database.
Those responsibilities belong to the Validator and Loader stages.

Subclasses must implement:
  - SOURCE_CODE: str  — matches ncip.sources.source_code
  - extract(file_path) → Iterator[NormalizedRecord | RejectedRecord]
"""

from __future__ import annotations

import abc
from pathlib import Path
from typing import Iterator, Union

import pandas as pd

from src.ingestion.models import NormalizedRecord, RejectedRecord, RejectionReason
from src.ingestion.pipeline_logger import get_logger


class BaseExtractor(abc.ABC):
    """Abstract base for all NCIP data extractors."""

    SOURCE_CODE: str = "MANUAL"   # override in subclass

    def __init__(self) -> None:
        self.log = get_logger(self.__class__.__name__)

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------

    @abc.abstractmethod
    def extract(
        self, file_path: Path
    ) -> Iterator[Union[NormalizedRecord, RejectedRecord]]:
        """
        Read file_path and yield NormalizedRecord or RejectedRecord objects.

        Must handle file-level errors by yielding a RejectedRecord with
        reason=FILE_ERROR and then returning (not raising).
        """

    # ------------------------------------------------------------------
    # Shared helpers available to all subclasses
    # ------------------------------------------------------------------

    def _read_file(self, file_path: Path) -> pd.DataFrame | None:
        """
        Read CSV, Excel, or GeoJSON into a DataFrame.
        Returns None and logs on failure (caller yields FILE_ERROR).
        """
        suffix = file_path.suffix.lower()
        try:
            if suffix == ".csv":
                return pd.read_csv(file_path, dtype=str, keep_default_na=False)
            elif suffix in (".xlsx", ".xls"):
                return pd.read_excel(file_path, dtype=str, keep_default_na=False)
            elif suffix == ".json" or suffix == ".geojson":
                return self._read_geojson(file_path)
            else:
                self.log.error(
                    "Unsupported file format: %s", suffix,
                    extra={"file": str(file_path)},
                )
                return None
        except Exception as exc:
            self.log.error(
                "Failed to read file: %s", exc,
                extra={"file": str(file_path)},
                exc_info=True,
            )
            return None

    @staticmethod
    def _read_geojson(file_path: Path) -> pd.DataFrame:
        """Flatten a GeoJSON FeatureCollection into a DataFrame."""
        import json
        with open(file_path, encoding="utf-8") as f:
            data = json.load(f)
        features = data.get("features", [])
        rows = []
        for feat in features:
            row = feat.get("properties", {}).copy()
            geom = feat.get("geometry", {})
            if geom and geom.get("type") == "Point":
                coords = geom.get("coordinates", [])
                if len(coords) >= 2:
                    row["longitude"] = coords[0]
                    row["latitude"]  = coords[1]
            rows.append(row)
        return pd.DataFrame(rows)

    @staticmethod
    def _safe_int(value, default: int = 0) -> int:
        """Parse an integer safely, returning default on failure."""
        try:
            v = str(value).strip()
            if v in ("", "nan", "None", "N/A", "Unknown"):
                return default
            return int(float(v))
        except (ValueError, TypeError):
            return default

    @staticmethod
    def _safe_str(value, default: str = "") -> str:
        """Strip and return a string, or default if empty/null."""
        if value is None:
            return default
        s = str(value).strip()
        return s if s not in ("nan", "None", "N/A") else default
