"""
Harvester utilities.
"""

from .parsers import safe_float, safe_str, parse_stock_quantity, parse_decimal
from .transform import extract_prices, deduplicate_skus
from .common import clean_string, normalize_sku
from .normalizer import TaxonomyService, get_normalizer, MatchResult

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
