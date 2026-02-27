"""ContextCommerce BiDi Extractor Tools."""

import logging
from typing import Any, Dict

from asgiref.sync import sync_to_async

logger = logging.getLogger(__name__)


def register_bidi_tools(registry: Any) -> None:
    """Register Bi-Directional tools for ContextRouter/Worker."""

    @registry.tool(name="export_unmatched_products")
    async def export_unmatched_products(
        dealer: str = "", brand: str = "", limit: int = 50000, **kwargs
    ) -> Dict[str, Any]:
        """Export a large batch of unmatched supplier products for RLM matching."""

        def _export():
            from src.harvester.models import DealerProduct

            qs = DealerProduct.objects.filter(
                canonical_product__isnull=True,
                status__in=["raw", "enriched", "enriching", "error"],  # Exclude deleted
            )
            if dealer:
                qs = qs.filter(dealer__code=dealer)
            if brand:
                qs = qs.filter(brand__name__iexact=brand)
            qs = qs.select_related("dealer", "brand").order_by("-updated_at")[:limit]

            results = []
            for dp in qs:
                results.append(
                    {
                        "id": dp.id,
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "ean": dp.ean or "",
                        "name": dp.name,
                        "brand": dp.brand.name if dp.brand else "",
                        "category": dp.category,
                        "normalized_category": getattr(dp, "normalized_category", ""),
                        "description": dp.description or "",
                        "params": dp.params or {},
                        "price_retail_uah": float(dp.price_retail_uah) if dp.price_retail_uah else None,
                    }
                )

            return {"total_exported": len(results), "products": results}

        return await sync_to_async(_export)()

    @registry.tool(name="export_taxonomies")
    async def export_taxonomies(tenant_id: str = "", **kwargs) -> Dict[str, Any]:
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

    @registry.tool(name="export_manual_matches")
    async def export_manual_matches(tenant_id: str = "", limit: int = 1000, **kwargs) -> Dict[str, Any]:
        """Export manually approved/linked matches to find transformation patterns (Few-Shot)."""

        def _export():
            from src.harvester.models import DealerProduct

            qs = DealerProduct.objects.filter(
                matching_status__in=["manual", "approved"], canonical_product__isnull=False
            ).select_related("canonical_product")[:limit]

            pairs = []
            for dp in qs:
                pairs.append(
                    {
                        "supplier_sku": dp.sku,
                        "supplier_name": dp.name,
                        "supplier_dealer": dp.dealer.code,
                        "oscar_upc": dp.canonical_product.upc,
                        "oscar_title": dp.canonical_product.title,
                        "oscar_id": dp.canonical_product.id,
                    }
                )
            return {"total": len(pairs), "pairs": pairs}

        return await sync_to_async(_export)()

    @registry.tool(name="export_matcher_brands")
    async def export_matcher_brands(dealer: str = "", **kwargs) -> Dict[str, Any]:
        """Return list of distinct Oscar (site) brands with product counts.

        The RLM node iterates over these brands, fetching supplier products
        for each one. Only brands that exist in Oscar are worth matching.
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

    @registry.tool(name="export_site_products")
    async def export_site_products(
        tenant_id: str = "", brand: str = "", limit: int = 50000, **kwargs
    ) -> Dict[str, Any]:
        """Export canonical Site products (Oscar) for RLM matching.

        Args:
            brand: Filter by brand name (case-insensitive). Recommended for per-brand matching.
            limit: Max products to export.
        """

        def _export():
            from django.apps import apps

            Product = apps.get_model("catalogue", "Product")

            qs = (
                Product.objects.all()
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
                # Product class (type) — child inherits from parent
                pc = p.product_class or (p.parent.product_class if p.parent else None)
                pc_name = pc.name if pc else ""

                # Brand
                brand_name = ""
                if hasattr(p, "brand") and p.brand_id:
                    try:
                        brand_name = p.brand.name
                    except Exception:
                        pass

                # Category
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

    @registry.tool(name="heuristic_semantic_match")
    async def heuristic_semantic_match(
        tenant_id: str = "", dealer: str = "", brand: str = "", **kwargs
    ) -> Dict[str, Any]:
        """Fast Python memory matching of exact/fuzzy factors before RLM."""

        def _execute():
            import re

            from django.apps import apps
            from src.harvester.models import DealerProduct, TaxonomyTerm

            Product = apps.get_model("catalogue", "Product")

            def extract_taxonomy_terms(text, term_dict):
                if not text:
                    return set()
                text_padded = f" {str(text).lower()} "
                tokens = {w.lower() for w in re.split(r"[^a-zA-Z0-9]+", str(text)) if w}
                found = set()
                for term in term_dict:
                    name_lower = term["name"].lower()
                    slug_lower = term["slug"].lower()
                    if slug_lower in tokens or name_lower in tokens:
                        found.add(slug_lower)
                    elif f" {name_lower} " in text_padded:
                        found.add(slug_lower)
                return found

            def normalize_brand(text, brands_list):
                if not text:
                    return None
                text_lower = str(text).lower()
                for b in brands_list:
                    if b.lower() in text_lower:
                        return b.lower()
                return None

            # Load taxonomies
            terms = TaxonomyTerm.objects.all()
            tax = {"colors": [], "sizes": [], "brands": [], "categories": []}
            for t in terms:
                if t.domain in tax:
                    tax[t.domain].append({"slug": t.slug, "name": t.name})
            brands_list = [b["name"] for b in tax["brands"]]

            # Load supplier products
            sup_qs = DealerProduct.objects.filter(
                canonical_product__isnull=True, status__in=["raw", "enriched", "enriching", "error"]
            )
            if dealer:
                sup_qs = sup_qs.filter(dealer__code=dealer)
            if brand:
                sup_qs = sup_qs.filter(brand__name__iexact=brand)
            sup_qs = sup_qs.select_related("brand")

            supplier_products = []
            for dp in sup_qs:
                brand_name = dp.brand.name if dp.brand else ""
                supplier_products.append(
                    {"id": dp.id, "sku": dp.sku or "", "name": dp.name, "brand": brand_name, "obj": dp}
                )
                if brand_name and brand_name not in brands_list:
                    brands_list.append(brand_name)

            if not supplier_products:
                return {"matched": 0, "total": 0}

            # Load site products matching the brands we are looking at
            target_brands = {p["brand"].lower() for p in supplier_products if p["brand"]}
            site_qs = Product.objects.all().select_related("parent").order_by("-date_updated")
            site_products = []
            for p in site_qs:
                site_products.append(
                    {
                        "id": p.id,
                        "title": p.title,
                        "parent_title": p.parent.title if p.parent else "",
                        "upc": p.upc or "",
                        "obj": p,
                    }
                )

            # Enrich supplier products
            sup_enriched = []
            for sup in supplier_products:
                combined = f"{sup['name']} {sup['sku']}"
                sup_enriched.append(
                    {
                        "id": sup["id"],
                        "name": sup["name"],
                        "sku": sup["sku"],
                        "colors": extract_taxonomy_terms(combined, tax["colors"]),
                        "sizes": extract_taxonomy_terms(combined, tax["sizes"]),
                        "brand": sup["brand"].lower(),
                        "obj": sup["obj"],
                    }
                )

            matched_count = 0
            matched_supplier_ids = set()
            updates = []

            # Match
            for site in site_products:
                combined = f"{site['title']} {site['upc']} {site['parent_title']}"
                site_brand = normalize_brand(combined, brands_list)
                if not site_brand or site_brand not in target_brands:
                    continue

                colors = extract_taxonomy_terms(combined, tax["colors"])
                sizes = extract_taxonomy_terms(combined, tax["sizes"])

                best_match = None
                best_score = 0

                for cand in sup_enriched:
                    if cand["id"] in matched_supplier_ids:
                        continue
                    if cand["brand"] != site_brand:
                        continue

                    if colors and not colors.intersection(cand["colors"]):
                        continue
                    if sizes and not sizes.intersection(cand["sizes"]):
                        continue

                    site_tokens = {w for w in re.split(r"[\s\-_/()]+", combined.lower()) if len(w) > 2}
                    cand_tokens = {
                        w
                        for w in re.split(r"[\s\-_/()]+", cand["name"].lower() + " " + cand["sku"].lower())
                        if len(w) > 2
                    }
                    score = len(site_tokens.intersection(cand_tokens))

                    if score > best_score and score > 0:
                        best_score = score
                        best_match = cand

                if best_match:
                    matched_supplier_ids.add(best_match["id"])
                    best_match["obj"].canonical_product = site["obj"]
                    best_match["obj"].matching_status = "pending_review"
                    best_match["obj"].matching_confidence = 2.0  # Heuristic confidence
                    best_match["obj"].matching_notes = f"Heuristic match (score {best_score})"
                    updates.append(best_match["obj"])
                    matched_count += 1

            if updates:
                DealerProduct.objects.bulk_update(
                    updates,
                    ["canonical_product", "matching_status", "matching_confidence", "matching_notes"],
                    batch_size=500,
                )

            return {"matched": matched_count, "total": len(supplier_products)}

        return await sync_to_async(_execute)()
