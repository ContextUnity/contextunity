"""Database helpers for Gardener MCP tools."""

from cu.core import get_context_unit_logger

logger = get_context_unit_logger(__name__)


def get_dealer_examples(brand: str, limit: int) -> list[dict]:
    """Get already-normalized DealerProducts as few-shot examples.

    Mixes Oscar products (gold standard) as the primary examples,
    and fills the rest with high-confidence dealer products.
    """
    from cu.commerce.harvester.models import DealerProduct

    examples = get_oscar_examples(brand, limit=limit)

    if len(examples) < limit:
        qs = DealerProduct.objects.filter(
            enrichment__contains={"gardener": {"version": "2.0"}},
        ).select_related("brand", "dealer")

        if brand:
            qs = qs.filter(brand__name__iexact=brand)

        qs = qs.order_by("-enrichment__gardener__confidence", "-updated_at")

        for dp in qs[: (limit - len(examples))]:
            gardener_data = (dp.enrichment or {}).get("gardener", {})
            examples.append(
                {
                    "name": dp.name,
                    "brand": dp.brand.name if dp.brand else "",
                    "variant": dp.variant or "",
                    "product_type": dp.product_type or "",
                    "model_name": dp.model_name or "",
                    "normalized_category": dp.normalized_category or "",
                    "normalized_color": dp.normalized_color or "",
                    "original_color": gardener_data.get("original_color", ""),
                    "normalized_size": dp.normalized_size or "",
                    "gender": gardener_data.get("gender", ""),
                    "manufacturer_sku": gardener_data.get("manufacturer_sku", ""),
                }
            )

    return examples


def get_oscar_examples(brand: str, limit: int) -> list[dict]:
    """Get already-normalized Oscar Products as few-shot examples."""
    from django.apps import apps

    Product = apps.get_model("catalogue", "Product")

    qs = Product.objects.filter(
        normalized_data__contains={"gardener_version": "2.0"},
    ).select_related("brand")

    if brand:
        qs = qs.filter(brand__name__iexact=brand)

    qs = qs.order_by("-normalized_data__normalized_at")

    examples = []
    for p in qs[:limit]:
        nd = p.normalized_data or {}
        examples.append(
            {
                "name": p.title,
                "brand": p.brand.name if p.brand else "",
                "variant": getattr(p, "canonical_variant", "") or "",
                "product_type": nd.get("product_type", ""),
                "model_name": nd.get("model_name", ""),
                "normalized_category": nd.get("normalized_category", ""),
                "normalized_color": nd.get("normalized_color", ""),
                "original_color": nd.get("original_color", ""),
                "normalized_size": nd.get("normalized_size", ""),
                "gender": nd.get("gender", ""),
                "manufacturer_sku": nd.get("manufacturer_sku", ""),
            }
        )

    return examples


def get_dealer_products(brand: str, only_new: bool, limit: int, ids: list[int] | None = None) -> list[dict]:
    """Get DealerProducts for normalization."""
    from cu.commerce.harvester.models import DealerProduct

    qs = DealerProduct.objects.select_related("brand", "dealer", "canonical_product")

    if ids:
        qs = qs.filter(id__in=ids)
    else:
        if brand:
            qs = qs.filter(brand__name__iexact=brand)
        if only_new:
            qs = qs.exclude(enrichment__contains={"gardener": {"version": "2.0"}})

    qs = qs.order_by("created_at")

    products = []
    for dp in qs[:limit]:
        params = dp.params or {}
        products.append(
            {
                "id": dp.id,
                "name": dp.name,
                "oscar_name": dp.canonical_product.title if dp.canonical_product else "",
                "brand": dp.brand.name if dp.brand else "",
                "category": getattr(dp, "category", "") or "",
                "variant": dp.variant or "",
                "sku": dp.sku,
                "params_color": params.get("color") or params.get("ua_color") or "",
                "params_size": params.get("size") or "",
            }
        )

    return products


def get_oscar_products(brand: str, only_new: bool, limit: int, ids: list[int] | None = None) -> list[dict]:
    """Get Oscar Products for normalization."""
    from django.apps import apps

    Product = apps.get_model("catalogue", "Product")

    qs = Product.objects.select_related("brand").prefetch_related("categories")

    if ids:
        qs = qs.filter(id__in=ids)
    else:
        if brand:
            qs = qs.filter(brand__name__iexact=brand)
        if only_new:
            qs = qs.exclude(normalized_data__contains={"gardener_version": "2.0"})

    products = []
    for p in qs[:limit]:
        cat = p.categories.first()
        products.append(
            {
                "id": p.id,
                "name": p.title,
                "brand": p.brand.name if p.brand else "",
                "category": cat.name if cat else "",
                "variant": getattr(p, "canonical_variant", "") or "",
                "sku": getattr(p, "manufacturer_sku", "") or "",
                "params_color": "",
                "params_size": "",
            }
        )

    return products


def update_dealer_products(updates: list[dict]) -> int:
    """Write normalization results to DealerProducts."""
    from cu.commerce.harvester.models import DealerProduct

    count = 0
    for update in updates:
        try:
            dp = DealerProduct.objects.get(id=update["id"])
            update_fields = []

            # Direct fields
            for field in ("product_type", "model_name", "normalized_category", "normalized_color", "normalized_size"):
                value = update.get(field)
                if value:
                    setattr(dp, field, value)
                    update_fields.append(field)

            # Enrichment metadata
            enrichment = dp.enrichment or {}
            gardener_meta = update.get("enrichment_gardener", {})
            enrichment["gardener"] = gardener_meta
            dp.enrichment = enrichment
            update_fields.append("enrichment")

            if update_fields:
                dp.save(update_fields=update_fields)
                count += 1

        except DealerProduct.DoesNotExist:
            logger.warning("DealerProduct %s not found for update", update.get("id"))
        except Exception as e:
            logger.error("Failed to update DealerProduct %s: %s", update.get("id"), e)

    return count


def update_oscar_products(updates: list[dict]) -> int:
    """Write normalization results to Oscar Products."""
    from django.apps import apps

    Product = apps.get_model("catalogue", "Product")

    count = 0
    for update in updates:
        try:
            p = Product.objects.get(id=update["id"])

            nd = p.normalized_data or {}
            for field in (
                "product_type",
                "model_name",
                "manufacturer_sku",
                "normalized_category",
                "normalized_color",
                "original_color",
                "normalized_size",
                "gender",
                "extra",
            ):
                value = update.get(field) or update.get("enrichment_gardener", {}).get(field)
                if value and not nd.get(field):
                    # Don't overwrite existing values
                    nd[field] = value

            # Always update version/timestamp
            gardener_meta = update.get("enrichment_gardener", {})
            nd["gardener_version"] = gardener_meta.get("version", "2.0")
            nd["normalized_at"] = gardener_meta.get("normalized_at")

            p.normalized_data = nd
            p.save(update_fields=["normalized_data"])
            count += 1

        except Product.DoesNotExist:
            logger.warning("Oscar Product %s not found for update", update.get("id"))
        except Exception as e:
            logger.error("Failed to update Oscar Product %s: %s", update.get("id"), e)

    return count
