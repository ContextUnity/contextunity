from __future__ import annotations

from asgiref.sync import sync_to_async
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info, safe_sale_price


def register(mcp):
    """Register product mutation tools."""

    @mcp.tool(tags={"products", "mutate"})
    async def update_product(
        product_id: int,
        title: str | None = None,
        description: str | None = None,
        upc: str | None = None,
        is_public: bool | None = None,
    ) -> dict:
        """Update fields on an Oscar Product.

        Args:
            product_id: Oscar Product ID.
            title: New title.
            description: New description.
            upc: New UPC/SKU.
            is_public: Set product visibility.

        Returns:
            Updated product summary.
        """
        if all(v is None for v in [title, description, upc, is_public]):
            raise ToolError("No fields to update. Provide at least one field.")

        def _update():
            from django.apps import apps

            Product = apps.get_model("catalogue", "Product")

            try:
                p = Product.objects.get(pk=product_id)
            except Product.DoesNotExist:
                raise ToolError(f"Product {product_id} not found")

            fields_updated = []
            if title is not None:
                p.title = title
                fields_updated.append("title")
            if description is not None:
                p.description = description
                fields_updated.append("description")
            if upc is not None:
                p.upc = upc
                fields_updated.append("upc")
            if is_public is not None:
                p.is_public = is_public
                fields_updated.append("is_public")

            p.save(update_fields=fields_updated)

            return {
                "ok": True,
                "product_id": p.id,
                "fields_updated": fields_updated,
                "title": p.title,
            }

        result = await sync_to_async(_update)()
        await log_info(f"Updated product {result['product_id']}: {', '.join(result['fields_updated'])}")
        return result

    @mcp.tool(tags={"products", "mutate"})
    async def update_product_price(
        product_id: int,
        price: float | None = None,
        sale_price: float | None = None,
        stock: int | None = None,
    ) -> dict:
        """Update price and/or stock for an Oscar Product.

        Args:
            product_id: Oscar Product ID.
            price: Retail price (base/normal price).
            sale_price: Sale/discounted price (lower than retail).
            stock: Stock quantity (num_in_stock).

        Returns:
            Updated price/stock info.
        """
        if all(v is None for v in [price, sale_price, stock]):
            raise ToolError("No fields to update. Provide at least one of: price, sale_price, stock.")

        def _update():
            from django.apps import apps

            Product = apps.get_model("catalogue", "Product")
            StockRecord = apps.get_model("partner", "StockRecord")
            Partner = apps.get_model("partner", "Partner")

            try:
                p = Product.objects.get(pk=product_id)
            except Product.DoesNotExist:
                raise ToolError(f"Product {product_id} not found")

            sr = StockRecord.objects.filter(product=p).first()
            if sr is None:
                partner = Partner.objects.first()
                if not partner:
                    partner = Partner.objects.create(name="Default")
                sr = StockRecord(
                    product=p,
                    partner=partner,
                    partner_sku=p.upc or f"PIM-{p.id}",
                )

            updated = []
            if price is not None:
                sr.price = price
                updated.append("price")
            if stock is not None:
                sr.num_in_stock = stock
                updated.append("stock")
            if price is not None or stock is not None:
                sr.save()

            if sale_price is not None:
                try:
                    p.sale_price = sale_price
                    p.save(update_fields=["sale_price"])
                    updated.append("sale_price")
                except Exception:
                    pass  # sale_price column may not exist yet

            return {
                "ok": True,
                "product_id": p.id,
                "price": float(sr.price) if sr.price else None,
                "sale_price": safe_sale_price(p),
                "stock": sr.num_in_stock,
                "fields_updated": updated,
            }

        return await sync_to_async(_update)()
