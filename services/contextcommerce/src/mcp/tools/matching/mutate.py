from __future__ import annotations

from asgiref.sync import sync_to_async
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info


def register(mcp):
    """Register matching mutate tools."""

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
                dp = DealerProduct.objects.select_related("dealer").get(pk=dealer_product_id)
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
                    partner = Partner.objects.first() or Partner.objects.create(name="Default")
                    sr = StockRecord(
                        product=product,
                        partner=partner,
                        partner_sku=product.upc or f"PIM-{product.id}",
                    )

                total_qty = 0
                best_price = None
                best_sale = None
                for linked_dp in DealerProduct.objects.filter(canonical_product=product):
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
                        pass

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
                raise ToolError(f"DealerProduct {dealer_product_id} is not linked to any product")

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
    async def bulk_link_products(
        matches: list[dict] | None = None,
        mode: str = "candidate",
        action: str = "",
        product_ids: list[int] | None = None,
    ) -> dict:
        """Link multiple supplier products to Oscar products in bulk.

        Args:
            matches: List of dicts, each with:
                - dealer_product_id: int
                - oscar_product_id: int
                - confidence: float (0.0-1.0, optional)
                - notes: str (optional, e.g. "brand+model exact, size fuzzy")
            mode: "exact" — auto-link (DuckDB high-confidence), sets status="matched"
                  "candidate" — AI proposal, sets status="pending_review" for human approval

        Returns:
            Summary of successful and failed links.
        """
        if action == "set_pending_review" and product_ids:

            def _set_pending():
                from src.harvester.models import DealerProduct

                updated = DealerProduct.objects.filter(
                    pk__in=product_ids,
                ).update(matching_status="pending_review")
                return {"ok": True, "updated": updated, "action": action}

            result = await sync_to_async(_set_pending)()
            await log_info(f"Set {result['updated']} products to pending_review")
            return result

        if not matches:
            return {"ok": False, "error": "No matches provided", "linked": 0, "errors": 0}

        await log_info(f"Bulk linking {len(matches)} pairs (mode={mode})...")

        def _bulk():
            from django.apps import apps

            from src.harvester.models import DealerProduct

            Product = apps.get_model("catalogue", "Product")

            success = []
            errors = []

            if mode == "exact":
                status = "matched"
            else:
                status = "pending_review"

            for m in matches:
                dp_id = m.get("dealer_product_id")
                oscar_id = m.get("oscar_product_id")

                if not dp_id:
                    errors.append({"input": m, "error": "Missing dealer_product_id"})
                    continue

                try:
                    dp = DealerProduct.objects.get(pk=dp_id)
                except DealerProduct.DoesNotExist:
                    errors.append({"dealer_product_id": dp_id, "error": "DealerProduct not found"})
                    continue

                if dp.matching_status in ("approved", "manual"):
                    continue

                item_status = status
                if oscar_id:
                    try:
                        oscar_prod = Product.objects.select_related("brand").get(pk=oscar_id)
                    except Product.DoesNotExist:
                        errors.append({"oscar_product_id": oscar_id, "error": "Product not found"})
                        continue

                    sup_brand = (dp.brand.name if dp.brand_id else "").lower().replace(" ", "")
                    oscar_brand = (oscar_prod.brand.name if oscar_prod.brand_id else "").lower().replace(" ", "")
                    if sup_brand and oscar_brand and sup_brand != oscar_brand:
                        errors.append(
                            {
                                "dealer_product_id": dp_id,
                                "oscar_product_id": oscar_id,
                                "error": f"Brand mismatch: supplier={dp.brand.name!r} vs oscar={oscar_prod.brand.name!r}",
                            }
                        )
                        continue
                else:
                    item_status = "not_matched"
                    oscar_id = None

                if item_status == "pending_review":
                    dp.canonical_product_id = None
                    dp.matching_notes = f"proposed_oscar_id:{oscar_id} | {m.get('notes', '')}"
                else:
                    dp.canonical_product_id = oscar_id
                    dp.matching_notes = m.get("notes", "")

                dp.matching_status = item_status
                dp.matching_confidence = m.get("confidence")
                dp.save(
                    update_fields=[
                        "canonical_product",
                        "matching_status",
                        "matching_confidence",
                        "matching_notes",
                        "updated_at",
                    ]
                )
                success.append({"dealer_product_id": dp_id, "oscar_product_id": oscar_id, "status": item_status})

            return {
                "ok": True,
                "linked": len(success),
                "errors": len(errors),
                "mode": mode,
                "status_set": status,
                "success": success,
                "error_details": errors,
            }

        result = await sync_to_async(_bulk)()
        await log_info(f"Bulk link done: {result['linked']} {mode}, {result['errors']} errors")
        return result
