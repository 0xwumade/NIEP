# src/ingestion/fetchers/reliefweb_api.py
"""
ReliefWeb API fetcher.

ReliefWeb is OCHA's humanitarian information platform.
API documentation: https://apidocs.reliefweb.int/

No authentication required — completely free and open.

What we fetch:
  - Reports and updates tagged with Nigeria + insecurity keywords
  - Disaster/crisis alerts for Nigeria
  - These are converted to structured incident records via the
    generic extractor (source_type="news")

Output format:
  Saves a CSV to data/raw/reliefweb_YYYYMMDDTHHMMSS.csv
  Columns: date, state, description, category, source, source_url

Note:
  ReliefWeb records are humanitarian reports, not individual incident
  records. They are ingested as ARMED_CLASH or the best-matching
  category based on keyword classification. Source reliability = 4 (HIGH).
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd
import requests

from .base_fetcher import BaseFetcher
from src.ingestion.normalizers.category import classify_category
from src.ingestion.normalizers.state_lga import normalize_state_name

_RELIEFWEB_URL = "https://api.reliefweb.int/v2/reports"
_PAGE_SIZE     = 100
_RATE_LIMIT_S  = 0.5

# Keywords that indicate insecurity-related reports
_INSECURITY_KEYWORDS = [
    "boko haram", "iswap", "insurgency", "attack", "kidnap", "abduction",
    "bandit", "armed", "militia", "terrorist", "bomb", "explosion",
    "displacement", "IDP", "conflict", "violence", "security",
]

# Nigerian states to search for
_NIGERIA_STATES = [
    "Borno", "Yobe", "Adamawa", "Zamfara", "Katsina", "Sokoto",
    "Kaduna", "Niger", "Plateau", "Benue", "Taraba", "Gombe",
]


class ReliefWebFetcher(BaseFetcher):
    """
    Fetches Nigeria insecurity-related reports from the ReliefWeb API.

    No API key required.

    Usage:
        fetcher = ReliefWebFetcher()
        path = fetcher.fetch(since_date=date(2024, 1, 1))
    """

    SOURCE_CODE = "RELIEFWEB"
    SOURCE_TYPE = "news"

    def fetch(self, since_date: Optional[date] = None) -> Optional[Path]:
        since = since_date or self._default_since_date()
        today = date.today()

        self.log.info(
            "ReliefWeb fetch: Nigeria %s → %s",
            since.isoformat(), today.isoformat(),
        )

        all_records: list[dict] = []
        offset = 0

        while True:
            payload = {
                "filter": {
                    "operator": "AND",
                    "conditions": [
                        {"field": "country.name", "value": "Nigeria"},
                        {"field": "date.created",
                         "value": {
                             "from": since.isoformat() + "T00:00:00+00:00",
                             "to":   today.isoformat() + "T23:59:59+00:00",
                         }},
                    ],
                },
                "fields": {
                    "include": [
                        "title", "date.created", "body-html",
                        "source.name", "url", "primary_country.name",
                    ]
                },
                "sort":   ["date.created:desc"],
                "limit":  _PAGE_SIZE,
                "offset": offset,
            }

            try:
                resp = requests.post(
                    _RELIEFWEB_URL,
                    json=payload,
                    headers={"Accept": "application/json"},
                    timeout=30,
                )
                resp.raise_for_status()
                data = resp.json()
            except requests.RequestException as exc:
                self.log.error("ReliefWeb API request failed: %s", exc)
                break

            items = data.get("data", [])
            if not items:
                break

            for item in items:
                fields = item.get("fields", {})
                title  = fields.get("title", "")
                body   = fields.get("body-html", "") or ""

                # Only keep insecurity-related reports
                combined = (title + " " + body).lower()
                if not any(kw in combined for kw in _INSECURITY_KEYWORDS):
                    continue

                # Extract date
                raw_date = fields.get("date", {}).get("created", "")[:10]

                # Try to extract state from title
                state = "FCT"   # default
                for s in _NIGERIA_STATES:
                    if s.lower() in combined:
                        state = s
                        break

                # Classify category from title + body
                cat_code, _ = classify_category(title, description=body[:500])

                source_name = ""
                sources = fields.get("source", [])
                if sources:
                    source_name = sources[0].get("name", "ReliefWeb")

                all_records.append({
                    "date":        raw_date,
                    "state":       state,
                    "lga":         state,   # ReliefWeb rarely has LGA-level data
                    "category":    cat_code or "ARMED_CLASH",
                    "description": title,
                    "source":      "RELIEFWEB",
                    "source_url":  fields.get("url", ""),
                    "fatalities":  0,
                    "injured":     0,
                    "abducted":    0,
                })

            self.log.info(
                "ReliefWeb page offset=%d: %d items, %d kept",
                offset, len(items), len(all_records),
            )

            if len(items) < _PAGE_SIZE:
                break

            offset += _PAGE_SIZE
            time.sleep(_RATE_LIMIT_S)

        if not all_records:
            self.log.info("ReliefWeb fetch: no insecurity-related reports found")
            return None

        df   = pd.DataFrame(all_records)
        path = self._output_path(".csv")
        df.to_csv(path, index=False, encoding="utf-8")

        self.log.info(
            "ReliefWeb fetch complete: %d records saved to %s",
            len(df), path.name,
        )
        return path
