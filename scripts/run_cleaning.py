#!/usr/bin/env python
# scripts/run_cleaning.py
"""
CLI entry point for the NCIP data cleaning and evolution tagging pipeline.

Usage examples:

  # Clean a raw CSV file, output CSV + metadata
  python scripts/run_cleaning.py --file data/raw/acled_nigeria.csv

  # Clean and export to CSV + Parquet + GeoJSON
  python scripts/run_cleaning.py --file data/raw/acled_nigeria.csv --formats csv parquet geojson

  # Clean without dropping duplicates (flag only)
  python scripts/run_cleaning.py --file data/raw/incidents.csv --keep-duplicates

  # Clean all CSVs in a directory
  python scripts/run_cleaning.py --dir data/raw/ --formats csv parquet

  # Skip anomaly detection (faster for large files)
  python scripts/run_cleaning.py --file data/raw/gtd_nigeria.xlsx --no-anomaly

Exit codes:
  0 — success
  1 — file not found or pipeline error
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src.cleaning import CleaningPipeline, CleanDataExporter


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NCIP Data Cleaning & Evolution Tagging Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--file", "-f", type=Path, help="Input file (CSV, Excel, GeoJSON)")
    group.add_argument("--dir",  "-d", type=Path, help="Directory of input files")

    parser.add_argument(
        "--formats", nargs="+", default=["csv"],
        choices=["csv", "parquet", "geojson"],
        help="Output formats (default: csv)",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=Path("data/processed"),
        help="Output directory (default: data/processed)",
    )
    parser.add_argument(
        "--keep-duplicates", action="store_true",
        help="Flag duplicates but do not drop them",
    )
    parser.add_argument(
        "--no-anomaly", action="store_true",
        help="Skip anomaly detection (faster for large files)",
    )
    parser.add_argument(
        "--pattern", default="*.csv",
        help="Glob pattern when using --dir (default: *.csv)",
    )
    return parser.parse_args()


def _read_file(path: Path) -> pd.DataFrame | None:
    """Read CSV, Excel, or GeoJSON into a DataFrame."""
    suffix = path.suffix.lower()
    try:
        if suffix == ".csv":
            return pd.read_csv(path, dtype=str, keep_default_na=False)
        elif suffix in (".xlsx", ".xls"):
            return pd.read_excel(path, dtype=str, keep_default_na=False)
        elif suffix in (".json", ".geojson"):
            import json
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if "features" in data:
                rows = []
                for feat in data["features"]:
                    row = feat.get("properties", {}).copy()
                    geom = feat.get("geometry", {})
                    if geom and geom.get("type") == "Point":
                        coords = geom.get("coordinates", [])
                        if len(coords) >= 2:
                            row["longitude"] = coords[0]
                            row["latitude"]  = coords[1]
                    rows.append(row)
                return pd.DataFrame(rows)
            return pd.DataFrame(data if isinstance(data, list) else [data])
        else:
            print(f"Unsupported file format: {suffix}")
            return None
    except Exception as exc:
        print(f"Error reading {path}: {exc}")
        return None


def process_file(
    path:            Path,
    pipeline:        CleaningPipeline,
    exporter:        CleanDataExporter,
    formats:         list[str],
) -> bool:
    print(f"\n→ Processing: {path.name}")
    df = _read_file(path)
    if df is None:
        return False

    print(f"  Loaded {len(df)} records")
    clean_df, report = pipeline.run(df)
    print(report.summary())

    output_paths = exporter.export(clean_df, formats=formats, tag=path.stem)
    for fmt, out_path in output_paths.items():
        print(f"  [{fmt.upper()}] → {out_path}")

    return True


def main() -> int:
    args = parse_args()

    pipeline = CleaningPipeline(
        drop_duplicates       = not args.keep_duplicates,
        run_anomaly_detection = not args.no_anomaly,
    )
    exporter = CleanDataExporter(output_dir=args.output_dir)

    files: list[Path] = []
    if args.file:
        files = [args.file]
    elif args.dir:
        files = sorted(args.dir.glob(args.pattern))
        if not files:
            print(f"No files found in {args.dir} matching '{args.pattern}'")
            return 1

    failed = 0
    for f in files:
        if not process_file(f, pipeline, exporter, args.formats):
            failed += 1

    return 1 if failed > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
