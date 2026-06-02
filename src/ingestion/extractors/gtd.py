# src/ingestion/extractors/gtd.py
"""
GTD (Global Terrorism Database) extractor.

GTD Excel/CSV column mapping (Nigeria subset):
  eventid         → external_id
  iyear/imonth/iday → incident_date
  country_txt     → filter (must be Nigeria)
  provstate       → state_name
  city            → place_name / lga_name fallback
  latitude        → latitude
  longitude       → longitude
  attacktype1_txt → raw category
  targtype1_txt   → victim category hint
  gname           → actor_codes[0]  (perpetrator group)
  nkill           → fatalities
  nwound          → injured
  nperpcap        → abducted_count (GTD: perpetrators captured; repurposed as proxy)
  summary         → description
  motive          → notes

GTD reliability: 4 (HIGH) — academic, but some records are unverified.
Records with 'doubtterr' == 1 are flagged as lower reliability (score 3).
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


class GTDExtractor(BaseExtractor):
    """Extracts and normalises records from GTD Nigeria exports."""

    SOURCE_CODE = "GTD"   # Note: GTD is not in the default sources seed;
                           # add it via scripts/add_source.py or manually.

    _REQUIRED_COLS = {"iyear", "imonth", "iday", "provstate"}

    # GTD attack type → NCIP category mapping
    _ATTACK_TYPE_MAP: dict[str, str] = {
        "bombing/explosion":        "BOKO_HARAM",   # reclassified by actor below
        "armed assault":            "ARMED_CLASH",
        "assassination":            "CIVILIAN_ATTACK",
        "hostage taking (kidnapping)": "KIDNAPPING",
        "hostage taking (barricade incident)": "KIDNAPPING",
        "facility/infrastructure attack": "INFRASTRUCTURE",
        "unarmed assault":          "CIVILIAN_ATTACK",
        "hijacking":                "HIGHWAY_ATTACK",
    }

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

        df.columns = [c.strip().lower() for c in df.columns]

        missing = self._REQUIRED_COLS - set(df.columns)
        if missing:
            yield RejectedRecord(
                reason=RejectionReason.FILE_ERROR,
                detail=f"GTD file missing required columns: {missing}",
                source_file=str(file_path),
            )
            return

        # Filter to Nigeria
        if "country_txt" in df.columns:
            df = df[df["country_txt"].str.strip().str.lower() == "nigeria"]

        self.log.info(
            "GTD: processing %d rows from %s", len(df), file_path.name,
            extra={"file": str(file_path), "rows": len(df)},
        )

        for idx, row in df.iterrows():
            yield from self._parse_row(row, idx, str(file_path))

    def _parse_row(
        self, row: pd.Series, idx: int, source_file: str
    ) -> Iterator[Union[NormalizedRecord, RejectedRecord]]:

        # --- Date (GTD stores year/month/day as separate columns) ---
        try:
            year  = int(float(str(row.get("iyear", 0))))
            month = int(float(str(row.get("imonth", 1)))) or 1
            day   = int(float(str(row.get("iday",   1)))) or 1
            incident_date = date(year, month, day)
        except (ValueError, TypeError) as exc:
            yield RejectedRecord(
                reason=RejectionReason.PARSE_ERROR,
                detail=f"Cannot construct date from iyear/imonth/iday: {exc}",
                raw_row_index=idx,
                source_file=source_file,
                raw_data=row.to_dict(),
            )
            return

        # Date precision: GTD sometimes has iday=0 (unknown day)
        date_precision = DatePrecision.DAY
        if int(float(str(row.get("iday", 1)))) == 0:
            date_precision = DatePrecision.MONTH
        if int(float(str(row.get("imonth", 1)))) == 0:
            date_precision = DatePrecision.YEAR

        # --- State ---
        raw_state = self._safe_str(row.get("provstate", ""))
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

        # GTD uses 'city' as the most granular location — treat as LGA fallback
        raw_city = self._safe_str(row.get("city", ""))
        lga = normalize_lga_name(raw_city, state) or raw_city.strip().title() or state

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
                detail=f"Coordinates ({lat}, {lon}) outside Nigeria bounding box",
                raw_row_index=idx,
                source_file=source_file,
                raw_data=row.to_dict(),
            )
            return
        resolved_lat, resolved_lon, loc_precision = coords

        # --- Category ---
        raw_attack = self._safe_str(row.get("attacktype1_txt", "")).lower()
        actor_name = self._safe_str(row.get("gname", ""))
        description = self._safe_str(row.get("summary", ""))

        # Refine category using actor name and description
        category_code, sub_type = classify_category(
            actor_name or raw_attack,
            description=description,
        )
        if category_code is None:
            # Fall back to GTD attack type map
            category_code = self._ATTACK_TYPE_MAP.get(raw_attack, "ARMED_CLASH")

        # --- Source reliability ---
        # GTD 'doubtterr' == 1 means the incident's terrorism classification is uncertain
        doubt = self._safe_int(row.get("doubtterr", 0))
        reliability = 3 if doubt == 1 else 4

        yield NormalizedRecord(
            incident_date       = incident_date,
            category_code       = category_code,
            state_name          = state,
            lga_name            = lga,
            latitude            = resolved_lat,
            longitude           = resolved_lon,
            place_name          = raw_city or None,
            location_precision  = loc_precision,  # type: ignore[arg-type]
            date_precision      = date_precision,
            fatalities          = self._safe_int(row.get("nkill", 0)),
            injured             = self._safe_int(row.get("nwound", 0)),
            abducted_count      = self._safe_int(row.get("nhostkid", 0)),
            description         = description or None,
            sub_type            = sub_type,
            notes               = self._safe_str(row.get("motive", "")) or None,
            source_code         = self.SOURCE_CODE,
            source_reliability  = reliability,
            external_id         = self._safe_str(row.get("eventid", "")) or None,
            actor_codes         = [actor_name] if actor_name else [],
            raw_row_index       = idx,
            source_file         = source_file,
        )
