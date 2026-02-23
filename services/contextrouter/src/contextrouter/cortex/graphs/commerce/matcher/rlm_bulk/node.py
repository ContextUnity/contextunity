"""LangGraph node for RLM Bulk Matcher."""

import logging
from typing import Any

from .matcher import RLMBulkMatcher

logger = logging.getLogger(__name__)


# ============================================================================
# LangGraph Node Integration
# ============================================================================


async def rlm_bulk_match_node(state: dict[str, Any]) -> dict[str, Any]:
    """
    LangGraph node for RLM bulk matching.

    Expects state to contain:
        - supplier_products: List[dict]
        - site_products: List[dict]
        - Optional: confidence_threshold (float, default 0.7)
        - Optional: rlm_environment (str, default "docker")

    Returns updated state with:
        - matches: List[ProductMatch] (as dicts)
        - match_stats: dict with statistics
        - unmatched: List[dict] of unmatched supplier products
    """
    supplier_products = state.get("supplier_products", [])
    site_products = state.get("site_products", [])
    confidence_threshold = state.get("confidence_threshold", 0.7)
    environment = state.get("rlm_environment", "docker")

    if not supplier_products:
        logger.warning("No supplier products to match")
        return {
            "matches": [],
            "match_stats": {"error": "no_supplier_products"},
            "unmatched": [],
        }

    if not site_products:
        logger.warning("No site products to match against")
        return {
            "matches": [],
            "match_stats": {"error": "no_site_products"},
            "unmatched": supplier_products,
        }

    matcher = RLMBulkMatcher(environment=environment)
    result = await matcher.match_all(
        supplier_products,
        site_products,
        confidence_threshold=confidence_threshold,
    )

    # Convert matches to dicts for state serialization
    matches_as_dicts = [
        {
            "supplier_id": m.supplier_id,
            "supplier_name": m.supplier_name,
            "site_id": m.site_id,
            "site_name": m.site_name,
            "confidence": m.confidence,
            "match_type": m.match_type,
            "factors_matched": m.factors_matched,
            "factors_mismatched": m.factors_mismatched,
            "notes": m.notes,
        }
        for m in result.matches
    ]

    return {
        "matches": matches_as_dicts,
        "match_stats": result.stats,
        "unmatched": result.unmatched,
    }
