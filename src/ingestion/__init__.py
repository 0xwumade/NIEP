# src/ingestion/__init__.py
# Ingestion pipeline package.
# Public surface: run the pipeline via scripts/run_ingestion.py
# or import PipelineOrchestrator directly for programmatic use.
from .orchestrator import PipelineOrchestrator

__all__ = ["PipelineOrchestrator"]
