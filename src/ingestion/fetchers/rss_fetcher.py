# src/ingestion/fetchers/rss_fetcher.py
"""
Nigerian news RSS feed fetcher.

Pulls security-related headlines from Nigerian news outlets via RSS.
No API key required — all feeds are publicly available.

Sources:
  - Premium Times Nigeria  (reliability: 3/5)
  - Punch Newspapers       (reliability: 3/5)
  - Vanguard Nigeria       (reliability: 3/5)
  - Daily Trust            (reliability: 3/5) — strong North coverage
  - The Cable Nigeria      (reliability: 3/5)

Process:
  1. Fetch each RSS feed
  2. Filter items containing insecurity keywords
  3. Extract: title, date, description, link
  4. Attempt to extract state name from title/description
  5. Classify incident category from text
  6. Save as CSV for ingestion via news extractor

Output:
  data/raw/rss_YYYYMMDDTHHMMSS.csv
  Ingested with --source news
"""

from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Optional

import pandas as pd
import requests

from .base_fetcher import BaseFetcher
from src.ingestion.normalizers.category  import classify_category
from src.ingestion.normalizers.state_lga import normalize_state_name, CANONICAL_STATES

# ---------------------------------------------------------------------------
# RSS feed registry
# ---------------------------------------------------------------------------
RSS_FEEDS: list[dict] = [
    {
        "name":        "Premium Times",
        "source_code": "PREMIUM_TIMES",
        "url":         "https://www.premiumtimesng.com/feed",
        "reliability": 3,
    },
    {
        "name":        "Punch Nigeria",
        "source_code": "PUNCH_NG",
        "url":         "https://punchng.com/feed/",
        "reliability": 3,
    },
    {
        "name":        "Vanguard Nigeria",
        "source_code": "VANGUARD_NG",
        "url":         "https://www.vanguardngr.com/feed/",
        "reliability": 3,
    },
    {
        "name":        "Daily Trust",
        "source_code": "DAILY_TRUST",
        "url":         "https://dailytrust.com/feed/",
        "reliability": 3,
    },
    {
        "name":        "The Cable",
        "source_code": "THE_CABLE",
        "url":         "https://www.thecable.ng/feed",
        "reliability": 3,
    },
]

# Keywords that indicate insecurity-related articles
_SECURITY_KEYWORDS = [
    "boko haram", "iswap", "bandits", "banditry", "kidnap", "abduct",
    "attack", "killed", "soldiers", "troops", "insurgent", "terrorist",
    "bomb", "explosion", "gunmen", "armed", "massacre", "ambush",
    "ransom", "hostage", "military", "security", "clash", "conflict",
]

_RATE_LIMIT_S = 1.0


class RSSFetcher(BaseFetcher):
    """
    Fetches security-related news from Nigerian RSS feeds.

    No API key required.

    Usage:
        fetcher = RSSFetcher()
        path = fetcher.fetch(since_date=date(2024, 6, 1))
    """

    SOURCE_CODE = "RSS_NEWS"
    SOURCE_TYPE = "news"

    def fetch(self, since_date: Optional[date] = None) -> Optional[Path]:
        since = since_date or self._default_since_date()
        self.log.info("RSS fetch: Nigerian news since %s", since.isoformat())

        all_records: list[dict] = []

        for feed in RSS_FEEDS:
            records = self._fetch_feed(feed, since)
            all_records.extend(records)
            self.log.info(
                "RSS %s: %d security articles fetched",
                feed["name"], len(records),
            )
            time.sleep(_RATE_LIMIT_S)

        if not all_records:
            self.log.info("RSS fetch: no security articles found")
            return None

        df   = pd.DataFrame(all_records)
        path = self._output_path(".csv")
        df.to_csv(path, index=False, encoding="utf-8")

        self.log.info(
            "RSS fetch complete: %d articles from %d feeds → %s",
            len(df), len(RSS_FEEDS), path.name,
        )
        return path

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _fetch_feed(self, feed: dict, since: date) -> list[dict]:
        """Fetch and parse a single RSS feed."""
        try:
            resp = requests.get(
                feed["url"],
                timeout=15,
                headers={"User-Agent": "NCIP-Research-Bot/1.0"},
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            self.log.warning("RSS feed %s failed: %s", feed["name"], exc)
            return []

        return self._parse_rss(resp.text, feed, since)

    def _parse_rss(self, xml_text: str, feed: dict, since: date) -> list[dict]:
        """Parse RSS XML and extract security-relevant items."""
        records: list[dict] = []

        # Simple regex-based RSS parser (avoids xml.etree issues with malformed feeds)
        items = re.findall(r"<item>(.*?)</item>", xml_text, re.DOTALL)

        for item_xml in items:
            title       = _extract_tag(item_xml, "title")
            description = _extract_tag(item_xml, "description") or ""
            link        = _extract_tag(item_xml, "link")
            pub_date    = _extract_tag(item_xml, "pubDate")

            if not title:
                continue

            # Parse publication date
            item_date = _parse_rss_date(pub_date)
            if item_date is None or item_date < since:
                continue

            # Filter to security-related articles
            combined = (title + " " + description).lower()
            if not any(kw in combined for kw in _SECURITY_KEYWORDS):
                continue

            # Extract state from text
            state = _extract_state(combined)
            if state is None:
                state = "FCT"   # default — will be flagged as UNRESOLVED_STATE in cleaning

            # Classify category
            cat_code, _ = classify_category(title, description=description[:300])

            # Extract casualty numbers from text (best-effort regex)
            fatalities = _extract_number(combined, r"(\d+)\s*(?:people|persons|soldiers|civilians|killed|dead)")
            abducted   = _extract_number(combined, r"(\d+)\s*(?:people|persons|students|children|abducted|kidnapped)")

            records.append({
                "date":        item_date.isoformat(),
                "state":       state,
                "lga":         state,
                "category":    cat_code or "ARMED_CLASH",
                "description": title,
                "source":      feed["source_code"],
                "source_url":  link,
                "fatalities":  fatalities,
                "injured":     0,
                "abducted":    abducted,
            })

        return records


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_tag(xml: str, tag: str) -> str:
    """Extract text content of an XML tag."""
    match = re.search(
        rf"<{tag}[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{tag}>",
        xml, re.DOTALL | re.IGNORECASE,
    )
    if match:
        return re.sub(r"<[^>]+>", "", match.group(1)).strip()
    return ""


def _parse_rss_date(raw: str) -> Optional[date]:
    """Parse an RSS pubDate string to a date object."""
    if not raw:
        return None
    try:
        return parsedate_to_datetime(raw).date()
    except Exception:
        pass
    # Fallback: try common formats
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%a, %d %b %Y"):
        try:
            return datetime.strptime(raw.strip()[:20], fmt).date()
        except ValueError:
            continue
    return None


def _extract_state(text: str) -> Optional[str]:
    """Try to find a Nigerian state name in text."""
    for state in CANONICAL_STATES:
        if state.lower() in text:
            return state
    return None


def _extract_number(text: str, pattern: str) -> int:
    """Extract the first number matching a pattern, or 0."""
    match = re.search(pattern, text, re.IGNORECASE)
    if match:
        try:
            return int(match.group(1))
        except (ValueError, IndexError):
            pass
    return 0
