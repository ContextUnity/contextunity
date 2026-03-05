"""
Enricher BiDi tools client.

Provides type-safe tools for contextcommerce manipulation during enrichment.
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from contextrouter.cortex.bidi import BiDiToolClient

logger = logging.getLogger(__name__)


class EnricherBiDi(BiDiToolClient):
    """Commerce BiDi client for product enrichment."""

    def __init__(self, trace_id: str, tenant_id: str = "traverse") -> None:
        super().__init__(trace_id=trace_id, server_name="contextcommerce", tenant_id=tenant_id)

    async def verify_technologies(self, names: list[str]) -> list[str]:
        """Verify which technologies exist. Returns list of MISSING ones."""
        # BiDi tool call pattern
        result = await self.call_tool("verify_technologies", {"names": names})
        return result.get("missing", [])

    async def create_wagtail_technology(self, payload: Dict[str, Any]) -> int:
        """Create a new technology snippet/page in Wagtail."""
        result = await self.call_tool("create_wagtail_technology", payload)
        return result.get("id", 0)

    async def save_enriched_product(self, product_id: int, enrichment: Dict[str, Any]) -> bool:
        """Update a product with full enrichment data."""
        result = await self.call_tool(
            "save_enriched_product", {"product_id": product_id, "enrichment": enrichment}
        )
        return result.get("success", False)
