"""
MCP Tools — Oscar Products (catalogue).

Query, search, and edit Oscar Products with variants, categories, brands.

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info, safe_queryset, safe_sale_price


def register(mcp):
    """Register all product tools on the given FastMCP server."""

    @mcp.tool(tags={"products", "query"})
    async def search_products(
        query: str = "",
        brand: str = "",
        category: str = "",
        structure: str = "",
        has_stock: bool | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> dict:
        """Search Oscar catalogue products with filters.

        Args:
            query: Free-text search in title (case-insensitive).
            brand: Filter by brand name (case-insensitive contains).
            category: Filter by category name (case-insensitive contains).
            structure: Filter by structure: 'standalone', 'parent', or 'child'.
            has_stock: If True, only products with stock > 0.
            limit: Max results (default 25, max 100).
            offset: Pagination offset.

        Returns:
            dict with 'total', 'products' list, 'limit', 'offset'.
        """
        if structure and structure not in ("standalone", "parent", "child"):
            raise ToolError(f"Invalid structure '{structure}'. Must be 'standalone', 'parent', or 'child'.")

        def _search():
            from django.apps import apps
            from django.db.models import Q

            Product = apps.get_model("catalogue", "Product")
            StockRecord = apps.get_model("partner", "StockRecord")

            qs = safe_queryset(Product.objects.all())

            if query:
                qs = qs.filter(title__icontains=query)
            if brand:
                qs = qs.filter(
                    Q(attr__brand__name__icontains=brand) | Q(dealer_products__brand__name__icontains=brand)
                ).distinct()
            if category:
                qs = qs.filter(categories__name__icontains=category).distinct()
            if structure:
                qs = qs.filter(structure=structure)

            if has_stock is True:
                ids_with_stock = StockRecord.objects.filter(num_in_stock__gt=0).values_list("product_id", flat=True)
                qs = qs.filter(id__in=ids_with_stock)
            elif has_stock is False:
                ids_with_stock = StockRecord.objects.filter(num_in_stock__gt=0).values_list("product_id", flat=True)
                qs = qs.exclude(id__in=ids_with_stock)

            total = qs.count()
            _limit = min(limit, 100)
            products = list(
                qs.select_related("product_class", "parent").order_by("-date_updated")[offset : offset + _limit]
            )

            results = []
            for p in products:
                sr = StockRecord.objects.filter(product=p).first()
                children_count = p.children.count() if p.structure == "parent" else 0
                dealer_count = p.dealer_products.count()

                results.append(
                    {
                        "id": p.id,
                        "title": p.title,
                        "upc": p.upc or "",
                        "structure": p.structure,
                        "product_class": (str(p.product_class) if p.product_class else ""),
                        "parent_id": p.parent_id,
                        "is_public": p.is_public,
                        "price": float(sr.price) if sr and sr.price else None,
                        "sale_price": safe_sale_price(p),
                        "stock": sr.num_in_stock if sr else 0,
                        "children_count": children_count,
                        "linked_dealers": dealer_count,
                        "categories": list(p.categories.values_list("name", flat=True)[:5]),
                        "date_updated": (p.date_updated.isoformat() if p.date_updated else None),
                    }
                )

            return {
                "total": total,
                "limit": _limit,
                "offset": offset,
                "products": results,
            }

        result = await sync_to_async(_search)()
        await log_info(f"Found {result['total']} products (returning {len(result['products'])})")
        return result

    @mcp.tool(tags={"products", "query"})
    async def get_product(product_id: int) -> dict:
        """Get full details of an Oscar Product including variants, stock, linked suppliers.

        Args:
            product_id: Oscar Product ID.

        Returns:
            Full product detail with children, stock records, linked dealer products,
            categories, attributes, and images.
        """

        def _get():
            from django.apps import apps

            Product = apps.get_model("catalogue", "Product")
            StockRecord = apps.get_model("partner", "StockRecord")

            try:
                p = safe_queryset(Product.objects.select_related("product_class", "parent")).get(pk=product_id)
            except Product.DoesNotExist:
                raise ToolError(f"Product {product_id} not found")

            sr = StockRecord.objects.filter(product=p).first()
            cats = [
                {
                    "id": c.id,
                    "name": c.name,
                    "full_name": getattr(c, "full_name", c.name),
                }
                for c in p.categories.all()
            ]
            images = [
                {
                    "id": img.id,
                    "url": img.original.url if img.original else "",
                    "caption": img.caption or "",
                    "display_order": img.display_order,
                }
                for img in p.images.all().order_by("display_order")
            ]
            attrs = {}
            attrs_i18n = {}  # {canonical_name: {lang: {name: ..., value: ...}}}
            if p.product_class:
                for av in p.attribute_values.select_related("attribute").all():
                    canonical_name = av.attribute.name
                    canonical_value = str(av.value)
                    attrs[canonical_name] = canonical_value

                    # Collect all translations for this attribute
                    attr_trans = getattr(av.attribute, "translations", {}) or {}
                    val_trans = getattr(av, "translations", {}) or {}

                    # Merge language codes from both attribute name and value translations
                    all_langs = set()
                    for lang, data in attr_trans.items():
                        if isinstance(data, dict) and data.get("name"):
                            all_langs.add(lang)
                    for lang, data in val_trans.items():
                        if isinstance(data, dict) and data.get("value_text"):
                            all_langs.add(lang)

                    if all_langs:
                        lang_data = {}
                        for lang in sorted(all_langs):
                            name_t = ""
                            if isinstance(attr_trans.get(lang), dict):
                                name_t = attr_trans[lang].get("name", "")
                            value_t = ""
                            if isinstance(val_trans.get(lang), dict):
                                value_t = val_trans[lang].get("value_text", "")
                            lang_data[lang] = {
                                "name": name_t or canonical_name,
                                "value": value_t or canonical_value,
                            }
                        attrs_i18n[canonical_name] = lang_data

            linked_dealers = []
            for dp in p.dealer_products.select_related("dealer", "brand")[:20]:
                linked_dealers.append(
                    {
                        "id": dp.id,
                        "dealer": dp.dealer.name,
                        "dealer_code": dp.dealer.code,
                        "sku": dp.sku or "",
                        "ean": dp.ean or "",
                        "name": dp.name,
                        "price_retail": (float(dp.price_retail_uah) if dp.price_retail_uah else None),
                        "price_sale": (float(dp.price_sale_uah) if dp.price_sale_uah else None),
                        "quantity": dp.quantity,
                        "matching_status": dp.matching_status,
                    }
                )

            children = []
            if p.structure == "parent":
                for child in safe_queryset(p.children.all())[:50]:
                    child_sr = StockRecord.objects.filter(product=child).first()
                    child_dealers = child.dealer_products.count()
                    children.append(
                        {
                            "id": child.id,
                            "title": child.title,
                            "upc": child.upc or "",
                            "price": (float(child_sr.price) if child_sr and child_sr.price else None),
                            "sale_price": safe_sale_price(child),
                            "stock": child_sr.num_in_stock if child_sr else 0,
                            "linked_dealers": child_dealers,
                        }
                    )

            translations = getattr(p, "translations", {}) or {}
            extra_attrs = getattr(p, "extra_attrs", {}) or {}

            return {
                "id": p.id,
                "title": p.title,
                "upc": p.upc or "",
                "slug": p.slug,
                "structure": p.structure,
                "product_class": str(p.product_class) if p.product_class else "",
                "product_class_id": p.product_class_id,
                "parent_id": p.parent_id,
                "is_public": p.is_public,
                "description": p.description or "",
                "price": float(sr.price) if sr and sr.price else None,
                "sale_price": safe_sale_price(p),
                "stock": sr.num_in_stock if sr else 0,
                "categories": cats,
                "images": images,
                "attributes": attrs,
                "attributes_i18n": attrs_i18n,
                "translations": translations,
                "extra_attrs": extra_attrs,
                "linked_dealers": linked_dealers,
                "children": children,
                "date_created": (p.date_created.isoformat() if p.date_created else None),
                "date_updated": (p.date_updated.isoformat() if p.date_updated else None),
            }

        return await sync_to_async(_get)()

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

    @mcp.tool(tags={"products", "query"})
    async def get_catalog_stats() -> dict:
        """Get overall catalog statistics.

        Returns:
            Counts of products, categories, brands, dealers, matching progress, etc.
        """

        def _stats():
            from django.apps import apps
            from django.db.models import Count

            Product = apps.get_model("catalogue", "Product")
            Category = apps.get_model("catalogue", "Category")
            StockRecord = apps.get_model("partner", "StockRecord")

            from src.harvester.models import Dealer, DealerProduct

            total_products = Product.objects.count()
            parents = Product.objects.filter(structure="parent").count()
            children = Product.objects.filter(structure="child").count()
            standalone = Product.objects.filter(structure="standalone").count()
            public_products = Product.objects.filter(is_public=True).count()

            with_stock = StockRecord.objects.filter(num_in_stock__gt=0).values("product_id").distinct().count()

            total_categories = Category.objects.count()
            total_dealers = Dealer.objects.count()
            total_dealer_products = DealerProduct.objects.count()

            matching_stats = dict(
                DealerProduct.objects.values("matching_status")
                .annotate(count=Count("id"))
                .values_list("matching_status", "count")
            )

            linked_dp = DealerProduct.objects.filter(canonical_product__isnull=False).count()

            ProductAttribute = apps.get_model("catalogue", "ProductAttribute")
            total_attrs = ProductAttribute.objects.count()
            attrs_needs_review = ProductAttribute.objects.filter(needs_review=True).count()
            attrs_with_source = ProductAttribute.objects.exclude(source_keys={}).count()

            return {
                "oscar_products": {
                    "total": total_products,
                    "parents": parents,
                    "children": children,
                    "standalone": standalone,
                    "public": public_products,
                    "with_stock": with_stock,
                },
                "categories": total_categories,
                "attributes": {
                    "total": total_attrs,
                    "needs_review": attrs_needs_review,
                    "with_source_keys": attrs_with_source,
                },
                "dealers": {
                    "count": total_dealers,
                    "names": list(Dealer.objects.values_list("name", flat=True)),
                },
                "dealer_products": {
                    "total": total_dealer_products,
                    "linked": linked_dp,
                    "unlinked": total_dealer_products - linked_dp,
                    "matching_breakdown": matching_stats,
                },
            }

        return await sync_to_async(_stats)()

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

            # Positive examples: approved/manual matches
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

            # Negative examples: products with WRONG: notes (from wrong match feedback)
            qs_wrong = DealerProduct.objects.filter(
                matching_notes__startswith="WRONG:",
            ).select_related("dealer")[:limit]

            wrong_pairs = []
            for dp in qs_wrong:
                # Extract the "was: <title>" and reason from matching_notes
                # Format: "WRONG: <reason> (was: <oscar_title>)"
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

    # ── Matcher Progress Reporting ──────────────────────────────────────

    @mcp.tool(tags={"products", "matcher"})
    async def report_matcher_progress(
        run_id: str = "",
        event: str = "info",
        stage: str = "",
        brand: str = "",
        status: str = "",
        message: str = "",
        suppliers: int = 0,
        site: int = 0,
        matched: int = 0,
        elapsed_ms: int = 0,
        brands_done: int = 0,
        brands_total: int = 0,
        tokens: int = 0,
        extra: str = "",
    ) -> dict:
        """Report matcher progress event. Called by Router node during brand-by-brand matching.

        Events are stored persistently and polled by the PIM UI.
        """
        import time

        from src.mcp.tools._matcher_progress import append_event

        ev = {
            "ts": time.time(),
            "run_id": run_id,
            "event": event,
            "stage": stage,
            "brand": brand,
            "status": status,
            "message": message,
            "suppliers": suppliers,
            "site": site,
            "matched": matched,
            "elapsed_ms": elapsed_ms,
            "brands_done": brands_done,
            "brands_total": brands_total,
            "tokens": tokens,
            "extra": extra,
        }
        append_event(run_id, ev)
        return {"ok": True}

    @mcp.tool(tags={"products", "matcher"})
    async def check_matcher_abort(run_id: str = "") -> dict:
        """Check if a matcher run should be aborted.

        Args:
            run_id: The run ID to check. If empty, checks the latest run.

        Returns:
            dict with boolean 'aborted'.
        """
        from src.mcp.tools._matcher_progress import get_latest_run_id, is_aborted

        rid = run_id or get_latest_run_id()
        if not rid:
            return {"aborted": False}

        return {"aborted": is_aborted(rid)}
