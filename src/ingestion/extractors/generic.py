# src/ingestion/extractors/generic.py
"""
Generic extractor for structured CSV/JSON files that follow the NCIP
canonical column schema directly.

Expected columns (all lowercase, underscored):
  incident_date, category_code, state_name, lga_name,
  latitude, longitude, fatalities, injured, abducted_count,
  description, source_code, source_reliability, external_id

This extractor requires no column remapping — it expects the file to
already use NCIP field names.  Use NewsCSVExtractor for files that need
column remapping.

Use case: manually curated datasets, partner organisation exports,
or pre-processed files from other NCIP pipeline stages.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Iterator, Union

from src.ingestion.models import (
    NormalizedRecord, RejectedRecord, RejectionReason, DatePrecision
)
from src.ingestion.normalizers import (
    normalize_state_name, normalize_lga_name, classify_category
)
from src.ingestion.normalizers.geocoder import resolve_coordinates
from .base import BaseExtractor


_DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"]


class GenericExtractor(BaseExtractor):
    """Extracts incidents from NCIP-schema-aligned CSV/JSON files."""

    SOURCE_CODE = "MANUAL"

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

        df.columns = [c.strip().lower().replace(" ", "_") for c in df.columns]

        self.log.info(
            "Generic: processing %d rows from %s", len(df), file_path.name,
            extra={"file": str(file_path), "rows": len(df)},
        )

        for idx, row in df.iterrows():
            yield from self._parse_row(row, idx, str(file_path))

    def _parse_row(
        self, row, idx: int, source_file: str
    ) -> Iterator[Union[NormalizedRecord, RejectedRecord]]:

        # --- Date ---
        raw_date = self._safe_str(row.get("incident_date", ""))
        incident_date = _parse_date(raw_date)
        if incident_date is None:
            yield RejectedRecord(
                reason=RejectionReason.PARSE_ERROR,
                detail=f"Cannot parse incident_date: '{raw_date}'",
                raw_row_index=idx,
                source_file=source_file,
            )
            return

        # --- State / LGA ---
        raw_state = self._safe_str(row.get("state_name", ""))
        raw_lga   = self._safe_str(row.get("lga_name", ""))
        state = normalize_state_name(raw_state)
        if state is None:
            yield RejectedRecord(
                reason=RejectionReason.MISSING_FIELD,
                detail=f"Missing or unrecognised state_name: '{raw_state}'",
                raw_row_index=idx,
                source_file=source_file,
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
                detail=f"No valid coordinates for row {idx}",
                raw_row_index=idx,
                source_file=source_file,
            )
            return
        resolved_lat, resolved_lon, loc_precision = coords

        # --- Category ---
        raw_cat = self._safe_str(row.get("category_code", ""))
        description = self._safe_str(row.get("description", ""))
        category_code, sub_type = classify_category(raw_cat, description=description)

        yield NormalizedRecord(
            incident_date       = incident_date,
            category_code       = category_code,
            state_name          = state,
            lga_name            = lga,
            latitude            = resolved_lat,
            longitude           = resolved_lon,
            location_precision  = loc_precision,  # type: ignore[arg-type]
            date_precision      = DatePrecision.DAY,
            fatalities          = self._safe_int(row.get("fatalities", 0)),
            injured             = self._safe_int(row.get("injured", 0)),
            abducted_count      = self._safe_int(row.get("abducted_count", 0)),
            description         = description or None,
            sub_type            = sub_type,
            source_code         = self._safe_str(row.get("source_code", self.SOURCE_CODE)),
            source_reliability  = self._safe_int(row.get("source_reliability", 3)),
            external_id         = self._safe_str(row.get("external_id", "")) or None,
            raw_row_index       = idx,
            source_file         = source_file,
        )


def _parse_date(raw: str) -> date | None:
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except (ValueError, AttributeError):
            continue
    return None
