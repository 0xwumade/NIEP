# src/ingestion/extractors/__init__.py
from .base      import BaseExtractor
from .acled     import ACLEDExtractor
from .gtd       import GTDExtractor
from .news_csv  import NewsCSVExtractor
from .generic   import GenericExtractor

__all__ = [
    "BaseExtractor",
    "ACLEDExtractor",
    "GTDExtractor",
    "NewsCSVExtractor",
    "GenericExtractor",
]
