#!/usr/bin/env python
# scripts/run_analytics.py
"""
CLI entry point for the NCIP analytics engine.

Usage examples:

  # Generate the full 2009–2026 evolution report
  python scripts/run_analytics.py --report full

  # Run a single query
  python scripts/run_analytics.py --query attacks_per_year
  python scripts/run_analytics.py --query phase_comparison
  python scripts/run_analytics.py --query terrorism_vs_banditry
  python scripts/run_analytics.py --query kidnapping_trends
  python scripts/run_analytics.py --query actor_timelines --actors BOKO_HARAM_JAS ISWAP
  python scripts/run_analytics.py --query regional_spread --group-by state
  python scripts/run_analytics.py --query casualty_trends
  python scripts/run_analytics.py --query hotspot_ranking --top-n 20
  python scripts/run_analytics.py --query risk_scores

  # Filter by date range
  python scripts/run_analytics.py --query attacks_per_year --from 2014-01-01 --to 2016-12-31

  # Filter by category
  python scripts/run_analytics.py --query casualty_trends --categories KIDNAPPING SCHOOL_ABDUCTION

  # Skip cache
  python scripts/run_analytics.py --report full --no-cache

Exit codes:
  0 — success
  1 — error
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.analytics import AnalyticsEngine, RiskScorer
from src.analytics.evolution_report import EvolutionReportGenerator


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NCIP Analytics Engine",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--report", choices=["full"],
        help="Generate a full evolution report",
    )
    parser.add_argument(
        "--query", choices=[
            "attacks_per_year", "phase_comparison", "terrorism_vs_banditry",
            "kidnapping_trends", "school_abduction", "actor_timelines",
            "regional_spread", "casualty_trends", "hotspot_ranking",
            "category_breakdown", "risk_scores", "data_coverage",
        ],
        help="Run a single analytics query",
    )
    parser.add_argument("--from",  dest="date_from", default="2009-07-26")
    parser.add_argument("--to",    dest="date_to",   default=None)
    parser.add_argument("--categories", nargs="+", default=None)
    parser.add_argument("--states",     nargs="+", default=None)
    parser.add_argument("--actors",     nargs="+", default=None)
    parser.add_argument("--group-by",   default="state",
                        choices=["state","lga","zone"])
    parser.add_argument("--top-n",      type=int, default=20)
    parser.add_argument("--freq",       default="Y",
                        choices=["Y","Q","M","W"])
    parser.add_argument("--no-cache",   action="store_true")
    parser.add_argument("--output-dir", default="data/analytics")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.report == "full":
        gen = EvolutionReportGenerator(
            output_dir=args.output_dir,
            use_cache=not args.no_cache,
        )
        paths = gen.run()
        print(f"\nEvolution report written to: {args.output_dir}")
        for name, path in paths.items():
            print(f"  {name}: {path}")
        return 0

    if args.query:
        engine = AnalyticsEngine(use_cache=not args.no_cache)
        scorer = RiskScorer()

        kw = dict(
            date_from=args.date_from,
            date_to=args.date_to,
        )

        query_map = {
            "attacks_per_year":    lambda: engine.attacks_per_year(**kw,
                                        category_codes=args.categories,
                                        states=args.states),
            "phase_comparison":    lambda: engine.phase_comparison(**kw,
                                        category_codes=args.categories),
            "terrorism_vs_banditry": lambda: engine.terrorism_vs_banditry(**kw,
                                        states=args.states, freq=args.freq),
            "kidnapping_trends":   lambda: engine.kidnapping_trends(**kw,
                                        states=args.states, freq=args.freq),
            "school_abduction":    lambda: engine.school_abduction_detail(**kw),
            "actor_timelines":     lambda: engine.actor_timelines(**kw,
                                        actor_codes=args.actors,
                                        states=args.states, freq=args.freq),
            "regional_spread":     lambda: engine.regional_spread(**kw,
                                        category_codes=args.categories,
                                        group_by=args.group_by,
                                        top_n=args.top_n),
            "casualty_trends":     lambda: engine.casualty_trends(**kw,
                                        category_codes=args.categories,
                                        states=args.states, freq=args.freq),
            "hotspot_ranking":     lambda: engine.hotspot_ranking(**kw,
                                        category_codes=args.categories,
                                        top_n=args.top_n),
            "category_breakdown":  lambda: engine.category_breakdown(**kw),
            "risk_scores":         lambda: scorer.compute(
                                        date_from=args.date_from,
                                        date_to=args.date_to,
                                        category_codes=args.categories,
                                        states=args.states),
            "data_coverage":       lambda: engine.data_coverage(),
        }

        fn = query_map.get(args.query)
        if fn is None:
            print(f"Unknown query: {args.query}")
            return 1

        df = fn()
        if df.empty:
            print("No results returned.")
            return 0

        print(df.to_string())
        print(f"\n{len(df)} rows")
        return 0

    print("Specify --report full or --query <name>")
    return 1


if __name__ == "__main__":
    sys.exit(main())
