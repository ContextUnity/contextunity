"""Brain sync tasks — sync Commerce data to ContextBrain (knowledge graph + vectors).

Triggered by:
- Django post_save signal on DealerProduct (per-record)
- Management command or admin action (batch)

Brain sync flow:
    1. Fetch product data from Django ORM
    2. Call ContextBrain gRPC API to upsert (Brain handles embedding generation)
"""

from contextcore import get_context_unit_logger
from huey.contrib.djhuey import db_task

logger = get_context_unit_logger(__name__)


@db_task()
def sync_product_to_brain(product_id: int, tenant_id: str = "default"):
    """Sync a single Oscar Product to ContextBrain."""
    from src.catalogue.models import Product

    try:
        product = Product.objects.select_related("brand").get(pk=product_id)
    except Product.DoesNotExist:
        logger.warning("Product %d not found, skipping brain sync", product_id)
        return

    brand_name = product.brand.name if product.brand else ""
    content = f"Product: {product.title}. Brand: {brand_name}. SKU: {product.upc}. {product.description or ''}"

    _upsert_to_brain(
        tenant_id=tenant_id,
        content=content,
        source_type="product",
        metadata={
            "product_id": product.id,
            "sku": product.upc,
            "title": product.title,
            "brand": brand_name,
        },
    )


@db_task()
def sync_dealer_product_task(dealer_product_id: int, tenant_id: str = "default"):
    """Sync a single DealerProduct to ContextBrain."""
    from src.harvester.models import DealerProduct

    try:
        dp = DealerProduct.objects.select_related("brand", "dealer").get(pk=dealer_product_id)
    except DealerProduct.DoesNotExist:
        logger.warning("DealerProduct %d not found, skipping brain sync", dealer_product_id)
        return

    brand_name = dp.brand.name if dp.brand else ""
    dealer_code = dp.dealer.code if dp.dealer else "unknown"
    content = f"Dealer Product: {dp.name}. Brand: {brand_name}. SKU: {dp.sku}."

    _upsert_to_brain(
        tenant_id=tenant_id,
        content=content,
        source_type="dealer_product",
        metadata={
            "dealer_product_id": dp.id,
            "sku": dp.sku,
            "dealer_code": dealer_code,
            "brand": brand_name,
        },
    )


def _upsert_to_brain(tenant_id: str, content: str, source_type: str, metadata: dict):
    """Send data to ContextBrain via gRPC."""
    import asyncio

    try:
        from contextcore.sdk import BrainClient
        from contextcore.tokens import get_brain_service_token

        token = get_brain_service_token("commerce")

        async def _do_upsert():
            async with BrainClient(token=token) as client:
                await client.upsert(
                    tenant_id=tenant_id,
                    content=content,
                    source_type=source_type,
                    metadata=metadata,
                )

        asyncio.run(_do_upsert())
        logger.info("Synced %s to Brain (tenant=%s)", source_type, tenant_id)
    except Exception as e:
        logger.warning("Brain sync failed for %s: %s", source_type, e)
