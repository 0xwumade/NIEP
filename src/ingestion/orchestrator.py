# src/ingestion/orchestrator.py
"""
Pipeline Orchestrator — coordinates the full ETL workflow.

Workflow per file:
  1. Select extractor based on source type
  2. Extract → stream of NormalizedRecord | RejectedRecord
  3. Validate each NormalizedRecord
  4. Deduplicate against batch + database
  5. Stage valid records in Loader
  6. Flush and finalize (write ingestion_log, invalidate cache)
  7. Print/log summary report

Usage (programmatic):
    from src.ingestion import PipelineOrchestrator
    orchestrator = PipelineOrchestrator()
    summary = orchestrator.run(file_path="data/raw/acled_2023.csv", source_type="acled")

Usage (CLI):
    python scripts/run_ingestion.py --file data/raw/acled_2023.csv --source acled
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from src.storage.db import get_engine
from src.ingestion.extractors import (
    ACLEDExtractor, GTDExtractor, NewsCSVExtractor, GenericExtractor
)
from src.ingestion.validator         import validate
from src.ingestion.deduplicator      import Deduplicator
from src.ingestion.loader            import Loader
from src.ingestion.transformers      import enrich_record
from src.ingestion.models            import (
    NormalizedRecord, RejectedRecord, IngestionSummary, RejectionReason
)
from src.ingestion.pipeline_logger   import get_logger

log = get_logger("orchestrator")

# Map source_type string → extractor class
_EXTRACTOR_REGISTRY: dict[str, type] = {
    "acled":   ACLEDExtractor,
    "gtd":     GTDExtractor,
    "news":    NewsCSVExtractor,
    "generic": GenericExtractor,
}


class PipelineOrchestrator:
    """
    Coordinates the full ingestion ETL pipeline for a single file.

    Designed to be instantiated once per process and called multiple
    times (one call per file).
    """

    def __init__(
        self,
        batch_size:       int = 500,
        pipeline_version: str = "1.0.0",
    ) -> None:
        self._batch_size       = batch_size
        self._pipeline_version = pipeline_version
        self._engine           = get_engine(role="ingest")

    def run(
        self,
        file_path:   str | Path,
        source_type: str = "generic",
    ) -> IngestionSummary:
        """
        Run the full ETL pipeline for one file.

        Args:
            file_path:   Path to the input file (CSV, Excel, GeoJSON).
            source_type: One of 'acled', 'gtd', 'news', 'generic'.

        Returns:
            IngestionSummary with counts and status.
        """
        file_path = Path(file_path)
        source_type = source_type.lower().strip()

        summary = IngestionSummary(
            source_file      = str(file_path),
            source_code      = source_type.upper(),
            pipeline_version = self._pipeline_version,
        )

        log.info(
            "=== Pipeline run started: %s (source_type=%s) ===",
            file_path.name, source_type,
            extra={"run_id": summary.run_id, "file": str(file_path)},
        )
        t_start = time.monotonic()

        # --- Select extractor ---
        extractor_cls = _EXTRACTOR_REGISTRY.get(source_type)
        if extractor_cls is None:
            msg = (
                f"Unknown source_type '{source_type}'. "
                f"Valid options: {list(_EXTRACTOR_REGISTRY)}"
            )
            log.error(msg)
            summary.status        = "FAILED"
            summary.error_message = msg
            return summary

        extractor = extractor_cls()

        # --- File existence check ---
        if not file_path.exists():
            msg = f"File not found: {file_path}"
            log.error(msg)
            summary.status        = "FAILED"
            summary.error_message = msg
            return summary

        # --- Open DB connection and run ETL ---
        try:
            with self._engine.connect() as conn:
                dedup  = Deduplicator(conn)
                loader = Loader(
                    conn,
                    batch_size       = self._batch_size,
                    run_id           = summary.run_id,
                    pipeline_version = self._pipeline_version,
                )

                for item in extractor.extract(file_path):
                    summary.records_processed += 1

                    # --- File-level error ---
                    if isinstance(item, RejectedRecord):
                        if item.reason == RejectionReason.FILE_ERROR:
                            log.error(
                                "File-level error: %s", item.detail,
                                extra={"file": str(file_path)},
                            )
                            summary.status        = "FAILED"
                            summary.error_message = item.detail
                            return summary
                        summary.record_rejection(item.reason)
                        log.debug(
                            "Rejected [%s] row=%s: %s",
                            item.reason.value, item.raw_row_index, item.detail,
                        )
                        continue

                    # --- Validate ---
                    result = validate(item)
                    if isinstance(result, RejectedRecord):
                        summary.record_rejection(result.reason)
                        continue

                    # --- Enrich (actor normalisation, phase tagging,
                    #     early-period handling, reliability re-score) ---
                    result = enrich_record(result)

                    # --- Deduplicate ---
                    if dedup.is_duplicate(result):
                        summary.record_rejection(RejectionReason.DUPLICATE_RECORD)
                        continue

                    # --- Stage for load ---
                    dedup.mark_seen(result)
                    loader.stage(result)
                    summary.records_accepted += 1

                # --- Finalize ---
                summary.status = (
                    "COMPLETED" if summary.records_rejected == 0
                    else "PARTIAL"
                )
                loader.finalize(summary)

        except Exception as exc:
            log.exception("Pipeline run failed with unhandled exception: %s", exc)
            summary.status        = "FAILED"
            summary.error_message = str(exc)

        elapsed = time.monotonic() - t_start
        self._print_summary(summary, elapsed)
        return summary

    # ------------------------------------------------------------------
    # Summary report (Requirement 3.6)
    # ------------------------------------------------------------------

    def _print_summary(self, summary: IngestionSummary, elapsed: float) -> None:
        """Log the ingestion summary report."""
        log.info(
            "\n"
            "╔══════════════════════════════════════════════════╗\n"
            "║         NCIP INGESTION SUMMARY REPORT            ║\n"
            "╠══════════════════════════════════════════════════╣\n"
            "║  Run ID      : %-34s ║\n"
            "║  File        : %-34s ║\n"
            "║  Source type : %-34s ║\n"
            "║  Status      : %-34s ║\n"
            "╠══════════════════════════════════════════════════╣\n"
            "║  Processed   : %-34d ║\n"
            "║  Accepted    : %-34d ║\n"
            "║  Rejected    : %-34d ║\n"
            "║  Duplicates  : %-34d ║\n"
            "╠══════════════════════════════════════════════════╣\n"
            "║  Rejection breakdown:                            ║\n"
            "%s"
            "╠══════════════════════════════════════════════════╣\n"
            "║  Elapsed     : %-31.2fs ║\n"
            "╚══════════════════════════════════════════════════╝",
            summary.run_id[:34],
            Path(summary.source_file).name[:34],
            summary.source_code[:34],
            summary.status[:34],
            summary.records_processed,
            summary.records_accepted,
            summary.records_rejected,
            summary.records_duplicate,
            "".join(
                f"║    {r.value:<18}: {n:<26} ║\n"
                for r, n in summary.rejection_counts.items()
            ),
            elapsed,
        )
