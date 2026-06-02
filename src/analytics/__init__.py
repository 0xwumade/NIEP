# src/analytics/__init__.py
"""
NCIP Analytics Engine — 2009–2026 insecurity evolution analysis.

Public surface:
    AnalyticsEngine   — main entry point; all query methods live here
    CacheManager      — read/write analytics_cache table
    RiskScorer        — LGA-level historical risk score computation

Typical usage:
    from src.analytics import AnalyticsEngine

    engine = AnalyticsEngine()

    # Attacks per year
    df = engine.attacks_per_year()

    # Phase-based comparison
    df = engine.phase_comparison(metrics=["incidents", "fatalities", "abducted"])

    # Kidnapping trends
    df = engine.kidnapping_trends(freq="M")

    # Terrorism vs banditry evolution
    df = engine.terrorism_vs_banditry(freq="Y")

    # Actor activity timelines
    df = engine.actor_timelines(actor_codes=["BOKO_HARAM_JAS", "ISWAP", "BANDITS_NW"])

    # Regional spread
    df = engine.regional_spread(group_by="state")

    # Fatality and abduction trends
    df = engine.casualty_trends(freq="Y")
"""

from .engine      import AnalyticsEngine
from .cache       import CacheManager
from .risk        import RiskScorer

__all__ = ["AnalyticsEngine", "CacheManager", "RiskScorer"]
