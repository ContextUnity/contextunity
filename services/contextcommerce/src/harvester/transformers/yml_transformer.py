"""
Generic YML (Hotline/Rozetka) Transformer.
Handles standard fields common for most XML price lists.
"""

from pathlib import Path
from typing import Any, Dict
from lxml import etree

from src.harvester.base import BaseTransformer
from src.harvester.registry import Registry
from src.harvester.utils.common import parse_decimal, clean_string
from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)


@Registry.register_transformer("yml")
class YmlTransformer(BaseTransformer):
    """
    Standard YML Transformer.
    Extendable methods for extraction.
    """

    def get_sku(self, offer) -> str | None:
        return offer.get("id") or offer.findtext("vendorCode")

    def get_name(self, offer) -> str:
        return clean_string(offer.findtext("name") or offer.findtext("model"))

    def get_params(self, offer) -> Dict[str, str]:
        return {p.get("name"): p.text for p in offer.xpath("param") if p.get("name")}

    def get_description(self, offer) -> str:
        return clean_string(offer.findtext("description") or "")

    def get_all_prices(self, offer) -> Dict[str, Any]:
        """Extract known price fields with original keys."""
        prices = {}
        # List of potential price tags to look for
        tags = [
            "price",
            "price_uah",
            "priceUAH",
            "oldprice",
            "old_price",
            "wholesale_price",
            "rrc",
            "retail_price",
        ]

        for tag in tags:
            val = parse_decimal(offer.findtext(tag))
            if val is not None:
                prices[tag] = val
        return prices

    def get_ean(self, offer) -> str | None:
        return clean_string(offer.findtext("barcode") or offer.findtext("ean"))

    def get_images(self, offer) -> list[str]:
        return [p.text for p in offer.xpath("picture") if p.text]

    def get_brand(self, offer, params) -> str:
        return clean_string(offer.findtext("vendor"))

    def get_quantity(self, offer, params) -> int:
        """Extract stock quantity from offer.

        Looks for quantity in:
        1. Dedicated XML tags: <stock>, <quantity>, <qty>, <count>
        2. Params with stock-related names
        3. Falls back to availability-based default (100 if available, 0 if not)
        """
        # Check dedicated quantity tags
        for tag in [
            "stock",
            "quantity",
            "qty",
            "count",
            "available_count",
            "quantity_in_stock",
        ]:
            qty_val = offer.findtext(tag)
            if qty_val:
                parsed = parse_decimal(qty_val)
                if parsed is not None and parsed > 0:
                    return int(parsed)

        # Check params for stock-related values (generic only)
        for name in ["Stock", "Qty", "Quantity", "stock", "qty"]:
            val = params.get(name)
            if val:
                parsed = parse_decimal(val)
                if parsed is not None and parsed > 0:
                    return int(parsed)

        # Fallback: use availability attribute
        # available="true" means in stock, use 100 as placeholder
        if offer.get("available") == "true":
            return 100  # Generic "in stock" marker
        return 0

    def transform(self, file_path: Path, **kwargs) -> Dict[str, Any]:
        if not file_path.exists():
            return {
                "items": [],
                "errors": [f"File not found: {file_path}"],
                "stats": {},
            }

        try:
            tree = etree.parse(str(file_path))
            root = tree.getroot()
        except Exception as e:
            return {"items": [], "errors": [f"XML Parse Error: {e}"], "stats": {}}

        # Cache categories
        categories_map = {cat.get("id"): cat.text for cat in root.xpath("//category")}

        items = []
        errors = []
        offers = root.xpath("//offer")

        for idx, offer in enumerate(offers):
            try:
                sku = self.get_sku(offer)
                name = self.get_name(offer)
                # Skip if no identification possible (no SKU and no Name)
                if not sku and not name:
                    continue

                # Price Logic
                raw_prices = self.get_all_prices(offer)

                # Determine canonical prices for DealerProduct (flattened)
                # You can customize this priority list in subclasses
                current_price = (
                    raw_prices.get("price")
                    or raw_prices.get("price_uah")
                    or raw_prices.get("priceUAH")
                )
                old_price = raw_prices.get("oldprice") or raw_prices.get("old_price")

                if old_price and current_price and old_price > current_price:
                    price_retail = old_price
                    price_sale = current_price
                else:
                    price_retail = current_price
                    price_sale = None

                ean = self.get_ean(offer)
                params = self.get_params(offer)
                description = self.get_description(offer)
                images = self.get_images(offer)
                brand = self.get_brand(offer, params)
                quantity = self.get_quantity(offer, params)

                item = {
                    "sku": sku,
                    "ean": ean,
                    "name": name,
                    "prices": raw_prices,  # Store all raw prices
                    "price_retail": price_retail,
                    "price_sale": price_sale,
                    "brand_name": brand,
                    "category": clean_string(
                        categories_map.get(offer.findtext("categoryId"), "")
                    ),
                    "description": description,
                    "images": images,
                    "params": params,
                    "quantity": quantity,
                    "metadata": {},
                }

                items.append(item)

            except Exception as e:
                errors.append(f"Offer {idx}: {e}")

        # Filter out items with no stock
        items = [item for item in items if item.get("quantity", 0) > 0]

        return {
            "items": items,
            "errors": errors,
            "stats": {
                "total": len(offers),
                "processed": len(items),
                "errors": len(errors),
            },
        }
