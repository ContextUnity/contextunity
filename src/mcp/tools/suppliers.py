"""
MCP Tools — Supplier / Dealer Products (harvester).

Search, inspect, and manage DealerProducts (supplier inventory).

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info


def register(mcp):
    """Register all supplier tools on the given FastMCP server."""

    @mcp.tool(tags={"suppliers", "query"})
    async def search_dealer_products(
        query: str = "",
        dealer: str = "",
        sku: str = "",
        ean: str = "",
        status: str = "",
        matching_status: str = "",
        linked: bool | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict:
        """Search supplier (dealer) products with filters.

        Args:
            query: Free-text search in product name (case-insensitive).
            dealer: Filter by dealer code (e.g. 'vysota', 'abris').
            sku: Filter by SKU (exact or contains).
            ean: Filter by EAN barcode (exact).
            status: Filter by product status: raw, enriching, enriched, matched, etc.
            matching_status: Filter by matching status: pending, matched, manual, new_product, conflict, skipped.
            linked: If True, only linked to Oscar; if False, only unlinked.
            limit: Max results (default 25, max 100).
            offset: Pagination offset.

        Returns:
            dict with 'total', 'products' list, 'limit', 'offset'.
        """

        def _search():
            from src.harvester.models import DealerProduct

            qs = DealerProduct.objects.select_related("dealer", "brand")

            if query:
                qs = qs.filter(name__icontains=query)
            if dealer:
                qs = qs.filter(dealer__code=dealer)
            if sku:
                qs = qs.filter(sku__icontains=sku)
            if ean:
                qs = qs.filter(ean=ean)
            if status:
                qs = qs.filter(status=status)
            if matching_status:
                qs = qs.filter(matching_status=matching_status)

            if linked is True:
                qs = qs.filter(canonical_product__isnull=False)
            elif linked is False:
                qs = qs.filter(canonical_product__isnull=True)

            total = qs.count()
            _limit = min(limit, 100)
            products = list(qs.order_by("-updated_at")[offset : offset + _limit])

            results = []
            for dp in products:
                results.append(
                    {
                        "id": dp.id,
                        "dealer": dp.dealer.name,
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "ean": dp.ean or "",
                        "name": dp.name,
                        "category": dp.category,
                        "brand": dp.brand.name if dp.brand else "",
                        "price_retail": (
                            float(dp.price_retail_uah) if dp.price_retail_uah else None
                        ),
                        "price_sale": (
                            float(dp.price_sale_uah) if dp.price_sale_uah else None
                        ),
                        "quantity": dp.quantity,
                        "status": dp.status,
                        "matching_status": dp.matching_status,
                        "canonical_product_id": dp.canonical_product_id,
                        "url": dp.url or "",
                    }
                )

            return {
                "total": total,
                "limit": _limit,
                "offset": offset,
                "products": results,
            }

        result = await sync_to_async(_search)()
        await log_info(
            f"Found {result['total']} dealer products "
            f"(returning {len(result['products'])})"
        )
        return result

    @mcp.tool(tags={"suppliers", "query"})
    async def get_dealer_product(dealer_product_id: int) -> dict:
        """Get full details of a supplier (dealer) product.

        Args:
            dealer_product_id: DealerProduct ID.

        Returns:
            Full dealer product detail including enrichment status, params, images,
            and linked Oscar product info.
        """

        def _get():
            from django.apps import apps

            from src.harvester.models import DealerProduct

            Product = apps.get_model("catalogue", "Product")

            try:
                dp = DealerProduct.objects.select_related(
                    "dealer", "brand", "wiki_brand"
                ).get(pk=dealer_product_id)
            except DealerProduct.DoesNotExist:
                raise ToolError(f"DealerProduct {dealer_product_id} not found")

            linked_product = None
            if dp.canonical_product_id:
                try:
                    cp = Product.objects.only("id", "title", "upc", "structure").get(
                        pk=dp.canonical_product_id
                    )
                    linked_product = {
                        "id": cp.id,
                        "title": cp.title,
                        "upc": cp.upc or "",
                        "structure": cp.structure,
                    }
                except Product.DoesNotExist:
                    pass

            return {
                "id": dp.id,
                "dealer": dp.dealer.name,
                "dealer_code": dp.dealer.code,
                "sku": dp.sku or "",
                "ean": dp.ean or "",
                "name": dp.name,
                "category": dp.category,
                "normalized_category": dp.normalized_category,
                "brand": dp.brand.name if dp.brand else "",
                "wiki_brand": dp.wiki_brand.name if dp.wiki_brand else "",
                "product_type": dp.product_type,
                "model_name": dp.model_name,
                "variant": dp.variant,
                "description": dp.description[:500] if dp.description else "",
                "url": dp.url or "",
                "price_retail": (
                    float(dp.price_retail_uah) if dp.price_retail_uah else None
                ),
                "price_sale": (float(dp.price_sale_uah) if dp.price_sale_uah else None),
                "quantity": dp.quantity,
                "normalized_size": dp.normalized_size,
                "normalized_color": dp.normalized_color,
                "status": dp.status,
                "matching_status": dp.matching_status,
                "matching_confidence": dp.matching_confidence,
                "matching_notes": dp.matching_notes,
                "canonical_product": linked_product,
                "images": dp.images[:10] if dp.images else [],
                "params": dp.params if dp.params else {},
                "enrichment": dp.enrichment if dp.enrichment else {},
                "updated_at": (dp.updated_at.isoformat() if dp.updated_at else None),
            }

        return await sync_to_async(_get)()

    @mcp.tool(tags={"suppliers", "query"})
    async def list_dealers() -> list[dict]:
        """List all configured suppliers/dealers.

        Returns:
            List of dealers with product counts and matching stats.
        """

        def _list():
            from django.db.models import Count, Q

            from src.harvester.models import Dealer

            dealers = Dealer.objects.annotate(
                total_products=Count("products"),
                linked_products=Count(
                    "products",
                    filter=Q(products__canonical_product__isnull=False),
                ),
            ).order_by("name")

            return [
                {
                    "id": d.id,
                    "code": d.code,
                    "name": d.name,
                    "total_products": d.total_products,
                    "linked_products": d.linked_products,
                    "unlinked_products": d.total_products - d.linked_products,
                    "link_rate": (
                        round(d.linked_products / d.total_products * 100, 1)
                        if d.total_products > 0
                        else 0
                    ),
                }
                for d in dealers
            ]

        return await sync_to_async(_list)()

    @mcp.tool(tags={"suppliers", "query"})
    async def list_unmatched_products(
        dealer: str = "",
        limit: int = 25,
        offset: int = 0,
    ) -> dict:
        """List supplier products that are NOT linked to any Oscar product.

        Useful for finding products to match or create new Oscar products for.

        Args:
            dealer: Filter by dealer code (e.g. 'vysota').
            limit: Max results (default 25, max 100).
            offset: Pagination offset.

        Returns:
            dict with 'total' and 'products' list.
        """

        def _list():
            from src.harvester.models import DealerProduct

            qs = DealerProduct.objects.filter(
                canonical_product__isnull=True
            ).select_related("dealer", "brand")

            if dealer:
                qs = qs.filter(dealer__code=dealer)

            qs = qs.order_by("-quantity", "-updated_at")
            total = qs.count()
            _limit = min(limit, 100)

            results = []
            for dp in qs[offset : offset + _limit]:
                results.append(
                    {
                        "id": dp.id,
                        "dealer": dp.dealer.name,
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "name": dp.name,
                        "brand": dp.brand.name if dp.brand else "",
                        "category": dp.category,
                        "price_retail": (
                            float(dp.price_retail_uah) if dp.price_retail_uah else None
                        ),
                        "quantity": dp.quantity,
                        "matching_status": dp.matching_status,
                    }
                )

            return {
                "total": total,
                "limit": _limit,
                "offset": offset,
                "products": results,
            }

        return await sync_to_async(_list)()
