# src/cleaning/__init__.py
"""
NCIP Data Cleaning & Evolution Tagging System.

Public surface:
    CleaningPipeline   — orchestrates all cleaning passes on a DataFrame
    DataQualityScorer  — scores each record 0–100
    AnomalyDetector    — flags statistical and logical anomalies
    CleanDataExporter  — writes the clean dataset to CSV / Parquet / GeoJSON

Typical usage:
    from src.cleaning import CleaningPipeline, CleanDataExporter

    pipeline = CleaningPipeline()
    clean_df, report = pipeline.run(raw_df)

    exporter = CleanDataExporter()
    exporter.export(clean_df, output_dir="data/processed/")
"""

from .pipeline      import CleaningPipeline
from .quality       import DataQualityScorer
from .anomaly       import AnomalyDetector
from .exporter      import CleanDataExporter

__all__ = [
    "CleaningPipeline",
    "DataQualityScorer",
    "AnomalyDetector",
    "CleanDataExporter",
]
