"""
MCP Tools — Gardener Operations.

Tools used by Worker's Temporal activities via BiDi stream.
These provide the Django ORM bridge that Worker cannot access directly.
"""

from __future__ import annotations

import logging

from asgiref.sync import sync_to_async

logger = logging.getLogger(__name__)


def register(mcp):
    """Register gardener tools on the given FastMCP server."""

    @mcp.tool(tags={"gardener", "query"})
    async def poll_pending_products(
        batch_size: int = 50,
    ) -> dict:
        """Poll for products needing enrichment.

        Finds DealerProducts with status 'raw' or 'enriching' that have
        incomplete taxonomy or NER enrichment.

        Returns:
            {"product_ids": [...], "count": N}
        """
        logger.info("poll_pending_products | batch_size=%d", batch_size)

        from django.db.models import Q

        from src.harvester.models import DealerProduct

        @sync_to_async
        def get_pending():
            qs = (
                DealerProduct.objects.filter(
                    Q(status__in=["raw", "enriching"])
                    & (
                        Q(enrichment__taxonomy__isnull=True)
                        | Q(enrichment__taxonomy__status__in=["pending", "error"])
                        | Q(enrichment__ner__isnull=True)
                        | Q(enrichment__ner__status__in=["pending", "error"])
                    )
                )
                .order_by("created_at")
                .values_list("id", flat=True)[:batch_size]
            )
            return list(qs)

        product_ids = await get_pending()
        return {"product_ids": product_ids, "count": len(product_ids)}

    @mcp.tool(tags={"gardener", "persist"})
    async def update_product_enrichment(
        product_id: int,
        enrichment: dict,
        status: str = "enriched",
    ) -> dict:
        """Update product with enrichment results.

        Sets enrichment JSON and status on the DealerProduct.

        Returns:
            {"success": True/False}
        """
        logger.info("update_product_enrichment | product=%d status=%s", product_id, status)

        from src.harvester.models import DealerProduct

        @sync_to_async
        def update():
            try:
                product = DealerProduct.objects.get(id=product_id)
                product.enrichment = enrichment or {}
                product.status = status
                product.save(update_fields=["enrichment", "status", "updated_at"])
                return True
            except DealerProduct.DoesNotExist:
                return False

        success = await update()
        return {"success": success}
