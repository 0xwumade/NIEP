#!/usr/bin/env python
# scripts/run_ingestion.py
"""
CLI entry point for the NCIP ingestion pipeline.

Usage examples:

  # Ingest an ACLED export
  python scripts/run_ingestion.py --file data/raw/acled_nigeria_2023.csv --source acled

  # Ingest a GTD export
  python scripts/run_ingestion.py --file data/raw/gtd_nigeria.xlsx --source gtd

  # Ingest a structured news CSV
  python scripts/run_ingestion.py --file data/raw/premium_times_2024.csv --source news

  # Ingest a generic NCIP-schema CSV
  python scripts/run_ingestion.py --file data/raw/manual_incidents.csv --source generic

  # Ingest all files in a directory
  python scripts/run_ingestion.py --dir data/raw/acled/ --source acled

  # Override batch size
  python scripts/run_ingestion.py --file data/raw/acled_2023.csv --source acled --batch-size 1000

Exit codes:
  0 — all files completed (COMPLETED or PARTIAL)
  1 — one or more files FAILED
"""

import argparse
import sys
from pathlib import Path

# Ensure project root is on sys.path when run as a script
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.ingestion import PipelineOrchestrator


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NCIP Data Ingestion Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--file", "-f",
        type=Path,
        help="Path to a single input file (CSV, Excel, GeoJSON)",
    )
    group.add_argument(
        "--dir", "-d",
        type=Path,
        help="Directory of input files to process in batch",
    )
    parser.add_argument(
        "--source", "-s",
        required=True,
        choices=["acled", "gtd", "news", "generic"],
        help="Source type for the input file(s)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=500,
        help="Number of records per DB transaction batch (default: 500)",
    )
    parser.add_argument(
        "--pattern",
        default="*",
        help="Glob pattern when using --dir (default: '*', all files)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    orchestrator = PipelineOrchestrator(batch_size=args.batch_size)

    files: list[Path] = []
    if args.file:
        files = [args.file]
    elif args.dir:
        files = sorted(args.dir.glob(args.pattern))
        if not files:
            print(f"No files found in {args.dir} matching pattern '{args.pattern}'")
            return 1

    failed = 0
    for file_path in files:
        summary = orchestrator.run(file_path=file_path, source_type=args.source)
        if summary.status == "FAILED":
            failed += 1

    return 1 if failed > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
