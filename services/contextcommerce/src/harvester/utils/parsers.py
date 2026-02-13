"""
Safe parsing utilities for harvester.
"""

import math
from typing import Any, Optional
from decimal import Decimal, InvalidOperation


def safe_float(val: Any) -> Optional[float]:
    """Safely parse a value to float, returning None if invalid."""
    if val is None or val == "":
        return None
    try:
        f = float(val)
        if math.isnan(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def safe_str(val: Any) -> Optional[str]:
    """Safely convert to stripped string, returning None for empty values."""
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def parse_stock_quantity(val: Any, threshold_many: float = 100.0) -> Optional[float]:
    """Parse stock quantity, handling numeric and common text representations."""
    if val is None:
        return None

    f = safe_float(val)
    if f is not None:
        return max(0.0, f)

    s = str(val).lower().strip()
    if not s:
        return None

    # High stock
    if any(x in s for x in ["багато", "many", "++", "yes", "є", "есть"]):
        return threshold_many

    # Low/Medium stock
    if any(x in s for x in ["мало", "low", "+"]):
        return 10.0

    # No stock
    if any(x in s for x in ["немає", "no", "-", "absent"]):
        return 0.0

    return None


def parse_decimal(value: Any, default: Optional[Decimal] = None) -> Optional[Decimal]:
    """Robust decimal parsing."""
    if value is None:
        return default

    if isinstance(value, Decimal):
        return value

    if isinstance(value, (int, float)):
        return Decimal(str(value))

    s = str(value).strip()
    if not s or s == "-":
        return default

    s = s.replace(" ", "").replace("\xa0", "").replace(",", ".")

    try:
        return Decimal(s)
    except InvalidOperation:
        return default
