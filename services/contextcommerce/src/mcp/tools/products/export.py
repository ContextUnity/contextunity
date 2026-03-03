from __future__ import annotations

from asgiref.sync import sync_to_async


def register(mcp):
    """Register product export tools."""

    @mcp.tool(tags={"products", "export"})
    async def export_matcher_brands(
        dealer: str = "",
    ) -> dict:
        """Return list of distinct Oscar (site) brands with product counts.

        The RLM node iterates over these brands, fetching supplier + site
        products for each one. Only brands present in Oscar are worth matching.
        """

        def _export():
            from django.apps import apps
            from django.db.models import Count

            Product = apps.get_model("catalogue", "Product")

            brands = (
                Product.objects.filter(brand__isnull=False)
                .values("brand__name")
                .annotate(site_count=Count("id"))
                .order_by("brand__name")
            )

            result = []
            for b in brands:
                result.append(
                    {
                        "brand": b["brand__name"],
                        "site_count": b["site_count"],
                    }
                )

            return {
                "brands": result,
                "total_brands": len(result),
            }

        return await sync_to_async(_export)()

    @mcp.tool(tags={"products", "export"})
    async def export_site_products(
        brand: str = "",
        limit: int = 50000,
    ) -> dict:
        """Export canonical Site products (Oscar) for RLM matching.

        Args:
            brand: Filter by brand name (case-insensitive). Use for per-brand matching.
            limit: Max results (default 50000).

        Returns:
            dict with 'total_exported' and 'products' list.
        """

        def _export():
            from django.apps import apps

            Product = apps.get_model("catalogue", "Product")

            qs = (
                Product.objects.exclude(
                    structure="parent",
                )
                .select_related(
                    "parent",
                    "product_class",
                    "brand",
                )
                .prefetch_related("categories")
            )
            if brand:
                qs = qs.filter(brand__name__iexact=brand)
            qs = qs.order_by("-date_updated")[:limit]

            results = []
            for p in qs:
                pc = p.product_class or (p.parent.product_class if p.parent else None)
                pc_name = pc.name if pc else ""

                brand_name = ""
                if hasattr(p, "brand") and p.brand_id:
                    try:
                        brand_name = p.brand.name
                    except Exception:
                        pass

                cat = p.categories.first()
                cat_name = cat.name if cat else ""

                results.append(
                    {
                        "id": p.id,
                        "title": p.title,
                        "parent_title": p.parent.title if p.parent else None,
                        "upc": p.upc or "",
                        "structure": p.structure,
                        "brand": brand_name,
                        "product_type": pc_name,
                        "category": cat_name,
                        "manufacturer_sku": getattr(p, "manufacturer_sku", "") or "",
                    }
                )

            return {"total_exported": len(results), "products": results}

        return await sync_to_async(_export)()

    @mcp.tool(tags={"products", "export"})
    async def export_taxonomies() -> dict:
        """Export system taxonomies (colors, sizes, brands) for RLM to normalize terms."""

        def _export():
            from src.harvester.models import TaxonomyTerm

            terms = TaxonomyTerm.objects.all()
            res = {"colors": [], "sizes": [], "brands": [], "categories": []}
            for t in terms:
                if t.domain in res:
                    res[t.domain].append({"slug": t.slug, "name": t.name})
            return res

        return await sync_to_async(_export)()

    @mcp.tool(tags={"products", "export"})
    async def export_manual_matches(limit: int = 1000) -> dict:
        """Export manually approved/linked matches AND wrong matches for Few-Shot learning.

        Returns both positive pairs (approved/manual) and negative pairs (wrong_match)
        so the AI can learn from human feedback.
        """

        def _export():
            import re

            from src.harvester.models import DealerProduct

            qs_good = DealerProduct.objects.filter(
                matching_status__in=["manual", "approved"], canonical_product__isnull=False
            ).select_related("canonical_product", "dealer")[:limit]

            pairs = []
            for dp in qs_good:
                pairs.append(
                    {
                        "supplier_sku": dp.sku,
                        "supplier_name": dp.name,
                        "supplier_dealer": dp.dealer.code if dp.dealer else "",
                        "oscar_upc": dp.canonical_product.upc,
                        "oscar_title": dp.canonical_product.title,
                        "oscar_id": dp.canonical_product.id,
                    }
                )

            qs_wrong = DealerProduct.objects.filter(
                matching_notes__startswith="WRONG:",
            ).select_related("dealer")[:limit]

            wrong_pairs = []
            for dp in qs_wrong:
                notes = dp.matching_notes or ""
                reason = ""
                was_title = ""
                m = re.match(r"WRONG:\s*(.+?)\s*\(was:\s*(.+?)\)$", notes)
                if m:
                    reason = m.group(1).strip()
                    was_title = m.group(2).strip()
                else:
                    reason = notes.replace("WRONG:", "").strip()

                wrong_pairs.append(
                    {
                        "supplier_sku": dp.sku,
                        "supplier_name": dp.name,
                        "supplier_dealer": dp.dealer.code if dp.dealer else "",
                        "wrong_oscar_title": was_title,
                        "reason": reason,
                    }
                )

            return {
                "total": len(pairs),
                "pairs": pairs,
                "wrong_total": len(wrong_pairs),
                "wrong_pairs": wrong_pairs,
            }

        return await sync_to_async(_export)()
