# src/ingestion/fetchers/base_fetcher.py
"""
Base class for all automated data fetchers.

A fetcher is responsible for:
  1. Calling an external API or RSS feed
  2. Saving the raw response to data/raw/ as a timestamped file
  3. Returning the saved file path so the orchestrator can ingest it

Fetchers do NOT parse or validate data — that is the extractor's job.
Fetchers do NOT write to the database directly.

Subclasses must implement:
  - SOURCE_CODE: str
  - fetch(since_date) → Path | None
"""

from __future__ import annotations

import abc
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from src.ingestion.pipeline_logger import get_logger

RAW_DATA_DIR = Path("data/raw")
RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)


class BaseFetcher(abc.ABC):
    """Abstract base for all NCIP data fetchers."""

    SOURCE_CODE:  str = "UNKNOWN"
    SOURCE_TYPE:  str = "generic"   # matches run_ingestion.py --source argument

    def __init__(self) -> None:
        self.log = get_logger(f"fetcher.{self.__class__.__name__}")

    @abc.abstractmethod
    def fetch(self, since_date: Optional[date] = None) -> Optional[Path]:
        """
        Fetch new data since since_date and save to data/raw/.

        Args:
            since_date: Only fetch records on or after this date.
                        If None, fetch the last 30 days.

        Returns:
            Path to the saved raw file, or None if no new data.
        """

    def _output_path(self, suffix: str = ".csv") -> Path:
        """Generate a timestamped output path in data/raw/."""
        ts   = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        name = f"{self.SOURCE_CODE.lower()}_{ts}{suffix}"
        return RAW_DATA_DIR / name

    @staticmethod
    def _default_since_date() -> date:
        """Default lookback: 30 days ago."""
        from datetime import timedelta
        return date.today() - timedelta(days=30)
