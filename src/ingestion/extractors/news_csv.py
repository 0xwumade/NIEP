# src/ingestion/extractors/news_csv.py
"""
Nigerian news report extractor (structured CSV/JSON format).

Expected columns for news CSV (flexible — uses config/news_column_map.json
for per-source column remapping):

  date            → incident_date
  state           → state_name
  lga             → lga_name
  location        → place_name
  latitude        → latitude  (optional)
  longitude       → longitude (optional)
  category        → category_code or raw category string
  description     → description
  fatalities      → fatalities
  injured         → injured
  abducted        → abducted_count
  source          → source_code (e.g. PREMIUM_TIMES, PUNCH_NG)
  source_url      → source_url
  source_date     → source_date

The column map allows different news CSV schemas to be ingested without
modifying this extractor — just add a mapping entry to
config/news_column_map.json.

Reliability: 3 (MODERATE) for media sources by default.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Iterator, Union

import pandas as pd

from src.ingestion.models import (
    NormalizedRecord, RejectedRecord, RejectionReason, DatePrecision
)
from src.ingestion.normalizers import (
    normalize_state_name, normalize_lga_name, classify_category
)
from src.ingestion.normalizers.geocoder import resolve_coordinates
from .base import BaseExtractor


_COLUMN_MAP_PATH = Path("config/news_column_map.json")
_DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%B %d, %Y"]


class NewsCSVExtractor(BaseExtractor):
    """
    Extracts incidents from structured Nigerian news CSV/JSON files.

    Supports per-source column remapping via config/news_column_map.json.
    """

    SOURCE_CODE = "MANUAL"   # overridden per-row from 'source' column

    def __init__(self, default_source_code: str = "MANUAL") -> None:
        super().__init__()
        self._default_source = default_source_code
        self._column_map = self._load_column_map()

    def extract(
        self, file_path: Path
    ) -> Iterator[Union[NormalizedRecord, RejectedRecord]]:

        df = self._read_file(file_path)
        if df is None:
            yield RejectedRecord(
                reason=RejectionReason.FILE_ERROR,
                detail=f"Could not read file: {file_path}",
                source_file=str(file_path),
            )
            return

        # Normalise column names
        df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

        # Apply column remapping if a map exists for this file's source
        df = self._apply_column_map(df, file_path)

        self.log.info(
            "NewsCSV: processing %d rows from %s", len(df), file_path.name,
            extra={"file": str(file_path), "rows": len(df)},
        )

        for idx, row in df.iterrows():
            yield from self._parse_row(row, idx, str(file_path))

    def _parse_row(
        self, row: pd.Series, idx: int, source_file: str
    ) -> Iterator[Union[NormalizedRecord, RejectedRecord]]:

        # --- Date ---
        raw_date = self._safe_str(row.get("date", ""))
        incident_date = _parse_date(raw_date)
        if incident_date is None:
            yield RejectedRecord(
                reason=RejectionReason.PARSE_ERROR,
                detail=f"Cannot parse date: '{raw_date}'",
                raw_row_index=idx,
                source_file=source_file,
                raw_data=row.to_dict(),
            )
            return

        # --- State / LGA ---
        raw_state = self._safe_str(row.get("state", ""))
        raw_lga   = self._safe_str(row.get("lga", ""))
        state = normalize_state_name(raw_state)
        if state is None:
            yield RejectedRecord(
                reason=RejectionReason.MISSING_FIELD,
                detail=f"Unrecognised or missing state: '{raw_state}'",
                raw_row_index=idx,
                source_file=source_file,
                raw_data=row.to_dict(),
            )
            return
        lga = normalize_lga_name(raw_lga, state) or raw_lga.strip().title() or state

        # --- Coordinates ---
        try:
            lat = float(str(row.get("latitude", ""))) if row.get("latitude") else None
            lon = float(str(row.get("longitude", ""))) if row.get("longitude") else None
        except ValueError:
            lat, lon = None, None

        coords = resolve_coordinates(lat, lon, state, lga)
        if coords is None:
            yield RejectedRecord(
                reason=RejectionReason.INVALID_COORDINATES,
                detail=f"No valid coordinates and no centroid available for {lga}, {state}",
                raw_row_index=idx,
                source_file=source_file,
                raw_data=row.to_dict(),
            )
            return
        resolved_lat, resolved_lon, loc_precision = coords

        # --- Category ---
        raw_category = self._safe_str(row.get("category", ""))
        description  = self._safe_str(row.get("description", ""))
        category_code, sub_type = classify_category(raw_category, description=description)

        # --- Source ---
        source_code = self._safe_str(row.get("source", self._default_source)) or self._default_source
        source_url  = self._safe_str(row.get("source_url", "")) or None
        raw_src_date = self._safe_str(row.get("source_date", ""))
        source_date = _parse_date(raw_src_date) if raw_src_date else None

        yield NormalizedRecord(
            incident_date       = incident_date,
            category_code       = category_code,   # None → validator will reject
            state_name          = state,
            lga_name            = lga,
            latitude            = resolved_lat,
            longitude           = resolved_lon,
            place_name          = self._safe_str(row.get("location", "")) or None,
            location_precision  = loc_precision,   # type: ignore[arg-type]
            date_precision      = DatePrecision.DAY,
            fatalities          = self._safe_int(row.get("fatalities", 0)),
            injured             = self._safe_int(row.get("injured", 0)),
            abducted_count      = self._safe_int(row.get("abducted", 0)),
            description         = description or None,
            sub_type            = sub_type,
            source_code         = source_code,
            source_reliability  = 3,   # media default
            source_url          = source_url,
            source_date         = source_date,
            raw_row_index       = idx,
            source_file         = source_file,
        )

    # ------------------------------------------------------------------
    # Column map helpers
    # ------------------------------------------------------------------

    def _load_column_map(self) -> dict:
        if _COLUMN_MAP_PATH.exists():
            with open(_COLUMN_MAP_PATH, encoding="utf-8") as f:
                return json.load(f)
        return {}

    def _apply_column_map(self, df: pd.DataFrame, file_path: Path) -> pd.DataFrame:
        """
        Rename columns according to config/news_column_map.json.
        The map is keyed by filename stem (e.g. "premium_times_2023").
        """
        stem = file_path.stem.lower()
        mapping = self._column_map.get(stem, self._column_map.get("default", {}))
        if mapping:
            df = df.rename(columns={k.lower(): v.lower() for k, v in mapping.items()})
        return df


# ---------------------------------------------------------------------------
# Date parsing helper
# ---------------------------------------------------------------------------

def _parse_date(raw: str) -> date | None:
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, AttributeError):
            continue
    return None
