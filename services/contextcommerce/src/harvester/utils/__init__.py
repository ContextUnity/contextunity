"""
Harvester utilities.
"""

from .common import clean_string, normalize_sku
from .normalizer import MatchResult, TaxonomyService, get_normalizer
from .parsers import parse_decimal, parse_stock_quantity, safe_float, safe_str
from .transform import deduplicate_skus, extract_prices

# Backward compatibility aliases
TaxonomyNormalizer = TaxonomyService
NormalizationResult = MatchResult

__all__ = [
    "safe_float",
    "safe_str",
    "parse_stock_quantity",
    "parse_decimal",
    "extract_prices",
    "deduplicate_skus",
    "clean_string",
    "normalize_sku",
    "TaxonomyService",
    "TaxonomyNormalizer",  # Backward compat
    "get_normalizer",
    "MatchResult",
    "NormalizationResult",  # Backward compat
]
