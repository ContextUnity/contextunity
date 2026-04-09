"""Common utilities for supplier transformers.

These are pure functions used by supplier-specific transformers
for parsing, price extraction, and SKU deduplication.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any, Callable

from harvester.schemas import RawProduct


def safe_float(val: Any) -> float | None:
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


def safe_str(val: Any) -> str | None:
    """Safely convert to stripped string, returning None for empty values."""
    if val is None:
        return None
    s = str(val).strip()
    return s if s else None


def parse_stock_quantity(val: Any, threshold_many: float = 100.0) -> float | None:
    """Parse stock quantity, handling numeric and common text representations.

    Handles Cyrillic/text: 'багато'→100, 'мало'→10, 'немає'→0.
    """
    if val is None:
        return None

    f = safe_float(val)
    if f is not None:
        return max(0.0, f)

    s = str(val).lower().strip()
    if not s:
        return None

    if any(x in s for x in ["багато", "many", "++", "yes", "є", "есть"]):
        return threshold_many
    if any(x in s for x in ["мало", "low", "+"]):
        return 10.0
    if any(x in s for x in ["немає", "no", "-", "absent"]):
        return 0.0

    return None


def extract_prices(
    column_map: dict[str, Any],
    get_val: Callable[[Any], Any],
    skip_equal: tuple[str, str] | None = None,
) -> dict[str, float]:
    """Extract prices from a row using a column mapping.

    Args:
        column_map: Dict mapping price column names to column indices/keys
        get_val: Function to get value by index/key
        skip_equal: Optional (col1, col2) - skip col2 if equal to col1
    """
    prices: dict[str, float] = {}
    for name, idx in column_map.items():
        val = safe_float(get_val(idx))
        if val is not None and val > 0:
            prices[name] = val

    if skip_equal and skip_equal[0] in prices and skip_equal[1] in prices:
        if prices[skip_equal[0]] == prices[skip_equal[1]]:
            del prices[skip_equal[1]]

    return prices


def deduplicate_skus(
    items: list[RawProduct],
    sku_field: str = "original_sku",
    variant_fields: str | list[str] = None,
) -> list[RawProduct]:
    """Append variant suffix to SKUs deterministically.

    If an item has variant fields (color, size), they are appended
    to the SKU to create a unique identifier.
    """
    if variant_fields is None:
        variant_fields = ["color", "size"]
    if isinstance(variant_fields, str):
        variant_fields = [variant_fields]

    for item in items:
        sku = item.get(sku_field, "")
        if not sku:
            continue

        parts = []
        extra_attrs = item.get("extra_attrs", {})

        for field in variant_fields:
            val = extra_attrs.get(field) or item.get(field)
            if val:
                val_str = str(val).strip()
                if val_str:
                    parts.append(val_str)

        if parts:
            suffix = "-".join(parts)
            if f"-({suffix})" in sku or f"-{suffix}" in sku:
                continue
            item[sku_field] = f"{sku}-({suffix})"

    return items


def extract_date_from_filename(filename: str) -> str | None:
    """Extract date from filename patterns like 'file_2026-02-25.xls'."""
    m = re.search(r"(\d{4}-\d{2}-\d{2})", filename)
    if m:
        return m.group(1)
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", filename)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.search(r"(\d{2})\.(\d{2}),(\d{2})", filename)
    if m:
        return f"20{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


def today_iso() -> str:
    """Return today's date as ISO string."""
    return datetime.now().strftime("%Y-%m-%d")
