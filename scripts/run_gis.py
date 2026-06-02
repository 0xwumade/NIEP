#!/usr/bin/env python
# scripts/run_gis.py
"""
CLI entry point for the NCIP GIS visualisation module.

Usage examples:

  # Generate all maps (full suite)
  python scripts/run_gis.py --all

  # Animated choropleth (year-by-year incident counts)
  python scripts/run_gis.py --map choropleth_animated --metric incidents

  # Static choropleth for a single year
  python scripts/run_gis.py --map choropleth_static --year 2014 --metric fatalities

  # Animated heatmap
  python scripts/run_gis.py --map heatmap_animated --weight fatalities

  # Kidnapping cluster map
  python scripts/run_gis.py --map kidnapping_clusters

  # Phase layer map (terrorism spread)
  python scripts/run_gis.py --map phase_layers
  python scripts/run_gis.py --map terrorism_spread

  # Hotspot migration
  python scripts/run_gis.py --map hotspot_migration --window 2
  python scripts/run_gis.py --map hotspot_migration_by_group --window 3

  # Filter by date range
  python scripts/run_gis.py --map heatmap_animated --from 2014-01-01 --to 2016-12-31

  # Load from file instead of DB (for offline use)
  python scripts/run_gis.py --all --from-file data/processed/ncip_clean_2024-01-01_14823records.csv

Exit codes:
  0 — success
  1 — error
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.gis import (
    GISDataLoader, ChoroMap, HeatMap, ClusterMap,
    PhaseLayerMap, HotspotMigration, MapExporter,
)
from src.gis.gis_logger import get_logger

log = get_logger("run_gis")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NCIP GIS Visualisation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("--all",    action="store_true", help="Generate all maps")
    parser.add_argument("--map",    choices=[
        "choropleth_animated", "choropleth_static",
        "heatmap_static", "heatmap_animated", "heatmap_categories",
        "kidnapping_clusters", "all_clusters",
        "phase_layers", "terrorism_spread",
        "hotspot_migration", "hotspot_migration_by_group",
    ])
    parser.add_argument("--from",       dest="date_from", default="2009-07-26")
    parser.add_argument("--to",         dest="date_to",   default="2026-12-31")
    parser.add_argument("--year",       type=int,         default=None)
    parser.add_argument("--metric",     default="incidents",
                        choices=["incidents","fatalities","abducted_count"])
    parser.add_argument("--weight",     default="incidents",
                        choices=["incidents","fatalities","abducted_count","severity"])
    parser.add_argument("--window",     type=int, default=2,
                        help="Time window size in years for hotspot migration")
    parser.add_argument("--admin-level",type=int, default=1, choices=[1, 2],
                        help="1=state, 2=LGA for choropleth")
    parser.add_argument("--from-file",  type=Path, default=None,
                        help="Load incidents from CSV/Parquet file instead of DB")
    parser.add_argument("--output-dir", type=Path, default=Path("data/maps"))
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    loader   = GISDataLoader()
    exporter = MapExporter(map_dir=args.output_dir)

    # Load incident data
    print(f"Loading incidents ({args.date_from} – {args.date_to})...")
    if args.from_file:
        gdf = loader.load_incidents_from_file(args.from_file)
    else:
        gdf = loader.load_incidents(date_from=args.date_from, date_to=args.date_to)

    if gdf.empty:
        print("No incidents loaded. Check DB connection or file path.")
        return 1

    print(f"Loaded {len(gdf)} incidents.")

    # Load boundaries
    print("Loading boundaries...")
    bounds = loader.load_boundaries(admin_level=args.admin_level)
    boundary_name_col = "boundary_name"

    maps_to_build = []
    if args.all:
        maps_to_build = [
            "choropleth_animated", "heatmap_animated", "heatmap_categories",
            "kidnapping_clusters", "phase_layers", "terrorism_spread",
            "hotspot_migration", "hotspot_migration_by_group",
        ]
    elif args.map:
        maps_to_build = [args.map]
    else:
        print("Specify --all or --map <type>")
        return 1

    for map_type in maps_to_build:
        print(f"\nBuilding: {map_type}...")
        try:
            m = _build_map(
                map_type, gdf, bounds, loader, args,
                boundary_name_col=boundary_name_col,
            )
            if m is not None:
                path = exporter.save_map(m, map_type)
                print(f"  → {path}")
        except Exception as exc:
            log.error("Failed to build %s: %s", map_type, exc, exc_info=True)
            print(f"  ✗ Failed: {exc}")

    exporter.write_manifest()
    print(f"\nAll maps saved to: {args.output_dir}")
    return 0


def _build_map(map_type, gdf, bounds, loader, args, boundary_name_col):
    if map_type == "choropleth_animated":
        snapshots = loader.build_annual_snapshots(
            gdf, bounds, metric=args.metric,
            boundary_name_col=boundary_name_col,
        )
        return ChoroMap().build_animated(snapshots, metric=args.metric)

    elif map_type == "choropleth_static":
        year = args.year or int(args.date_from[:4])
        agg  = loader.aggregate_by_boundary(
            gdf, bounds, metric=args.metric,
            boundary_name_col=boundary_name_col, year=year,
        )
        return ChoroMap().build_static(agg, metric=args.metric, year=year)

    elif map_type == "heatmap_static":
        return HeatMap().build_static(gdf, weight_by=args.weight)

    elif map_type == "heatmap_animated":
        return HeatMap().build_animated(gdf, weight_by=args.weight)

    elif map_type == "heatmap_categories":
        return HeatMap().build_category_heatmaps(gdf)

    elif map_type == "kidnapping_clusters":
        return ClusterMap().build_kidnapping_clusters(gdf)

    elif map_type == "all_clusters":
        return ClusterMap().build_all_incidents_clusters(gdf)

    elif map_type == "phase_layers":
        return PhaseLayerMap().build(gdf)

    elif map_type == "terrorism_spread":
        return PhaseLayerMap().build_terrorism_spread(gdf)

    elif map_type == "hotspot_migration":
        return HotspotMigration().build(gdf, window_years=args.window)

    elif map_type == "hotspot_migration_by_group":
        return HotspotMigration().build_by_category_group(gdf, window_years=args.window)

    return None


if __name__ == "__main__":
    sys.exit(main())
