"""Centralized schemas for ContextCommerce Harvester data."""

from typing import Any, NotRequired, TypedDict


class HarvesterTaxonomySummary(TypedDict):
    """Summary of operations for a taxonomy mapping."""

    colors: list[str]
    size_groups: dict[str, Any]
    total_color_synonyms: int
    total_size_synonyms: int


class RawProduct(TypedDict, total=False):
    """A generic raw product parsed from CSV/Excel via ingest.

    Contains arbitrary keys from the source file, but typically includes:
    """

    id: str | int
    name: str
    price: float | str
    prices: dict[str, Any]
    stock_qty: int | str | float
    sku: str
    original_sku: str
    brand: str
    category: str
    currency: str
    date: str
    extra_attrs: dict[str, Any]
    raw_payload: dict[str, Any]


class BrandsMapping(TypedDict):
    """Parsed brands.toml configuration payload."""

    brands: NotRequired[dict[str, Any]]
