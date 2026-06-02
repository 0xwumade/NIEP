# src/analytics/evolution_report.py
"""
Evolution trend report generator.

Produces a structured set of DataFrames covering the full 2009–2026
insecurity evolution narrative.  Each output is saved to data/analytics/.

Outputs:
  01_attacks_per_year.csv
  02_phase_comparison.csv
  03_terrorism_vs_banditry_annual.csv
  04_kidnapping_trends_annual.csv
  05_school_abduction_detail.csv
  06_actor_timelines_annual.csv
  07_regional_spread_state.csv
  08_regional_spread_lga_top50.csv
  09_zone_comparison_annual.csv
  10_casualty_trends_annual.csv
  11_category_breakdown_annual.csv
  12_hotspot_ranking_top20.csv
  13_risk_scores_all_lgas.csv
  14_data_coverage.csv
  evolution_report_metadata.json

Usage:
    from src.analytics.evolution_report import EvolutionReportGenerator
    gen = EvolutionReportGenerator()
    gen.run()
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

from src.analytics.engine import AnalyticsEngine
from src.analytics.risk   import RiskScorer
from src.analytics.analytics_logger import get_logger

log = get_logger("evolution_report")

_OUTPUT_DIR = Path("data/analytics")


class EvolutionReportGenerator:
    """
    Generates the full 2009–2026 evolution report as CSV files.

    Usage:
        gen = EvolutionReportGenerator()
        gen.run()
    """

    def __init__(
        self,
        output_dir:  str | Path = _OUTPUT_DIR,
        use_cache:   bool       = True,
    ) -> None:
        self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)
        self._engine = AnalyticsEngine(use_cache=use_cache)
        self._scorer = RiskScorer()
        self._manifest: dict[str, str] = {}

    def run(self) -> dict[str, Path]:
        """Run all report sections and return a manifest of output paths."""
        log.info("=== Evolution report generation started ===")
        t_start = datetime.now(timezone.utc)

        steps = [
            ("01_attacks_per_year",          self._attacks_per_year),
            ("02_phase_comparison",          self._phase_comparison),
            ("03_terrorism_vs_banditry",     self._terrorism_vs_banditry),
            ("04_kidnapping_trends",         self._kidnapping_trends),
            ("05_school_abduction_detail",   self._school_abduction_detail),
            ("06_actor_timelines",           self._actor_timelines),
            ("07_regional_spread_state",     self._regional_spread_state),
            ("08_regional_spread_lga_top50", self._regional_spread_lga),
            ("09_zone_comparison",           self._zone_comparison),
            ("10_casualty_trends",           self._casualty_trends),
            ("11_category_breakdown",        self._category_breakdown),
            ("12_hotspot_ranking_top20",     self._hotspot_ranking),
            ("13_risk_scores",               self._risk_scores),
            ("14_data_coverage",             self._data_coverage),
        ]

        output_paths: dict[str, Path] = {}
        for name, fn in steps:
            try:
                df = fn()
                path = self._save(df, name)
                output_paths[name] = path
                log.info("  ✓ %s → %s (%d rows)", name, path.name, len(df))
            except Exception as exc:
                log.error("  ✗ %s failed: %s", name, exc, exc_info=True)

        # Write metadata
        elapsed = (datetime.now(timezone.utc) - t_start).total_seconds()
        meta = {
            "generated_at":    t_start.isoformat(),
            "elapsed_seconds": round(elapsed, 1),
            "outputs":         {k: str(v) for k, v in output_paths.items()},
            "risk_metadata":   self._scorer.get_metadata(),
        }
        meta_path = self._output_dir / "evolution_report_metadata.json"
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, default=str)
        output_paths["metadata"] = meta_path

        log.info(
            "=== Evolution report complete: %d outputs in %.1fs ===",
            len(output_paths), elapsed,
        )
        return output_paths

    # ------------------------------------------------------------------
    # Report sections
    # ------------------------------------------------------------------

    def _attacks_per_year(self) -> pd.DataFrame:
        return self._engine.attacks_per_year()

    def _phase_comparison(self) -> pd.DataFrame:
        return self._engine.phase_comparison()

    def _terrorism_vs_banditry(self) -> pd.DataFrame:
        return self._engine.terrorism_vs_banditry(freq="Y")

    def _kidnapping_trends(self) -> pd.DataFrame:
        return self._engine.kidnapping_trends(freq="Y")

    def _school_abduction_detail(self) -> pd.DataFrame:
        return self._engine.school_abduction_detail()

    def _actor_timelines(self) -> pd.DataFrame:
        return self._engine.actor_timelines(
            actor_codes=["BOKO_HARAM_JAS", "ISWAP", "BANDITS_NW", "CJTF"],
            freq="Y",
        )

    def _regional_spread_state(self) -> pd.DataFrame:
        return self._engine.regional_spread(group_by="state")

    def _regional_spread_lga(self) -> pd.DataFrame:
        return self._engine.regional_spread(group_by="lga", top_n=50)

    def _zone_comparison(self) -> pd.DataFrame:
        return self._engine.regional_spread(group_by="zone")

    def _casualty_trends(self) -> pd.DataFrame:
        return self._engine.casualty_trends(freq="Y")

    def _category_breakdown(self) -> pd.DataFrame:
        return self._engine.category_breakdown()

    def _hotspot_ranking(self) -> pd.DataFrame:
        return self._engine.hotspot_ranking(top_n=20)

    def _risk_scores(self) -> pd.DataFrame:
        return self._scorer.compute()

    def _data_coverage(self) -> pd.DataFrame:
        return self._engine.data_coverage()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _save(self, df: pd.DataFrame, name: str) -> Path:
        path = self._output_dir / f"{name}.csv"
        # Convert period/categorical columns to string
        out = df.copy()
        for col in out.columns:
            if hasattr(out[col], "dt") and hasattr(out[col].dt, "strftime"):
                out[col] = out[col].astype(str)
            elif str(out[col].dtype) == "category":
                out[col] = out[col].astype(str)
        out.to_csv(path, index=True, encoding="utf-8")
        return path
