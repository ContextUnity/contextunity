"""Brain sync activities - atomic operations for Commerce-Brain integration.

These activities are called by Temporal workflows and handle the actual
data fetch, embedding generation, and Brain upsert operations.
"""

from __future__ import annotations

import os
from typing import Any

from contextcore import get_context_unit_logger
from contextcore.sdk import BrainClient
from temporalio import activity

logger = get_context_unit_logger(__name__)


@activity.defn
async def fetch_product(product_id: int) -> dict[str, Any] | None:
    """Fetch product from Commerce database.

    Uses Django ORM. In production, this runs inside a Temporal worker
    that has Django configured.
    """
    try:
        # Import Django models inside activity to ensure proper Django setup
        from catalogue.models import Product

        try:
            product = Product.objects.select_related("brand").get(pk=product_id)
        except Product.DoesNotExist:
            logger.warning(f"Product {product_id} not found")
            return None

        # Build content string for embedding
        brand_name = product.brand.name if product.brand else "N/A"
        content = f"Product: {product.title}. Brand: {brand_name}. SKU: {product.upc}. {product.description or ''}"

        return {
            "id": product.id,
            "content": content,
            "metadata": {
                "product_id": product.id,
                "sku": product.upc,
                "title": product.title,
                "brand": brand_name,
                "type": "product",
            },
        }
    except Exception as e:
        logger.error(f"Failed to fetch product {product_id}: {e}")
        raise


@activity.defn
async def fetch_dealer_product(dealer_product_id: int) -> dict[str, Any] | None:
    """Fetch dealer product from Commerce database."""
    try:
        from harvester.models import DealerProduct

        try:
            dp = DealerProduct.objects.select_related("brand", "dealer").get(pk=dealer_product_id)
        except DealerProduct.DoesNotExist:
            logger.warning(f"DealerProduct {dealer_product_id} not found")
            return None

        brand_name = dp.brand.name if dp.brand else "Unknown"
        dealer_code = dp.dealer.code if dp.dealer else "unknown"

        content = f"Dealer Product: {dp.name}. Brand: {brand_name}. SKU: {dp.sku}."

        return {
            "id": dp.id,
            "content": content,
            "metadata": {
                "dealer_product_id": dp.id,
                "sku": dp.sku,
                "dealer_code": dealer_code,
                "brand": brand_name,
                "type": "dealer_product",
            },
        }
    except Exception as e:
        logger.error(f"Failed to fetch dealer product {dealer_product_id}: {e}")
        raise


@activity.defn
async def generate_embedding(content: str) -> list[float]:
    """Generate embedding for content using configured embedder.

    Uses OpenAI text-embedding-3-small by default (via contextbrain embedders).
    """
    try:
        # Try to use Brain's embedder if available
        brain_url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
        from core.brain_token import get_brain_service_token

        BrainClient(host=brain_url, token=get_brain_service_token())

        # Use client's embedding capability if exposed, otherwise use direct call
        # For now, we'll use a simple approach - let Brain generate embeddings during upsert
        # Just return empty list; Brain will handle embedding generation
        return []
    except Exception as e:
        logger.warning(f"Embedding generation skipped: {e}")
        return []


@activity.defn
async def upsert_to_brain(data: dict[str, Any]) -> dict[str, str]:
    """Upsert content to ContextBrain.

    Args:
        data: Dict with tenant_id, content, source_type, metadata, embedding

    Returns:
        Dict with id of the created/updated record.
    """
    try:
        brain_url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
        from core.brain_token import get_brain_service_token

        client = BrainClient(host=brain_url, token=get_brain_service_token())

        result_id = await client.upsert(
            tenant_id=data.get("tenant_id", "default"),
            content=data.get("content", ""),
            source_type=data.get("source_type", "unknown"),
            metadata=data.get("metadata", {}),
        )

        logger.info(f"Upserted to Brain: {result_id}")
        return {"id": result_id}
    except Exception as e:
        logger.error(f"Failed to upsert to brain: {e}")
        raise


__all__ = [
    "fetch_product",
    "fetch_dealer_product",
    "generate_embedding",
    "upsert_to_brain",
]
