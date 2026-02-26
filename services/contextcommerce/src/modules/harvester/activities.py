"""
Harvest Activities - Vendor data import orchestration.

ALL communication via gRPC only:
- Commerce tools: RouterClient.execute_tool() → Router → BiDi → Commerce

Commerce exposes harvester tools (fetch_vendor_data, transform_raw_data,
save_to_catalog) via BiDi stream. Worker calls them through Router.

ZERO imports from contextcommerce or contextrouter.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List

from contextcore.sdk import RouterClient
from contextcore.tokens import get_brain_service_token
from temporalio import activity

logger = logging.getLogger(__name__)


def _get_router_client() -> RouterClient:
    """Create a RouterClient with a service token."""
    token = get_brain_service_token()
    return RouterClient(token=token)


@activity.defn
async def fetch_vendor_data(supplier_code: str, tenant_id: str) -> Dict[str, Any]:
    """Fetch raw data from vendor source via Commerce BiDi tool.

    Returns:
        {"raw_items": [...], "count": N} or {"error": "..."}
    """
    logger.info("[Harvest] fetch_vendor_data | supplier=%s tenant=%s", supplier_code, tenant_id)

    async with _get_router_client() as client:
        result = await client.execute_tool(
            "fetch_vendor_data",
            {"supplier_code": supplier_code, "tenant_id": tenant_id},
            target_project="traverse",
        )

    return result


@activity.defn
async def transform_raw_data(
    supplier_code: str,
    raw_items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Transform raw vendor data via Commerce BiDi tool.

    Returns:
        {"items": [...], "count": N, "errors": [...]}
    """
    logger.info("[Harvest] transform_raw_data | supplier=%s count=%d", supplier_code, len(raw_items))

    async with _get_router_client() as client:
        result = await client.execute_tool(
            "transform_raw_data",
            {"supplier_code": supplier_code, "raw_items": raw_items},
            target_project="traverse",
        )

    return result


@activity.defn
async def save_to_catalog(
    items: List[Dict[str, Any]],
    supplier_code: str,
    tenant_id: str,
) -> Dict[str, Any]:
    """Save transformed products to Commerce catalog via BiDi tool.

    Returns:
        {"count": N, "errors": [...]}
    """
    logger.info("[Harvest] save_to_catalog | count=%d supplier=%s", len(items), supplier_code)

    async with _get_router_client() as client:
        result = await client.execute_tool(
            "save_to_catalog",
            {"items": items, "supplier_code": supplier_code, "tenant_id": tenant_id},
            target_project="traverse",
        )

    return result
