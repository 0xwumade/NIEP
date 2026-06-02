# src/ingestion/fetchers/acled_api.py
"""
ACLED REST API fetcher — OAuth2 authentication.

ACLED uses an OAuth2 password grant flow to issue access tokens.
The token is then used as a Bearer token on all data requests.

Authentication flow:
  1. POST to https://acleddata.com/oauth/token with credentials
  2. Receive access_token (valid for ~1 hour)
  3. Use token in Authorization: Bearer <token> header on data requests

Credentials (set in .env):
  ACLED_EMAIL      — your ACLED account email
  ACLED_PASSWORD   — your ACLED account password
  ACLED_TOKEN_URL  — https://acleddata.com/oauth/token  (default)
  ACLED_CLIENT_ID  — acled  (default)

Data endpoint:
  https://api.acleddata.com/acled/read

ACLED API docs: https://apidocs.acleddata.com/
"""

from __future__ import annotations

import os
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd
import requests

from .base_fetcher import BaseFetcher

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
_TOKEN_URL    = "https://acleddata.com/oauth/token"
_DATA_URL     = "https://api.acleddata.com/acled/read"
_PAGE_SIZE    = 5000
_RATE_LIMIT_S = 1.1   # stay under 1 req/sec

# Only fetch the columns the ingestion pipeline needs
_ACLED_FIELDS = ",".join([
    "event_id_cnty", "event_date", "event_type", "sub_event_type",
    "actor1", "actor2", "assoc_actor_1", "assoc_actor_2",
    "country", "admin1", "admin2", "location",
    "latitude", "longitude", "fatalities", "notes", "source",
])


class ACLEDFetcher(BaseFetcher):
    """
    Fetches Nigeria incident data from the ACLED REST API using OAuth2.

    Usage:
        fetcher = ACLEDFetcher()

        # Incremental update (last 30 days)
        path = fetcher.fetch()

        # Fetch since a specific date
        path = fetcher.fetch(since_date=date(2024, 1, 1))

        # Full historical load from 2009 (first-time setup)
        path = fetcher.fetch_historical()
    """

    SOURCE_CODE = "ACLED"
    SOURCE_TYPE = "acled"

    def __init__(self) -> None:
        super().__init__()
        self._email      = os.environ.get("ACLED_EMAIL",      "")
        self._password   = os.environ.get("ACLED_PASSWORD",   "")
        self._token_url  = os.environ.get("ACLED_TOKEN_URL",  _TOKEN_URL)
        self._client_id  = os.environ.get("ACLED_CLIENT_ID",  "acled")
        self._token:     Optional[str] = None
        self._token_exp: float         = 0.0   # Unix timestamp when token expires

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def fetch(self, since_date: Optional[date] = None) -> Optional[Path]:
        """
        Fetch Nigeria ACLED data since since_date (default: last 30 days).
        Returns path to saved CSV, or None on failure / no new data.
        """
        if not self._email or not self._password:
            self.log.error(
                "ACLED credentials not set.\n"
                "Add to your .env file:\n"
                "  ACLED_EMAIL=your_email@example.com\n"
                "  ACLED_PASSWORD=your_password"
            )
            return None

        since = since_date or self._default_since_date()
        today = date.today()

        self.log.info(
            "ACLED fetch: Nigeria %s → %s", since.isoformat(), today.isoformat()
        )

        # Get OAuth2 token
        token = self._get_token()
        if token is None:
            return None

        # Paginate through results
        all_rows: list[dict] = []
        page = 1

        while True:
            params = {
                "country":          "Nigeria",
                "event_date":       f"{since.isoformat()}|{today.isoformat()}",
                "event_date_where": "BETWEEN",
                "fields":           _ACLED_FIELDS,
                "limit":            _PAGE_SIZE,
                "page":             page,
            }
            headers = {"Authorization": f"Bearer {token}"}

            try:
                resp = requests.get(
                    _DATA_URL, params=params, headers=headers, timeout=30
                )
                resp.raise_for_status()
                data = resp.json()
            except requests.RequestException as exc:
                self.log.error("ACLED data request failed (page %d): %s", page, exc)
                break
            except ValueError as exc:
                self.log.error("ACLED response not valid JSON: %s", exc)
                break

            if data.get("status") != 200:
                self.log.error(
                    "ACLED API error: %s",
                    data.get("error", data.get("message", "unknown"))
                )
                break

            rows = data.get("data", [])
            if not rows:
                break

            all_rows.extend(rows)
            self.log.info(
                "ACLED page %d: %d records (total: %d)",
                page, len(rows), len(all_rows),
            )

            if len(rows) < _PAGE_SIZE:
                break   # last page

            page += 1
            time.sleep(_RATE_LIMIT_S)

        if not all_rows:
            self.log.info("ACLED: no new records for %s → %s",
                          since.isoformat(), today.isoformat())
            return None

        df   = pd.DataFrame(all_rows)
        path = self._output_path(".csv")
        df.to_csv(path, index=False, encoding="utf-8")

        self.log.info(
            "ACLED fetch complete: %d records → %s", len(df), path.name
        )
        return path

    def fetch_historical(
        self,
        year_from: int = 2009,
        year_to:   int | None = None,
    ) -> Optional[Path]:
        """
        Fetch the full Nigeria dataset from year_from to present.

        Use this once for initial data load.
        For ongoing updates use fetch() instead.
        """
        year_to = year_to or date.today().year
        since   = date(year_from, 7, 26)   # Maiduguri uprising lower bound
        self.log.info(
            "ACLED historical fetch: %d → %d (may take several minutes)",
            year_from, year_to,
        )
        return self.fetch(since_date=since)

    # ------------------------------------------------------------------
    # OAuth2 token management
    # ------------------------------------------------------------------

    def _get_token(self) -> Optional[str]:
        """
        Return a valid OAuth2 Bearer token, refreshing if expired.
        """
        # Reuse cached token if still valid (with 60s buffer)
        if self._token and time.time() < self._token_exp - 60:
            return self._token

        self.log.info("ACLED: requesting OAuth2 token for %s", self._email)

        payload = {
            "username":   self._email,
            "password":   self._password,
            "grant_type": "password",
            "client_id":  self._client_id,
            "scope":      "authenticated",
        }

        try:
            resp = requests.post(
                self._token_url,
                data=payload,
                timeout=15,
            )
        except requests.RequestException as exc:
            self.log.error("ACLED token request failed: %s", exc)
            return None

        if resp.status_code != 200:
            self.log.error(
                "ACLED token request returned HTTP %d: %s",
                resp.status_code, resp.text[:200],
            )
            return None

        try:
            token_data = resp.json()
        except ValueError:
            self.log.error("ACLED token response not valid JSON: %s", resp.text[:200])
            return None

        token = token_data.get("access_token")
        if not token:
            self.log.error(
                "ACLED token response missing access_token: %s",
                str(token_data)[:200],
            )
            return None

        # Cache token with expiry (default 3600s if not provided)
        expires_in     = int(token_data.get("expires_in", 3600))
        self._token    = token
        self._token_exp = time.time() + expires_in

        self.log.info(
            "ACLED token obtained (expires in %ds)", expires_in
        )
        return token
