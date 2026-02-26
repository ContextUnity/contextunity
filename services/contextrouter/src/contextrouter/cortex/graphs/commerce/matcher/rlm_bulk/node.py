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
    dealer_code = state.get("dealer_code", "")
    target_brand = state.get("target_brand", "")

    if not supplier_products or not site_products:
        logger.info("Product arrays not in state (bypassing Temporal limit). Fetching via BiDi...")
        from contextrouter.service.stream_executors import get_stream_executor_manager
        manager = get_stream_executor_manager()

        try:
            if not supplier_products:
                logger.info("Executing export_unmatched_products via BiDi")
                res = await manager.execute(
                    "traverse",
                    "export_unmatched_products",
                    {"dealer": dealer_code, "brand": target_brand, "limit": 50000},
                    timeout=120
                )
                supplier_products = res.get("products", [])

            if not site_products:
                logger.info("Executing export_site_products via BiDi")
                res = await manager.execute(
                    "traverse",
                    "export_site_products",
                    {"limit": 50000},
                    timeout=120
                )
                site_products = res.get("products", [])

            logger.info("Executing export_taxonomies via BiDi")
            tax_res = await manager.execute(
                "traverse", "export_taxonomies", {}, timeout=30
            )
            taxonomies = tax_res if isinstance(tax_res, dict) else {}

            logger.info("Executing export_manual_matches via BiDi")
            man_res = await manager.execute(
                "traverse", "export_manual_matches", {"limit": 1000}, timeout=30
            )
            manual_matches = man_res.get("pairs", [])

        except Exception as e:
            logger.error("BiDi fetch failed: %s", e)
            return {
                "matches": [],
                "match_stats": {"error": f"bidi_fetch_failed: {str(e)}"},
                "unmatched": [],
            }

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

    matcher = RLMBulkMatcher(environment="local", verbose=True)
    result = await matcher.match_all(
        supplier_products,
        site_products,
        confidence_threshold=confidence_threshold,
        taxonomies=state.get("taxonomies", locals().get("taxonomies", {})),
        manual_matches=state.get("manual_matches", locals().get("manual_matches", [])),
    )

    logger.info("Uploading %s AI match candidates to Commerce via BiDi...", len(result.matches))
    try:
        matches_payload = [
            {
                "dealer_product_id": int(float(m.supplier_id)) if m.supplier_id else None,
                "oscar_product_id": int(float(m.site_id)) if m.site_id else None,
                "confidence": m.confidence,
                "notes": f"RLM {m.match_type}: {m.notes}" if hasattr(m, "notes") else f"RLM {m.match_type}",
            }
            for m in result.matches
        ]

        save_stats = {}
        if matches_payload:
            from contextrouter.service.stream_executors import get_stream_executor_manager
            manager = get_stream_executor_manager()

            save_response = await manager.execute(
                "traverse",
                "bulk_link_products",
                {"matches": matches_payload, "mode": "candidate"},
                timeout=120
            )
            save_stats = {
                "linked": save_response.get("linked", 0),
                "errors": save_response.get("errors", 0),
                "status_set": save_response.get("status_set", "pending_review"),
            }
        else:
            save_stats = {"linked": 0, "errors": 0}

        return {
            "matches": [],
            "match_stats": {
                **result.stats,
                "saved_via_bidi": save_stats,
            },
            "unmatched": [],
        }
    except Exception as e:
        logger.error("Failed to upload matches via BiDi: %s", e)
        return {
            "matches": [],
            "match_stats": {**result.stats, "saved_via_bidi_error": str(e)},
            "unmatched": [],
        }
