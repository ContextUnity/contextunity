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
                dp = DealerProduct.objects.select_related("dealer", "brand").get(pk=dealer_product_id)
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
                for p in safe_queryset(Product.objects.filter(Q(upc=dp.sku) | Q(upc__iexact=dp.sku)))[:limit]:
                    _add(p, "sku_exact", 0.95)

            # Strategy 2: EAN
            if dp.ean and len(candidates) < limit:
                for p in safe_queryset(Product.objects.filter(upc=dp.ean).exclude(id__in=seen_ids))[:limit]:
                    _add(p, "ean_match", 0.90)

            # Strategy 3: Name keywords
            if len(candidates) < limit:
                words = [w for w in dp.name.split() if len(w) > 3]
                if words:
                    name_q = Q()
                    for word in words[:5]:
                        name_q &= Q(title__icontains=word)
                    for p in safe_queryset(
                        Product.objects.filter(name_q).exclude(id__in=seen_ids).order_by("-date_updated")
                    )[: limit - len(candidates)]:
                        _add(p, "name_contains", 0.60)

            # Strategy 4: Brand + product type
            if dp.brand and dp.product_type and len(candidates) < limit:
                for p in safe_queryset(
                    Product.objects.filter(Q(title__icontains=dp.brand.name) & Q(title__icontains=dp.product_type))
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
                    "price_retail": (float(dp.price_retail_uah) if dp.price_retail_uah else None),
                },
                "candidates": candidates[:limit],
            }

        result = await sync_to_async(_find)()
        await log_info(f"Found {len(result['candidates'])} match candidates for: {result['dealer_product']['name']}")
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
        # ── Fast path: set_pending_review (no Oscar linking needed) ──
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

            # Determine status based on mode
            if mode == "exact":
                status = "matched"      # DuckDB exact → auto-linked, no review needed
            else:
                status = "pending_review"  # AI candidate → human must approve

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

                item_status = status
                if oscar_id:
                    # Validate Oscar product exists
                    try:
                        Product.objects.get(pk=oscar_id)
                    except Product.DoesNotExist:
                        errors.append({"oscar_product_id": oscar_id, "error": "Product not found"})
                        continue
                else:
                    item_status = "unmatched"
                    oscar_id = None

                dp.canonical_product_id = oscar_id
                dp.matching_status = item_status
                dp.matching_confidence = m.get("confidence")
                dp.matching_notes = m.get("notes", "")
                dp.save(update_fields=[
                    "canonical_product", "matching_status",
                    "matching_confidence", "matching_notes",
                ])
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

    @mcp.tool(tags={"matching", "query"})
    async def heuristic_semantic_match(tenant_id: str = "", dealer: str = "", brand: str = "", search_query: str = "") -> dict:
        """Fast Python memory matching of exact/fuzzy factors before RLM."""

        def _execute():
            import re

            from django.apps import apps
            from django.db.models import Q

            from src.harvester.models import DealerProduct, TaxonomyTerm

            Product = apps.get_model("catalogue", "Product")

            def extract_taxonomy_terms(text, term_dict):
                if not text:
                    return set()
                text_padded = f" {str(text).lower()} "
                tokens = {w.lower() for w in re.split(r'[^a-zA-Z0-9]+', str(text)) if w}
                found = set()
                for term in term_dict:
                    name_lower = term['name'].lower()
                    slug_lower = term['slug'].lower()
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
            brands_list = [b['name'] for b in tax['brands']]

            # Load supplier products — skip already matched
            sup_qs = DealerProduct.objects.filter(
                canonical_product__isnull=True,
            ).exclude(
                matching_status__in=["matched", "pending_review"]
            )
            if dealer:
                sup_qs = sup_qs.filter(dealer__code=dealer)
            if brand:
                sup_qs = sup_qs.filter(brand__name__iexact=brand)
            if search_query:
                sup_qs = sup_qs.filter(
                    Q(name__icontains=search_query) | Q(sku__icontains=search_query)
                )
            sup_qs = sup_qs.select_related("brand")

            supplier_products = []
            for dp in sup_qs:
                brand_name = dp.brand.name if dp.brand else ""
                supplier_products.append({
                    "id": dp.id,
                    "sku": dp.sku or "",
                    "name": dp.name,
                    "brand": brand_name,
                    "obj": dp
                })
                if brand_name and brand_name not in brands_list:
                    brands_list.append(brand_name)

            if not supplier_products:
                return {"matched": 0, "total": 0}

            # Load site products matching the brands we are looking at
            target_brands = {p["brand"].lower() for p in supplier_products if p["brand"]}
            site_qs = Product.objects.all().select_related("parent").order_by("-date_updated")
            site_products = []
            for p in site_qs:
                site_products.append({
                    "id": p.id,
                    "title": p.title,
                    "parent_title": p.parent.title if p.parent else "",
                    "upc": p.upc or "",
                    "obj": p
                })

            # Enrich supplier products
            sup_enriched = []
            for sup in supplier_products:
                combined = f"{sup['name']} {sup['sku']}"
                sup_enriched.append({
                    "id": sup["id"],
                    "name": sup["name"],
                    "sku": sup["sku"],
                    "colors": extract_taxonomy_terms(combined, tax['colors']),
                    "sizes": extract_taxonomy_terms(combined, tax['sizes']),
                    "brand": sup["brand"].lower(),
                    "obj": sup["obj"]
                })

            matched_count = 0
            updates = []

            # Precompute target site products constraints for speed
            target_site_products = []
            for site in site_products:
                combined = f"{site['title']} {site['upc']} {site['parent_title']}"
                site_brand = normalize_brand(combined, brands_list)

                site_tokens = {w for w in re.split(r'[\s\-_/()]+', combined.lower()) if len(w) > 2}
                colors = extract_taxonomy_terms(combined, tax['colors'])
                sizes = extract_taxonomy_terms(combined, tax['sizes'])

                target_site_products.append({
                    "obj": site["obj"],
                    "brand": site_brand,
                    "tokens": site_tokens,
                    "colors": colors,
                    "sizes": sizes
                })

            # Match: For each supplier product, find the BEST matching canonical site product
            for cand in sup_enriched:
                cand_tokens = {w for w in re.split(r'[\s\-_/()]+', cand['name'].lower() + " " + cand['sku'].lower()) if len(w) > 2}

                best_match = None
                best_score = 0.0

                if not cand_tokens:
                    continue

                for site in target_site_products:
                    # 1. Brand match
                    if cand["brand"] and site["brand"] and cand["brand"] != site["brand"]:
                        continue

                    # 2. Taxonomy attributes match (strict)
                    if cand['colors']:
                        if not site['colors'] or not cand['colors'].intersection(site['colors']):
                            continue
                    if cand['sizes']:
                        if not site['sizes'] or not cand['sizes'].intersection(site['sizes']):
                            continue

                    # 3. Jaccard similarity score
                    intersection = len(cand_tokens.intersection(site["tokens"]))
                    union = len(cand_tokens.union(site["tokens"]))

                    score = intersection / union if union > 0 else 0

                    # We only want to auto-match very strong heuristic matches (confidence > 0.45)
                    if score > best_score and score > 0.45:
                        best_score = score
                        best_match = site

                if best_match:
                    cand["obj"].canonical_product = best_match["obj"]
                    cand["obj"].matching_status = "pending_review"
                    cand["obj"].matching_confidence = float(best_score)
                    cand["obj"].matching_notes = f"Heuristic match (jaccard {best_score:.2f})"
                    updates.append(cand["obj"])
                    matched_count += 1

            if updates:
                DealerProduct.objects.bulk_update(
                    updates,
                    ["canonical_product", "matching_status", "matching_confidence", "matching_notes"],
                    batch_size=500
                )

            return {"matched": matched_count, "total": len(supplier_products)}

        return await sync_to_async(_execute)()
