"""
Horoshop Adapter - Sync products to Horoshop.

Horoshop is a Ukrainian e-commerce platform.
This adapter handles product synchronization via their API.
"""

from __future__ import annotations

from typing import Any, Dict

import httpx
from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)


class HoroshopAdapter:
    """Adapter for Horoshop e-commerce platform."""

    def __init__(self, tenant_id: str):
        self.tenant_id = tenant_id
        from django.conf import settings

        self.api_url = getattr(settings, "HOROSHOP_API_URL", "https://api.horoshop.ua")
        self.api_key = getattr(settings, "HOROSHOP_API_KEY", "")

    async def sync(self, sync_type: str = "full") -> Dict[str, Any]:
        """Sync products to Horoshop.

        Args:
            sync_type: "full" or "incremental"

        Returns:
            {"synced": N, "errors": [...], "channel": "horoshop"}
        """
        if not self.api_key:
            return {
                "synced": 0,
                "errors": ["HOROSHOP_API_KEY not configured"],
                "channel": "horoshop",
            }

        logger.info(f"[Horoshop] Starting {sync_type} sync")

        try:
            # Get products to sync
            products = await self._get_products_to_sync(sync_type)

            if not products:
                return {"synced": 0, "errors": [], "channel": "horoshop"}

            # Sync to Horoshop
            synced = 0
            errors = []

            async with httpx.AsyncClient(timeout=30) as client:
                for product in products:
                    try:
                        await self._sync_product(client, product)
                        synced += 1
                    except Exception as e:
                        errors.append(f"Product {product.get('sku')}: {e}")

            return {"synced": synced, "errors": errors, "channel": "horoshop"}

        except Exception as e:
            logger.exception("Horoshop sync failed")
            return {"synced": 0, "errors": [str(e)], "channel": "horoshop"}

    async def _get_products_to_sync(self, sync_type: str) -> list:
        """Get products ready for sync from DB."""
        import psycopg
        from django.conf import settings

        database_url = getattr(settings, "DATABASE_URL", "")
        if not database_url:
            return []

        # Query products with status = 'enriched' and sync_status != 'synced'
        query = """
            SELECT id, sku, name, description, price_retail, category, brand_name, enrichment
            FROM harvester_dealer_product
            WHERE status = 'enriched'
        """

        if sync_type == "incremental":
            query += " AND sync_status != 'synced'"

        query += " LIMIT 100"

        async with await psycopg.AsyncConnection.connect(database_url) as conn:
            async with conn.cursor() as cur:
                await cur.execute(query)
                rows = await cur.fetchall()
                columns = [desc[0] for desc in cur.description]
                return [dict(zip(columns, row)) for row in rows]

    async def _sync_product(self, client: httpx.AsyncClient, product: dict) -> None:
        """Sync a single product to Horoshop."""
        # Transform to Horoshop format
        horoshop_product = {
            "external_id": product.get("sku"),
            "title": product.get("name"),
            "description": product.get("description", ""),
            "price": float(product.get("price_retail", 0)),
            "category": product.get("category", ""),
            "brand": product.get("brand_name", ""),
        }

        # Add enrichment data
        enrichment = product.get("enrichment", {})
        if enrichment:
            if taxonomy := enrichment.get("taxonomy"):
                horoshop_product["tags"] = taxonomy.get("categories", [])

        # Push to Horoshop API
        response = await client.post(
            f"{self.api_url}/products",
            json=horoshop_product,
            headers={"Authorization": f"Bearer {self.api_key}"},
        )
        response.raise_for_status()

        # Update sync status in DB
        await self._update_sync_status(product["id"], "synced")

    async def _update_sync_status(self, product_id: int, status: str) -> None:
        """Update product sync status in DB."""
        import psycopg
        from django.conf import settings

        database_url = getattr(settings, "DATABASE_URL", "")
        if not database_url:
            return

        async with await psycopg.AsyncConnection.connect(database_url) as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    UPDATE harvester_dealer_product
                    SET sync_status = %s, updated_at = NOW()
                    WHERE id = %s
                """,
                    (status, product_id),
                )
            await conn.commit()
