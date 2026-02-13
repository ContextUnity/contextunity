"""
MCP Tools — Product Matching.

Link/unlink supplier products to Oscar products. Find match candidates.

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info, safe_queryset


def register(mcp):
    """Register all matching tools on the given FastMCP server."""

    @mcp.tool(tags={"matching", "query"})
    async def find_match_candidates(
        dealer_product_id: int,
        limit: int = 10,
    ) -> dict:
        """Find Oscar Product candidates that could match a supplier product.

        Uses multi-strategy matching: SKU exact → EAN → name keywords → brand+type.

        Args:
            dealer_product_id: DealerProduct ID to find matches for.
            limit: Max candidates to return.

        Returns:
            dict with 'dealer_product' info and 'candidates' list sorted by confidence.
        """

        def _find():
            from django.apps import apps
            from django.db.models import Q

            from src.harvester.models import DealerProduct

            Product = apps.get_model("catalogue", "Product")
            StockRecord = apps.get_model("partner", "StockRecord")

            try:
                dp = DealerProduct.objects.select_related("dealer", "brand").get(
                    pk=dealer_product_id
                )
            except DealerProduct.DoesNotExist:
                raise ToolError(f"DealerProduct {dealer_product_id} not found")

            candidates = []
            seen_ids = set()

            def _add(product, reason, confidence):
                if product.id in seen_ids:
                    return
                seen_ids.add(product.id)
                sr = StockRecord.objects.filter(product=product).first()
                candidates.append(
                    {
                        "id": product.id,
                        "title": product.title,
                        "upc": product.upc or "",
                        "structure": product.structure,
                        "price": float(sr.price) if sr and sr.price else None,
                        "stock": sr.num_in_stock if sr else 0,
                        "match_reason": reason,
                        "confidence": confidence,
                    }
                )

            # Strategy 1: Exact SKU
            if dp.sku:
                for p in safe_queryset(
                    Product.objects.filter(Q(upc=dp.sku) | Q(upc__iexact=dp.sku))
                )[:limit]:
                    _add(p, "sku_exact", 0.95)

            # Strategy 2: EAN
            if dp.ean and len(candidates) < limit:
                for p in safe_queryset(
                    Product.objects.filter(upc=dp.ean).exclude(id__in=seen_ids)
                )[:limit]:
                    _add(p, "ean_match", 0.90)

            # Strategy 3: Name keywords
            if len(candidates) < limit:
                words = [w for w in dp.name.split() if len(w) > 3]
                if words:
                    name_q = Q()
                    for word in words[:5]:
                        name_q &= Q(title__icontains=word)
                    for p in safe_queryset(
                        Product.objects.filter(name_q)
                        .exclude(id__in=seen_ids)
                        .order_by("-date_updated")
                    )[: limit - len(candidates)]:
                        _add(p, "name_contains", 0.60)

            # Strategy 4: Brand + product type
            if dp.brand and dp.product_type and len(candidates) < limit:
                for p in safe_queryset(
                    Product.objects.filter(
                        Q(title__icontains=dp.brand.name)
                        & Q(title__icontains=dp.product_type)
                    )
                    .exclude(id__in=seen_ids)
                    .order_by("-date_updated")
                )[: limit - len(candidates)]:
                    _add(p, "brand_type", 0.50)

            candidates.sort(key=lambda x: x["confidence"], reverse=True)

            return {
                "dealer_product": {
                    "id": dp.id,
                    "dealer": dp.dealer.name,
                    "sku": dp.sku or "",
                    "ean": dp.ean or "",
                    "name": dp.name,
                    "brand": dp.brand.name if dp.brand else "",
                    "category": dp.category,
                    "price_retail": (
                        float(dp.price_retail_uah) if dp.price_retail_uah else None
                    ),
                },
                "candidates": candidates[:limit],
            }

        result = await sync_to_async(_find)()
        await log_info(
            f"Found {len(result['candidates'])} match candidates "
            f"for: {result['dealer_product']['name']}"
        )
        return result

    @mcp.tool(tags={"matching", "mutate"})
    async def link_products(
        dealer_product_id: int,
        oscar_product_id: int,
        sync_price: bool = True,
    ) -> dict:
        """Link a supplier product to an Oscar product (match them).

        This sets canonical_product on the DealerProduct and optionally syncs
        price and stock from the supplier to Oscar.

        Args:
            dealer_product_id: DealerProduct ID.
            oscar_product_id: Oscar Product ID to link to.
            sync_price: If True, update Oscar product price/stock from supplier data.

        Returns:
            Result with link status and updated product info.
        """

        def _link():
            from django.apps import apps

            from src.harvester.models import DealerProduct

            Product = apps.get_model("catalogue", "Product")
            StockRecord = apps.get_model("partner", "StockRecord")
            Partner = apps.get_model("partner", "Partner")

            try:
                dp = DealerProduct.objects.select_related("dealer").get(
                    pk=dealer_product_id
                )
            except DealerProduct.DoesNotExist:
                raise ToolError(f"DealerProduct {dealer_product_id} not found")

            try:
                product = Product.objects.get(pk=oscar_product_id)
            except Product.DoesNotExist:
                raise ToolError(f"Product {oscar_product_id} not found")

            dp.canonical_product = product
            dp.matching_status = "manual"
            dp.save(update_fields=["canonical_product", "matching_status"])

            if not product.upc and dp.sku:
                product.upc = dp.sku
                product.save(update_fields=["upc"])

            result = {
                "ok": True,
                "dealer_product_id": dp.id,
                "oscar_product_id": product.id,
                "dealer_name": dp.name,
                "product_title": product.title,
                "action": "linked",
            }

            if sync_price:
                sr = StockRecord.objects.filter(product=product).first()
                if sr is None:
                    partner = Partner.objects.first() or Partner.objects.create(
                        name="Default"
                    )
                    sr = StockRecord(
                        product=product,
                        partner=partner,
                        partner_sku=product.upc or f"PIM-{product.id}",
                    )

                total_qty = 0
                best_price = None
                best_sale = None
                for linked_dp in DealerProduct.objects.filter(
                    canonical_product=product
                ):
                    total_qty += linked_dp.quantity or 0
                    if linked_dp.price_retail_uah and best_price is None:
                        best_price = float(linked_dp.price_retail_uah)
                    if linked_dp.price_sale_uah and best_sale is None:
                        best_sale = float(linked_dp.price_sale_uah)

                sr.num_in_stock = total_qty
                if best_price is not None:
                    sr.price = best_price
                sr.save()

                if best_sale is not None:
                    try:
                        product.sale_price = best_sale
                        product.save(update_fields=["sale_price"])
                    except Exception:
                        pass  # sale_price column may not exist yet

                result["synced_price"] = best_price
                result["synced_sale_price"] = best_sale
                result["synced_stock"] = total_qty

            return result

        return await sync_to_async(_link)()

    @mcp.tool(tags={"matching", "mutate"})
    async def unlink_product(dealer_product_id: int) -> dict:
        """Unlink a supplier product from its Oscar product.

        Args:
            dealer_product_id: DealerProduct ID to unlink.

        Returns:
            Result with unlink status.
        """

        def _unlink():
            from src.harvester.models import DealerProduct

            try:
                dp = DealerProduct.objects.get(pk=dealer_product_id)
            except DealerProduct.DoesNotExist:
                raise ToolError(f"DealerProduct {dealer_product_id} not found")

            old_product_id = dp.canonical_product_id
            if old_product_id is None:
                raise ToolError(
                    f"DealerProduct {dealer_product_id} is not linked to any product"
                )

            dp.canonical_product = None
            dp.matching_status = "pending"
            dp.save(update_fields=["canonical_product", "matching_status"])

            return {
                "ok": True,
                "dealer_product_id": dp.id,
                "was_linked_to": old_product_id,
                "action": "unlinked",
            }

        return await sync_to_async(_unlink)()

    @mcp.tool(tags={"matching", "mutate"})
    async def bulk_link_products(matches: list[dict]) -> dict:
        """Link multiple supplier products to Oscar products in bulk.

        Args:
            matches: List of dicts, each with 'dealer_product_id' and 'oscar_product_id'.
                     Example: [{"dealer_product_id": 1, "oscar_product_id": 100}]

        Returns:
            Summary of successful and failed links.
        """
        await log_info(f"Bulk linking {len(matches)} product pairs...")

        def _bulk():
            from django.apps import apps

            from src.harvester.models import DealerProduct

            Product = apps.get_model("catalogue", "Product")

            success = []
            errors = []

            for m in matches:
                dp_id = m.get("dealer_product_id")
                oscar_id = m.get("oscar_product_id")

                if not dp_id or not oscar_id:
                    errors.append(
                        {
                            "input": m,
                            "error": "Missing dealer_product_id or oscar_product_id",
                        }
                    )
                    continue

                try:
                    dp = DealerProduct.objects.get(pk=dp_id)
                except DealerProduct.DoesNotExist:
                    errors.append(
                        {
                            "dealer_product_id": dp_id,
                            "error": "DealerProduct not found",
                        }
                    )
                    continue

                try:
                    Product.objects.get(pk=oscar_id)
                except Product.DoesNotExist:
                    errors.append(
                        {
                            "oscar_product_id": oscar_id,
                            "error": "Product not found",
                        }
                    )
                    continue

                dp.canonical_product_id = oscar_id
                dp.matching_status = "manual"
                dp.save(update_fields=["canonical_product", "matching_status"])
                success.append(
                    {"dealer_product_id": dp_id, "oscar_product_id": oscar_id}
                )

            return {
                "ok": True,
                "linked": len(success),
                "errors": len(errors),
                "success": success,
                "error_details": errors,
            }

        result = await sync_to_async(_bulk)()
        await log_info(
            f"Bulk link complete: {result['linked']} linked, {result['errors']} errors"
        )
        return result
