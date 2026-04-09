"""
MCP Tools — Harvester Operations.

Tools used by Worker's activities via BiDi stream.
These provide the Django ORM bridge that Worker cannot access directly.
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)


def register(mcp):
    """Register harvester tools on the given FastMCP server."""

    @mcp.tool(tags={"harvester", "ingest"})
    async def fetch_vendor_data(
        supplier_code: str,
        tenant_id: str = "default",
    ) -> dict:
        """Fetch raw data from vendor source using supplier-specific fetcher.

        Uses HarvestOrchestrator to determine URL/file path and fetch data.

        Returns:
            {"raw_items": [...], "count": N} or {"error": "..."}
        """
        logger.info("fetch_vendor_data | supplier=%s tenant=%s", supplier_code, tenant_id)

        try:
            from src.harvester.orchestrator import HarvestOrchestrator

            orchestrator = HarvestOrchestrator(supplier_code, tenant_id=tenant_id)
            fetcher = orchestrator._get_fetcher()

            if not fetcher:
                return {"error": f"No fetcher for {supplier_code}", "raw_items": [], "count": 0}

            raw_items = await fetcher.fetch()
            return {"raw_items": raw_items, "count": len(raw_items)}
        except Exception as e:
            logger.exception("fetch_vendor_data failed for %s", supplier_code)
            return {"error": str(e), "raw_items": [], "count": 0}

    @mcp.tool(tags={"harvester", "transform"})
    async def transform_raw_data(
        supplier_code: str,
        raw_items: list,
    ) -> dict:
        """Transform raw vendor data using supplier-specific transformer.

        Returns:
            {"items": [...], "count": N, "errors": [...]}
        """
        logger.info("transform_raw_data | supplier=%s count=%d", supplier_code, len(raw_items))

        try:
            from src.harvester.orchestrator import HarvestOrchestrator

            orchestrator = HarvestOrchestrator(supplier_code)
            transformer = orchestrator._get_transformer()

            if not transformer:
                return {"items": [], "count": 0, "errors": [f"No transformer for {supplier_code}"]}

            items = []
            errors = []
            for raw_item in raw_items:
                try:
                    data = transformer.transform(raw_item)
                    items.append(data)
                except Exception as e:
                    errors.append(str(e))

            return {"items": items, "count": len(items), "errors": errors}
        except Exception as e:
            logger.exception("transform_raw_data failed for %s", supplier_code)
            return {"items": [], "count": 0, "errors": [str(e)]}

    @mcp.tool(tags={"harvester", "persist"})
    async def save_to_catalog(
        items: list,
        supplier_code: str,
        tenant_id: str = "default",
    ) -> dict:
        """Save transformed products to Commerce catalog (DealerProduct).

        Uses Django ORM update_or_create for upsert semantics.

        Returns:
            {"count": N, "errors": [...]}
        """
        logger.info("save_to_catalog | count=%d supplier=%s", len(items), supplier_code)

        from src.harvester.models import DealerProduct

        saved = 0
        errors = []

        @sync_to_async
        def save_product(item):
            sku = item.pop("sku", None)
            if not sku:
                return None, "Missing SKU"
            obj, created = DealerProduct.objects.update_or_create(
                dealer_code=supplier_code,
                sku=sku,
                defaults=item,
            )
            return obj.id, None

        for item in items:
            try:
                obj_id, error = await save_product(item.copy())
                if error:
                    errors.append(error)
                else:
                    saved += 1
            except Exception as e:
                errors.append(str(e))

        return {"count": saved, "errors": errors}
