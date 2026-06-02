# src/ingestion/validator.py
"""
Record-level validation for the NCIP ingestion pipeline.

The Validator sits between the Extractor and the Loader.
It receives NormalizedRecord objects and either passes them through
or converts them to RejectedRecord objects.

Validation rules (in order):
  1. incident_date is present and >= 2009-07-26
  2. category_code is present and in VALID_CATEGORY_CODES
  3. state_name is present (non-empty)
  4. lga_name is present (non-empty)
  5. latitude and longitude are present and within Nigeria bounding box
  6. fatalities, injured, abducted_count are non-negative integers
  7. source_reliability is in range 1–5

The Validator does NOT check for duplicates — that is the Loader's job
(requires a database round-trip).
"""

from __future__ import annotations

from datetime import date
from typing import Union

from src.ingestion.models import (
    NormalizedRecord, RejectedRecord, RejectionReason
)
from src.ingestion.normalizers.category import VALID_CATEGORY_CODES
from src.ingestion.normalizers.geocoder import LAT_MIN, LAT_MAX, LON_MIN, LON_MAX
from src.ingestion.pipeline_logger import get_logger

_EARLIEST_DATE = date(2009, 7, 26)   # Maiduguri uprising — schema lower bound

log = get_logger("validator")


def validate(
    record: NormalizedRecord,
) -> Union[NormalizedRecord, RejectedRecord]:
    """
    Validate a NormalizedRecord.

    Returns the record unchanged if valid, or a RejectedRecord if not.
    """

    # 1. Date presence and lower bound
    if record.incident_date is None:
        return _reject(record, RejectionReason.MISSING_FIELD, "incident_date is missing")

    if record.incident_date < _EARLIEST_DATE:
        return _reject(
            record,
            RejectionReason.DATE_OUT_OF_RANGE,
            f"incident_date {record.incident_date} is before 2009-07-26",
        )

    # 2. Category code
    if not record.category_code:
        return _reject(record, RejectionReason.MISSING_FIELD, "category_code is missing")

    if record.category_code not in VALID_CATEGORY_CODES:
        return _reject(
            record,
            RejectionReason.UNRECOGNISED_CATEGORY,
            f"Unrecognised category_code: '{record.category_code}'",
        )

    # 3. State
    if not record.state_name or not record.state_name.strip():
        return _reject(record, RejectionReason.MISSING_FIELD, "state_name is missing")

    # 4. LGA
    if not record.lga_name or not record.lga_name.strip():
        return _reject(record, RejectionReason.MISSING_FIELD, "lga_name is missing")

    # 5. Coordinates
    if record.latitude is None or record.longitude is None:
        return _reject(record, RejectionReason.INVALID_COORDINATES, "latitude/longitude are missing")

    if not (LAT_MIN <= record.latitude <= LAT_MAX):
        return _reject(
            record,
            RejectionReason.INVALID_COORDINATES,
            f"latitude {record.latitude} outside Nigeria bounding box [{LAT_MIN}, {LAT_MAX}]",
        )

    if not (LON_MIN <= record.longitude <= LON_MAX):
        return _reject(
            record,
            RejectionReason.INVALID_COORDINATES,
            f"longitude {record.longitude} outside Nigeria bounding box [{LON_MIN}, {LON_MAX}]",
        )

    # 6. Casualty counts
    for field_name in ("fatalities", "injured", "abducted_count"):
        val = getattr(record, field_name)
        if not isinstance(val, int) or val < 0:
            return _reject(
                record,
                RejectionReason.PARSE_ERROR,
                f"{field_name} must be a non-negative integer, got: {val!r}",
            )

    # 7. Source reliability
    if not (1 <= record.source_reliability <= 5):
        return _reject(
            record,
            RejectionReason.PARSE_ERROR,
            f"source_reliability must be 1–5, got: {record.source_reliability}",
        )

    return record


def _reject(
    record: NormalizedRecord,
    reason: RejectionReason,
    detail: str,
) -> RejectedRecord:
    log.debug(
        "Record rejected [%s]: %s (row=%s, file=%s)",
        reason.value, detail, record.raw_row_index, record.source_file,
    )
    return RejectedRecord(
        reason=reason,
        detail=detail,
        raw_row_index=record.raw_row_index,
        source_file=record.source_file,
    )
