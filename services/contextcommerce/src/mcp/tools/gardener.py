"""
MCP Tools — Gardener Operations.

Tools used by Router's Gardener graph via BiDi stream.
These provide the Django ORM bridge that Router cannot access directly.

V2 Additions:
  - export_normalized_examples: Few-shot examples (source-isolated)
  - export_products_for_normalization: Products needing normalization
  - update_normalized_products: Write normalization results back
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from contextcore import get_context_unit_logger

from .gardener_helpers import (
    get_dealer_examples,
    get_dealer_products,
    get_oscar_examples,
    get_oscar_products,
    update_dealer_products,
    update_oscar_products,
)

logger = get_context_unit_logger(__name__)


def register(mcp):
    """Register gardener v2 normalization tools on the given FastMCP server."""

    @mcp.tool(tags={"gardener", "query"})
    async def export_normalized_examples(
        brand: str = "",
        source: str = "dealer",
        limit: int = 10,
    ) -> dict:
        """Export already-normalized products as few-shot examples.

        CRITICAL: Returns examples ONLY from the same source.
        Dealer examples for dealer normalization, Oscar for Oscar.
        Never mix sources to prevent LLM hallucination contamination.

        Args:
            brand: Filter by brand name.
            source: "dealer" or "oscar" — MANDATORY.
            limit: Max examples to return.

        Returns:
            {"examples": [...]}
        """
        logger.info(
            "export_normalized_examples | brand=%s source=%s limit=%d",
            brand,
            source,
            limit,
        )

        @sync_to_async
        def get_examples():
            if source == "dealer":
                return get_dealer_examples(brand, limit)
            return get_oscar_examples(brand, limit)

        examples = await get_examples()
        return {"examples": examples}

    @mcp.tool(tags={"gardener", "query"})
    async def export_products_for_normalization(
        brand: str = "",
        source: str = "dealer",
        only_new: bool = True,
        limit: int = 50,
        ids: list[int] | None = None,
    ) -> dict:
        """Export products that need normalization.

        Args:
            brand: Filter by brand name.
            source: "dealer" or "oscar".
            only_new: If True, only unprocessed products.
            limit: Max products to return.

        Returns:
            {"products": [...]}
        """
        logger.info(
            "export_products_for_normalization | brand=%s source=%s only_new=%s limit=%d ids=%s",
            brand,
            source,
            only_new,
            limit,
            len(ids or []),
        )

        @sync_to_async
        def get_products():
            if source == "dealer":
                return get_dealer_products(brand, only_new, limit, ids)
            return get_oscar_products(brand, only_new, limit, ids)

        products = await get_products()
        return {"products": products}

    @mcp.tool(tags={"gardener", "persist"})
    async def update_normalized_products(
        updates: list[dict] | None = None,
        source: str = "dealer",
    ) -> dict:
        """Write normalization results back to products.

        Args:
            updates: List of normalization results, each with:
                - id: product ID
                - product_type, model_name, normalized_category,
                  normalized_color, normalized_size
                - enrichment_gardener: metadata dict
            source: "dealer" or "oscar".

        Returns:
            {"updated": N}
        """
        if not updates:
            return {"updated": 0}

        logger.info(
            "update_normalized_products | source=%s count=%d",
            source,
            len(updates),
        )

        @sync_to_async
        def do_update():
            if source == "dealer":
                return update_dealer_products(updates)
            return update_oscar_products(updates)

        updated = await do_update()
        return {"updated": updated}
