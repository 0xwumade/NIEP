# src/cleaning/pipeline.py
"""
CleaningPipeline — orchestrates all cleaning passes on a DataFrame.

Pass execution order:
  1. state_lga_pass       — normalise state/LGA names, fill zones
  2. category_pass        — classify/reclassify incident categories
  3. actor_pass           — normalise actor names with evolution logic
  4. phase_pass           — assign conflict phases
  5. coordinate_pass      — validate + geocode coordinates
  6. casualty_pass        — validate casualty counts
  7. early_data_pass      — 2009–2012 data quality adjustments
  8. duplicate_pass       — flag duplicates (drop if drop_duplicates=True)
  9. DataQualityScorer    — score each record 0–100
  10. AnomalyDetector     — flag statistical + logical anomalies
  11. schema enforcement  — ensure all output columns are present

Usage:
    from src.cleaning import CleaningPipeline

    pipeline = CleaningPipeline(drop_duplicates=True)
    clean_df, report = pipeline.run(raw_df)
    print(report.summary())
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

import pandas as pd

from src.cleaning.passes import (
    state_lga_pass, actor_pass, category_pass, phase_pass,
    coordinate_pass, duplicate_pass, early_data_pass, casualty_pass,
)
from src.cleaning.passes._base import PassResult
from src.cleaning.quality  import DataQualityScorer
from src.cleaning.anomaly  import AnomalyDetector
from src.cleaning.schema   import enforce_schema
from src.cleaning.cleaning_logger import get_logger

log = get_logger("pipeline")


@dataclass
class CleaningReport:
    """Summary of a cleaning pipeline run."""
    records_in:      int = 0
    records_out:     int = 0
    duplicates_dropped: int = 0
    pass_results:    list[PassResult] = field(default_factory=list)
    anomaly_count:   int = 0
    quality_mean:    float = 0.0
    quality_min:     int = 0
    quality_max:     int = 0
    elapsed_seconds: float = 0.0

    def summary(self) -> str:
        lines = [
            "╔══════════════════════════════════════════════════╗",
            "║        NCIP CLEANING PIPELINE REPORT             ║",
            "╠══════════════════════════════════════════════════╣",
            f"║  Records in          : {self.records_in:<26} ║",
            f"║  Records out         : {self.records_out:<26} ║",
            f"║  Duplicates dropped  : {self.duplicates_dropped:<26} ║",
            f"║  Anomalies flagged   : {self.anomaly_count:<26} ║",
            f"║  Quality score mean  : {self.quality_mean:<26.1f} ║",
            f"║  Quality score range : {self.quality_min}–{self.quality_max:<24} ║",
            f"║  Elapsed             : {self.elapsed_seconds:<25.2f}s ║",
            "╠══════════════════════════════════════════════════╣",
            "║  Pass results:                                   ║",
        ]
        for pr in self.pass_results:
            lines.append(
                f"║    {pr.pass_name:<22}: {pr.records_changed:>5} changed, "
                f"{pr.records_dropped:>4} dropped ║"
            )
        lines.append("╚══════════════════════════════════════════════════╝")
        return "\n".join(lines)


class CleaningPipeline:
    """
    Orchestrates all cleaning passes on a Pandas DataFrame.

    Args:
        drop_duplicates: If True, rows flagged as DUPLICATE are removed
                         from the output DataFrame.  Default: True.
        run_anomaly_detection: If True, run the AnomalyDetector after
                               quality scoring.  Default: True.
    """

    def __init__(
        self,
        drop_duplicates:        bool = True,
        run_anomaly_detection:  bool = True,
    ) -> None:
        self._drop_duplicates       = drop_duplicates
        self._run_anomaly_detection = run_anomaly_detection
        self._scorer   = DataQualityScorer()
        self._detector = AnomalyDetector()

    def run(
        self,
        df: pd.DataFrame,
    ) -> tuple[pd.DataFrame, CleaningReport]:
        """
        Run the full cleaning pipeline on df.

        Returns:
            (clean_df, CleaningReport)
        """
        t_start = time.monotonic()
        report  = CleaningReport(records_in=len(df))

        log.info("=== Cleaning pipeline started: %d records ===", len(df))

        # --- Cleaning passes ---
        passes = [
            ("state_lga",   state_lga_pass),
            ("category",    category_pass),
            ("actor",       actor_pass),
            ("phase",       phase_pass),
            ("coordinate",  coordinate_pass),
            ("casualty",    casualty_pass),
            ("early_data",  early_data_pass),
            ("duplicate",   duplicate_pass),
        ]

        for name, pass_fn in passes:
            try:
                df, pass_result = pass_fn(df)
                report.pass_results.append(pass_result)
                log.debug("Pass '%s' complete: %d changed", name, pass_result.records_changed)
            except Exception as exc:
                log.error("Pass '%s' failed: %s", name, exc, exc_info=True)
                # Non-fatal — continue with remaining passes

        # --- Drop duplicates ---
        if self._drop_duplicates and "dq_is_duplicate" in df.columns:
            before = len(df)
            df = df[~df["dq_is_duplicate"].fillna(False)].reset_index(drop=True)
            report.duplicates_dropped = before - len(df)
            log.info("Dropped %d duplicate records", report.duplicates_dropped)

        # --- Quality scoring ---
        df = self._scorer.score(df)

        # --- Anomaly detection ---
        if self._run_anomaly_detection:
            df = self._detector.detect(df)
            report.anomaly_count = int(df["dq_is_anomaly"].sum()) if "dq_is_anomaly" in df.columns else 0

        # --- Schema enforcement ---
        df = enforce_schema(df)

        # --- Finalise report ---
        report.records_out   = len(df)
        report.elapsed_seconds = time.monotonic() - t_start

        if "dq_score" in df.columns:
            scores = pd.to_numeric(df["dq_score"], errors="coerce").dropna()
            if len(scores):
                report.quality_mean = float(scores.mean())
                report.quality_min  = int(scores.min())
                report.quality_max  = int(scores.max())

        log.info(
            "=== Cleaning pipeline complete: %d in → %d out, "
            "mean quality=%.1f, anomalies=%d, elapsed=%.2fs ===",
            report.records_in, report.records_out,
            report.quality_mean, report.anomaly_count,
            report.elapsed_seconds,
        )
        log.info("\n%s", report.summary())

        return df, report
