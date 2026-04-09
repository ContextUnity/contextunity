"""
Transformation utilities for harvester.
"""

from typing import Any, Callable, Dict, List, Optional, Tuple

from cu.commerce.harvester.utils.parsers import safe_float


def extract_prices(
    column_map: Dict[str, Any],
    get_val: Callable[[Any], Any],
    skip_equal: Optional[Tuple[str, str]] = None,
) -> Dict[str, float]:
    """Extract prices from a row using a column mapping."""
    prices: Dict[str, float] = {}
    for name, idx in column_map.items():
        val = safe_float(get_val(idx))
        if val is not None and val > 0:
            prices[name] = val

    if skip_equal and skip_equal[0] in prices and skip_equal[1] in prices:
        if prices[skip_equal[0]] == prices[skip_equal[1]]:
            del prices[skip_equal[1]]

    return prices


def deduplicate_skus(
    items: List[Dict[str, Any]],
    sku_field: str = "original_sku",
    variant_fields: Any = None,
) -> List[Dict[str, Any]]:
    """Append variant suffix to SKUs deterministically."""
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
