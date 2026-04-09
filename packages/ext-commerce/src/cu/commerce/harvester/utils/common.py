"""
Common utilities for data processing, cleaning, and normalization.
"""

from decimal import Decimal, InvalidOperation
from typing import Any, Optional


def clean_string(value: Any) -> str:
    """Normalize string: strip whitespace, remove BOM."""
    if value is None:
        return ""
    s = str(value)
    # Remove BOM
    if s.startswith("\ufeff"):
        s = s[1:]
    return s.strip()


def parse_decimal(value: Any, default: Optional[Decimal] = None) -> Optional[Decimal]:
    """
    Parse a value to Decimal robustly.
    Handles '1 200,50', '1200.50', etc.
    """
    if value is None:
        return default

    if isinstance(value, Decimal):
        return value

    if isinstance(value, (int, float)):
        return Decimal(str(value))

    s = str(value).strip()
    if not s or s == "-":
        return default

    # Handle common formats
    # Remove spaces (thousands separator)
    s = s.replace(" ", "").replace("\xa0", "")  # non-breaking space

    # Replace comma with dot
    s = s.replace(",", ".")

    try:
        return Decimal(s)
    except InvalidOperation:
        return default


def normalize_sku(sku: str) -> str:
    """Standardize SKU format (optional logic)."""
    if not sku:
        return ""
    return str(sku).strip()
