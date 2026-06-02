#!/usr/bin/env python
# scripts/auto_update.py
"""
NCIP Automated Data Update Scheduler.

Runs all configured fetchers, then passes each downloaded file
through the existing ingestion pipeline automatically.

Modes:
  --run-now   Run all fetchers immediately (one-shot)
  --schedule  Run on a repeating schedule (default: daily at 06:00)
  --source    Run only a specific fetcher: acled | reliefweb | rss

Usage examples:

  # Run everything once right now
  python scripts/auto_update.py --run-now

  # Run only ACLED fetch right now
  python scripts/auto_update.py --run-now --source acled

  # Run on schedule (daily at 06:00, keeps running)
  python scripts/auto_update.py --schedule

  # Run on schedule every 6 hours
  python scripts/auto_update.py --schedule --interval-hours 6

  # Fetch full ACLED history from 2009 (first-time setup)
  python scripts/auto_update.py --run-now --source acled --historical

Exit codes:
  0 — all fetchers completed (COMPLETED or PARTIAL)
  1 — one or more fetchers FAILED
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv(override=False)

from src.ingestion.fetchers import ACLEDFetcher, ReliefWebFetcher, RSSFetcher
from src.ingestion import PipelineOrchestrator
from src.ingestion.pipeline_logger import get_logger

log = get_logger("auto_update")


# ---------------------------------------------------------------------------
# Fetcher registry
# ---------------------------------------------------------------------------
FETCHER_REGISTRY = {
    "acled":      (ACLEDFetcher,      "acled"),
    "reliefweb":  (ReliefWebFetcher,  "news"),
    "rss":        (RSSFetcher,        "news"),
}


# ---------------------------------------------------------------------------
# Core update logic
# ---------------------------------------------------------------------------

def run_update(
    sources:     list[str] | None = None,
    since_date:  date | None      = None,
    historical:  bool             = False,
) -> int:
    """
    Run all (or selected) fetchers and ingest the results.

    Returns 0 on success, 1 if any fetcher or ingestion failed.
    """
    sources = sources or list(FETCHER_REGISTRY.keys())
    orchestrator = PipelineOrchestrator()
    failed = 0

    log.info(
        "=== Auto-update started: sources=%s, since=%s ===",
        sources, since_date or "last 30 days",
    )

    for source_name in sources:
        if source_name not in FETCHER_REGISTRY:
            log.error("Unknown source: %s — skipping", source_name)
            failed += 1
            continue

        fetcher_cls, source_type = FETCHER_REGISTRY[source_name]
        fetcher = fetcher_cls()

        log.info("--- Fetching: %s ---", source_name.upper())

        try:
            # ACLED supports historical bulk fetch
            if source_name == "acled" and historical:
                path = fetcher.fetch_historical(year_from=2009)
            else:
                path = fetcher.fetch(since_date=since_date)
        except Exception as exc:
            log.error("Fetcher %s raised exception: %s", source_name, exc, exc_info=True)
            failed += 1
            continue

        if path is None:
            log.info("%s: no new data — skipping ingestion", source_name.upper())
            continue

        log.info("%s: ingesting %s", source_name.upper(), path.name)

        try:
            summary = orchestrator.run(file_path=path, source_type=source_type)
            if summary.status == "FAILED":
                log.error(
                    "%s ingestion FAILED: %s",
                    source_name.upper(), summary.error_message,
                )
                failed += 1
            else:
                log.info(
                    "%s ingestion %s: %d accepted, %d rejected",
                    source_name.upper(), summary.status,
                    summary.records_accepted, summary.records_rejected,
                )
        except Exception as exc:
            log.error(
                "Ingestion of %s raised exception: %s",
                path.name, exc, exc_info=True,
            )
            failed += 1

    log.info(
        "=== Auto-update complete: %d source(s) processed, %d failed ===",
        len(sources), failed,
    )
    return 1 if failed > 0 else 0


# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------

def run_schedule(
    sources:         list[str] | None = None,
    interval_hours:  int              = 24,
    run_at_hour:     int              = 6,
) -> None:
    """
    Run the update on a repeating schedule.
    Keeps running until interrupted with Ctrl+C.
    """
    log.info(
        "Scheduler started: interval=%dh, sources=%s",
        interval_hours, sources or "all",
    )
    print(f"\nNCIP Auto-Update Scheduler running.")
    print(f"Interval: every {interval_hours} hour(s)")
    print(f"Sources:  {sources or 'all'}")
    print(f"Press Ctrl+C to stop.\n")

    while True:
        now = datetime.now()
        # For daily schedule, wait until run_at_hour
        if interval_hours == 24:
            next_run = now.replace(hour=run_at_hour, minute=0, second=0, microsecond=0)
            if next_run <= now:
                next_run += timedelta(days=1)
            wait_seconds = (next_run - now).total_seconds()
            print(f"Next update: {next_run.strftime('%Y-%m-%d %H:%M')} "
                  f"(in {wait_seconds/3600:.1f} hours)")
        else:
            wait_seconds = interval_hours * 3600
            next_run = now + timedelta(seconds=wait_seconds)
            print(f"Next update: {next_run.strftime('%Y-%m-%d %H:%M')} "
                  f"(in {interval_hours} hour(s))")

        try:
            time.sleep(wait_seconds)
        except KeyboardInterrupt:
            print("\nScheduler stopped.")
            break

        # Use last 48h lookback for scheduled runs (catches any missed data)
        since = date.today() - timedelta(days=2)
        run_update(sources=sources, since_date=since)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NCIP Automated Data Update",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--run-now", action="store_true",
        help="Fetch and ingest all sources immediately",
    )
    mode.add_argument(
        "--schedule", action="store_true",
        help="Run on a repeating schedule (keeps process alive)",
    )
    parser.add_argument(
        "--source", choices=list(FETCHER_REGISTRY.keys()),
        help="Run only this source (default: all)",
    )
    parser.add_argument(
        "--since", type=str, default=None,
        help="Fetch data since this date YYYY-MM-DD (default: last 30 days)",
    )
    parser.add_argument(
        "--historical", action="store_true",
        help="Fetch full history from 2009 (ACLED only, first-time setup)",
    )
    parser.add_argument(
        "--interval-hours", type=int, default=24,
        help="Schedule interval in hours (default: 24)",
    )
    parser.add_argument(
        "--run-at-hour", type=int, default=6,
        help="Hour of day to run daily schedule (default: 6 = 06:00)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    sources    = [args.source] if args.source else None
    since_date = date.fromisoformat(args.since) if args.since else None

    if args.run_now:
        return run_update(
            sources    = sources,
            since_date = since_date,
            historical = args.historical,
        )

    if args.schedule:
        run_schedule(
            sources        = sources,
            interval_hours = args.interval_hours,
            run_at_hour    = args.run_at_hour,
        )
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
