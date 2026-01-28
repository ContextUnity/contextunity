"""
Gardener Activities - Product enrichment via Router graphs.

Uses Django ORM for database access and direct graph imports.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, List, Optional

from temporalio import activity

logger = logging.getLogger(__name__)


@activity.defn
async def poll_pending_products(
    tenant_id: str,
    batch_size: int = 50,
) -> Dict[str, Any]:
    """Poll DB for products needing enrichment.

    Uses Django ORM if available, falls back to raw SQL.

    Returns:
        {"product_ids": [...], "count": N}
    """
    logger.info(f"[Gardener] Polling pending products for {tenant_id}")

    # Try Django ORM first
    try:
        from harvester.models import DealerProduct

        return await _poll_via_django(batch_size, DealerProduct)
    except ImportError:
        pass

    # Fallback to raw SQL
    return await _poll_via_sql(batch_size)


async def _poll_via_django(batch_size, DealerProduct):
    """Poll using Django ORM."""
    from asgiref.sync import sync_to_async
    from django.db.models import Q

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


async def _poll_via_sql(batch_size):
    """Poll using raw SQL (fallback)."""
    import psycopg

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return {"product_ids": [], "count": 0, "error": "DATABASE_URL not configured"}

    try:
        async with await psycopg.AsyncConnection.connect(database_url) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT id
                    FROM harvester_dealer_product
                    WHERE 
                        status IN ('raw', 'enriching')
                        AND (
                            enrichment->>'taxonomy' IS NULL
                            OR enrichment->'taxonomy'->>'status' IN ('pending', 'error')
                            OR enrichment->>'ner' IS NULL
                            OR enrichment->'ner'->>'status' IN ('pending', 'error')
                        )
                    ORDER BY created_at
                    LIMIT %s
                """,
                    (batch_size,),
                )

                rows = await cur.fetchall()
                product_ids = [row[0] for row in rows]

        return {"product_ids": product_ids, "count": len(product_ids)}
    except Exception as e:
        logger.exception("Failed to poll pending products")
        return {"product_ids": [], "count": 0, "error": str(e)}


@activity.defn
async def call_gardener_graph(
    product_ids: List[int],
    tenant_id: str,
) -> Dict[str, Any]:
    """Call Gardener graph for enrichment.

    Tries direct import first, falls back to Router.

    Returns:
        {"results": {product_id: {...}}, "errors": {product_id: "..."}}
    """
    logger.info(f"[Gardener] Processing {len(product_ids)} products")

    # Try direct import (Commerce context)
    try:
        from graphs.commerce import build_commerce_graph

        graph = build_commerce_graph()
    except ImportError:
        # Fallback to Router registry
        try:
            from contextrouter.cortex.graphs import compile_graph

            graph = compile_graph("commerce")
        except (ImportError, KeyError) as e:
            logger.error(f"Commerce graph not available: {e}")
            return {
                "results": {},
                "errors": {
                    str(pid): "Commerce graph not available" for pid in product_ids
                },
            }

    try:
        result = await graph.ainvoke(
            {
                "intent": "enrich",
                "tenant_id": tenant_id,
                "product_ids": product_ids,
            }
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
    """Update product with enrichment results.

    Uses Django ORM if available, falls back to raw SQL.

    Returns:
        {"success": True/False}
    """
    logger.info(f"[Gardener] Updating product {product_id}")

    status = "enriched" if enrichment and not error else "error"

    # Try Django ORM first
    try:
        from harvester.models import DealerProduct

        return await _update_via_django(product_id, enrichment, status, DealerProduct)
    except ImportError:
        pass

    # Fallback to raw SQL
    return await _update_via_sql(product_id, enrichment, status)


async def _update_via_django(product_id, enrichment, status, DealerProduct):
    """Update using Django ORM."""
    from asgiref.sync import sync_to_async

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


async def _update_via_sql(product_id, enrichment, status):
    """Update using raw SQL (fallback)."""
    import psycopg

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return {"success": False, "error": "DATABASE_URL not configured"}

    enrichment_json = json.dumps(enrichment) if enrichment else "{}"

    try:
        async with await psycopg.AsyncConnection.connect(database_url) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    UPDATE harvester_dealer_product
                    SET 
                        enrichment = %s::jsonb,
                        status = %s,
                        updated_at = NOW()
                    WHERE id = %s
                """,
                    (enrichment_json, status, product_id),
                )
            await conn.commit()

        return {"success": True}
    except Exception as e:
        logger.exception(f"Failed to update product {product_id}")
        return {"success": False, "error": str(e)}
