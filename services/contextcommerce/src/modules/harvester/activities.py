"""
Harvest Activities - Individual units of work.

Uses Django ORM for database access (when running in Commerce context).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List

from temporalio import activity

logger = logging.getLogger(__name__)


@activity.defn
async def fetch_vendor_data(supplier_code: str, tenant_id: str) -> Dict[str, Any]:
    """Fetch raw data from vendor source.

    Uses supplier config to determine URL/file path.
    Supports: HTTP/HTTPS, FTP, local files, email attachments.

    Returns:
        {"raw_items": [...], "count": N} or {"error": "..."}
    """
    # Try to use harvester orchestrator (from Commerce or Worker)
    try:
        from harvester.orchestrator import HarvestOrchestrator
    except ImportError:
        try:
            from contextworker.harvester.orchestrator import HarvestOrchestrator
        except ImportError:
            return {
                "error": "HarvestOrchestrator not available",
                "raw_items": [],
                "count": 0,
            }

    logger.info(f"[Harvest] Fetching {supplier_code} for tenant {tenant_id}")

    orchestrator = HarvestOrchestrator(supplier_code, tenant_id=tenant_id)
    fetcher = orchestrator._get_fetcher()

    if not fetcher:
        return {"error": f"No fetcher for {supplier_code}", "raw_items": [], "count": 0}

    try:
        raw_items = await fetcher.fetch()
        return {"raw_items": raw_items, "count": len(raw_items)}
    except Exception as e:
        logger.exception(f"Fetch failed for {supplier_code}")
        return {"error": str(e), "raw_items": [], "count": 0}


@activity.defn
async def transform_raw_data(
    supplier_code: str,
    raw_items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Transform raw vendor data using supplier-specific transformer.

    Returns:
        {"items": [...], "count": N, "errors": [...]}
    """
    try:
        from harvester.orchestrator import HarvestOrchestrator
    except ImportError:
        try:
            from contextworker.harvester.orchestrator import HarvestOrchestrator
        except ImportError:
            return {
                "items": [],
                "count": 0,
                "errors": ["HarvestOrchestrator not available"],
            }

    logger.info(f"[Harvest] Transforming {len(raw_items)} items for {supplier_code}")

    orchestrator = HarvestOrchestrator(supplier_code)
    transformer = orchestrator._get_transformer()

    if not transformer:
        return {
            "items": [],
            "count": 0,
            "errors": [f"No transformer for {supplier_code}"],
        }

    items = []
    errors = []

    for raw_item in raw_items:
        try:
            data = transformer.transform(raw_item)
            items.append(data)
        except Exception as e:
            errors.append(str(e))

    return {"items": items, "count": len(items), "errors": errors}


@activity.defn
async def save_to_brain(
    items: List[Dict[str, Any]],
    supplier_code: str,
    tenant_id: str,
) -> Dict[str, Any]:
    """Save transformed products to database.

    Uses Django ORM if available, falls back to raw SQL.

    Returns:
        {"count": N, "errors": [...]}
    """
    logger.info(f"[Harvest] Saving {len(items)} items")

    # Try Django ORM first
    try:
        from harvester.models import DealerProduct

        return await _save_via_django(items, supplier_code, tenant_id, DealerProduct)
    except ImportError:
        pass

    # Fallback to raw SQL
    return await _save_via_sql(items, supplier_code, tenant_id)


async def _save_via_django(items, supplier_code, tenant_id, DealerProduct):
    """Save using Django ORM."""
    from asgiref.sync import sync_to_async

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


async def _save_via_sql(items, supplier_code, tenant_id):
    """Save using raw SQL (fallback)."""
    import psycopg

    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return {"count": 0, "errors": ["DATABASE_URL not configured"]}

    saved = 0
    errors = []

    async with await psycopg.AsyncConnection.connect(database_url) as conn:
        async with conn.cursor() as cur:
            for item in items:
                sku = item.pop("sku", None)
                if not sku:
                    errors.append("Missing SKU")
                    continue

                try:
                    await cur.execute(
                        """
                        INSERT INTO harvester_dealer_product (dealer_code, sku, name, status, created_at, updated_at)
                        VALUES (%s, %s, %s, 'raw', NOW(), NOW())
                        ON CONFLICT (dealer_code, sku) DO UPDATE SET
                            name = EXCLUDED.name,
                            updated_at = NOW()
                        """,
                        (supplier_code, sku, item.get("name", "")),
                    )
                    saved += 1
                except Exception as e:
                    errors.append(str(e))

        await conn.commit()

    return {"count": saved, "errors": errors}
