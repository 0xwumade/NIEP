# src/ingestion/fetchers/__init__.py
"""
Automated data fetchers for the NCIP platform.

Each fetcher pulls data from a live API or RSS feed, converts it to
a temporary CSV/JSON file in data/raw/, then hands it to the existing
ingestion pipeline (PipelineOrchestrator) for processing.

Available fetchers:
    ACLEDFetcher       — ACLED REST API (Nigeria, weekly updates)
    ReliefWebFetcher   — ReliefWeb API (humanitarian reports/alerts)
    RSSFetcher         — Nigerian news RSS feeds (Premium Times, Punch, Vanguard)
"""

from .acled_api      import ACLEDFetcher
from .reliefweb_api  import ReliefWebFetcher
from .rss_fetcher    import RSSFetcher

__all__ = ["ACLEDFetcher", "ReliefWebFetcher", "RSSFetcher"]
