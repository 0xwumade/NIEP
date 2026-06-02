# src/ingestion/extractors/acled.py
"""
ACLED (Armed Conflict Location & Event Data Project) extractor.

ACLED CSV column mapping (Nigeria export):
  event_id_cnty   → external_id
  event_date      → incident_date  (format: YYYY-MM-DD or DD Month YYYY)
  event_type      → raw category
  sub_event_type  → sub_type
  actor1          → actor_codes[0]
  actor2          → actor_codes[1]
  country         → filter (must be Nigeria)
  admin1          → state_name
  admin2          → lga_name
  location        → place_name
  latitude        → latitude
  longitude       → longitude
  fatalities      → fatalities
  notes           → description
  source          → source_url hint

ACLED reliability: 5 (CONFIRMED) — academic, cross-verified dataset.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Iterator, Union

import pandas as pd

from src.ingestion.models import (
    NormalizedRecord, RejectedRecord, RejectionReason, DatePrecision
)
from src.ingestion.normalizers import (
    normalize_state_name, normalize_lga_name,
    get_geopolitical_zone, classify_category
)
from src.ingestion.normalizers.geocoder import resolve_coordinates
from .base import BaseExtractor


# ACLED date formats to try in order
_DATE_FORMATS = ["%Y-%m-%d", "%d %B %Y", "%d/%m/%Y", "%m/%d/%Y"]


class ACLEDExtractor(BaseExtractor):
    """Extracts and normalises records from ACLED Nigeria CSV exports."""

    SOURCE_CODE = "ACLED"

    # Minimum required ACLED columns
    _REQUIRED_COLS = {"event_date", "event_type", "admin1", "latitude", "longitude"}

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

        # Check required columns
        missing = self._REQUIRED_COLS - set(df.columns)
        if missing:
            yield RejectedRecord(
                reason=RejectionReason.FILE_ERROR,
                detail=f"ACLED file missing required columns: {missing}",
                source_file=str(file_path),
            )
            return

        # Filter to Nigeria only (ACLED exports can be multi-country)
        if "country" in df.columns:
            df = df[df["country"].str.strip().str.lower() == "nigeria"]

        self.log.info(
            "ACLED: processing %d rows from %s", len(df), file_path.name,
            extra={"file": str(file_path), "rows": len(df)},
        )

        for idx, row in df.iterrows():
            yield from self._parse_row(row, idx, str(file_path))

    def _parse_row(
        self, row: pd.Series, idx: int, source_file: str
    ) -> Iterator[Union[NormalizedRecord, RejectedRecord]]:

        # --- Date ---
        raw_date = self._safe_str(row.get("event_date"))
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
        raw_state = self._safe_str(row.get("admin1"))
        raw_lga   = self._safe_str(row.get("admin2", ""))
        state = normalize_state_name(raw_state)
        if state is None:
            yield RejectedRecord(
                reason=RejectionReason.MISSING_FIELD,
                detail=f"Unrecognised state: '{raw_state}'",
                raw_row_index=idx,
                source_file=source_file,
                raw_data=row.to_dict(),
            )
            return
        lga = normalize_lga_name(raw_lga, state) or raw_lga.strip().title() or state

        # --- Coordinates ---
        raw_lat = self._safe_str(row.get("latitude"))
        raw_lon = self._safe_str(row.get("longitude"))
        try:
            lat = float(raw_lat) if raw_lat else None
            lon = float(raw_lon) if raw_lon else None
        except ValueError:
            lat, lon = None, None

        coords = resolve_coordinates(lat, lon, state, lga)
        if coords is None:
            yield RejectedRecord(
                reason=RejectionReason.INVALID_COORDINATES,
                detail=f"Coordinates ({raw_lat}, {raw_lon}) outside Nigeria bounding box",
                raw_row_index=idx,
                source_file=source_file,
                raw_data=row.to_dict(),
            )
            return
        resolved_lat, resolved_lon, loc_precision = coords

        # --- Category ---
        raw_event_type = self._safe_str(row.get("event_type"))
        raw_sub_event  = self._safe_str(row.get("sub_event_type", ""))
        category_code, sub_type = classify_category(
            raw_event_type,
            description=self._safe_str(row.get("notes", "")),
        )
        if sub_type is None:
            sub_type = raw_sub_event or raw_event_type

        # --- Actors ---
        actor_codes: list[str] = []
        for actor_col in ("actor1", "actor2", "assoc_actor_1", "assoc_actor_2"):
            raw_actor = self._safe_str(row.get(actor_col, ""))
            if raw_actor:
                actor_codes.append(raw_actor)

        yield NormalizedRecord(
            incident_date       = incident_date,
            category_code       = category_code or "ARMED_CLASH",  # ACLED default
            state_name          = state,
            lga_name            = lga,
            latitude            = resolved_lat,
            longitude           = resolved_lon,
            place_name          = self._safe_str(row.get("location", "")) or None,
            location_precision  = loc_precision,  # type: ignore[arg-type]
            date_precision      = DatePrecision.DAY,
            fatalities          = self._safe_int(row.get("fatalities", 0)),
            injured             = 0,   # ACLED does not report injured
            abducted_count      = 0,
            description         = self._safe_str(row.get("notes", "")) or None,
            sub_type            = sub_type,
            source_code         = self.SOURCE_CODE,
            source_reliability  = 5,
            external_id         = self._safe_str(row.get("event_id_cnty", "")) or None,
            actor_codes         = actor_codes,
            raw_row_index       = idx,
            source_file         = source_file,
        )


# ---------------------------------------------------------------------------
# Date parsing helper
# ---------------------------------------------------------------------------

def _parse_date(raw: str) -> date | None:
    """Try multiple date formats; return None on failure."""
    from datetime import datetime
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, AttributeError):
            continue
    return None
