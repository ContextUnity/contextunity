"""
Gardener Activities - Product enrichment orchestration.

ALL communication via gRPC only:
- Commerce tools: RouterClient.execute_tool() → Router → BiDi → Commerce
- Router graphs: RouterClient.execute_agent() → Router LangGraph

ZERO imports from contextcommerce or contextrouter.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from contextcore.sdk import RouterClient
from contextcore.tokens import get_brain_service_token
from temporalio import activity

logger = logging.getLogger(__name__)


def _get_router_client() -> RouterClient:
    """Create a RouterClient with a service token."""
    token = get_brain_service_token()
    return RouterClient(token=token)


@activity.defn
async def poll_pending_products(
    tenant_id: str,
    batch_size: int = 50,
) -> Dict[str, Any]:
    """Poll Commerce for products needing enrichment via BiDi tool.

    Returns:
        {"product_ids": [...], "count": N}
    """
    logger.info("[Gardener] poll_pending_products | tenant=%s batch=%d", tenant_id, batch_size)

    async with _get_router_client() as client:
        result = await client.execute_tool(
            "poll_pending_products",
            {"batch_size": batch_size},
            target_project="traverse",
        )

    return result


@activity.defn
async def call_gardener_graph(
    product_ids: List[int],
    tenant_id: str,
) -> Dict[str, Any]:
    """Execute Gardener enrichment graph via Router gRPC.

    Router runs the commerce graph with intent="enrich" internally.

    Returns:
        {"results": {product_id: {...}}, "errors": {product_id: "..."}}
    """
    logger.info("[Gardener] call_gardener_graph | %d products", len(product_ids))

    try:
        async with _get_router_client() as client:
            result = await client.execute_agent(
                "commerce",
                {
                    "intent": "enrich",
                    "tenant_id": tenant_id,
                    "product_ids": product_ids,
                },
                tenant_id=tenant_id,
            )

        return {
            "results": result.get("enrichment_results", {}),
            "errors": result.get("errors", {}),
        }
    except Exception as e:
        logger.exception("Gardener graph failed")
        return {
            "results": {},
            "errors": {str(pid): str(e) for pid in product_ids},
        }


@activity.defn
async def update_product_enrichment(
    product_id: int,
    tenant_id: str,
    enrichment: Dict[str, Any],
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Update product enrichment results via Commerce BiDi tool.

    Returns:
        {"success": True/False}
    """
    logger.info("[Gardener] update_product_enrichment | product=%d", product_id)

    status = "enriched" if enrichment and not error else "error"

    async with _get_router_client() as client:
        result = await client.execute_tool(
            "update_product_enrichment",
            {
                "product_id": product_id,
                "enrichment": enrichment,
                "status": status,
            },
            target_project="traverse",
        )

    return result
