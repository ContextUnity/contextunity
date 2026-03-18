"""
MCP Tools — Product Matching.

Link/unlink supplier products to Oscar products. Find match candidates.

NOTE: Django ORM is synchronous. All DB operations are wrapped in
sync_to_async to work within FastMCP's async event loop.
"""

from __future__ import annotations

from asgiref.sync import sync_to_async
from contextcore import get_context_unit_logger
from fastmcp.exceptions import ToolError

from src.mcp.tools.utils import log_info, safe_queryset

logger = get_context_unit_logger(__name__)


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
                status = "matched"  # DuckDB exact → auto-linked, no review needed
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

                # Never overwrite confirmed human decisions
                if dp.matching_status in ("approved", "manual"):
                    continue

                item_status = status
                if oscar_id:
                    # Validate Oscar product exists
                    try:
                        oscar_prod = Product.objects.select_related("brand").get(pk=oscar_id)
                    except Product.DoesNotExist:
                        errors.append({"oscar_product_id": oscar_id, "error": "Product not found"})
                        continue

                    # Brand cross-check: reject obvious cross-brand mismatches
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

                # Only set canonical_product for confirmed statuses (exact match).
                # For pending_review (AI candidate), store proposed ID in notes —
                # human approval will set the actual link.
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

    @mcp.tool(tags={"matching", "query"})
    async def heuristic_semantic_match(
        tenant_id: str = "", dealer: str = "", brand: str = "", search_query: str = ""
    ) -> dict:
        """Fast heuristic matching with brand pre-index. O(N×B) not O(N×M)."""

        def _execute():
            import re
            from collections import defaultdict

            from django.apps import apps
            from django.db.models import Q

            from src.harvester.models import DealerProduct, TaxonomyTerm

            Product = apps.get_model("catalogue", "Product")
            TOKEN_RE = re.compile(r"[^a-zA-Z0-9а-яА-ЯіІїЇєЄґҐ]+")
            SPLIT_RE = re.compile(r"[\s\-_/()+]")

            # ── Load taxonomies (lightweight) ──
            tax_colors = []
            tax_sizes = []
            for t in TaxonomyTerm.objects.values("domain", "slug", "name").iterator():
                entry = {"slug": t["slug"].lower(), "name": t["name"].lower()}
                if t["domain"] == "colors":
                    tax_colors.append(entry)
                elif t["domain"] == "sizes":
                    tax_sizes.append(entry)

            def _extract_terms(text, term_list):
                if not text:
                    return frozenset()
                text_lower = str(text).lower()
                tokens = set(TOKEN_RE.split(text_lower))
                found = set()
                for t in term_list:
                    if t["slug"] in tokens or t["name"] in tokens:
                        found.add(t["slug"])
                return frozenset(found)

            def _tokenize(text):
                return frozenset(w for w in SPLIT_RE.split(text.lower()) if len(w) > 2)

            # ── Load supplier products (values only, no ORM objects) ──
            sup_fields = [
                "id",
                "name",
                "sku",
                "ean",
                "brand__name",
                "product_type",
                "model_name",
                "normalized_category",
                "normalized_color",
                "normalized_size",
                "enrichment",
            ]
            sup_qs = DealerProduct.objects.filter(
                canonical_product__isnull=True,
            ).exclude(matching_status__in=["matched", "pending_review"])
            if dealer:
                sup_qs = sup_qs.filter(dealer__code=dealer)
            if brand:
                sup_qs = sup_qs.filter(brand__name__iexact=brand)
            if search_query:
                sup_qs = sup_qs.filter(Q(name__icontains=search_query) | Q(sku__icontains=search_query))

            def _norm_sku(v):
                """Normalize SKU for comparison: strip, lowercase, remove spaces."""
                return re.sub(r"\s+", "", (v or "")).strip().lower()

            # Group suppliers by brand
            sup_by_brand = defaultdict(list)
            sup_total = 0
            for row in sup_qs.values(*sup_fields).iterator(chunk_size=2000):
                brand_name = (row["brand__name"] or "").lower()
                combined = f"{row['name']} {row['sku'] or ''}"
                gardener = (row["enrichment"] or {}).get("gardener", {})
                gender = gardener.get("gender", "")

                sup_by_brand[brand_name].append(
                    {
                        "id": row["id"],
                        "tokens": _tokenize(combined),
                        "colors": _extract_terms(combined, tax_colors),
                        "sizes": _extract_terms(combined, tax_sizes),
                        "brand": brand_name,
                        "sku_norm": _norm_sku(row["sku"]),
                        "ean_norm": _norm_sku(row["ean"]),
                        "n_cat": (row["normalized_category"] or "").lower(),
                        "n_type": (row["product_type"] or "").lower(),
                        "n_model": (row["model_name"] or "").lower(),
                        "n_color": (row["normalized_color"] or "").lower(),
                        "n_size": (row["normalized_size"] or "").lower(),
                        "n_gender": gender.lower(),
                    }
                )
                sup_total += 1

            if not sup_by_brand:
                return {"matched": 0, "total": 0}

            # ── Load site products, indexed by brand FK (exclude parents) ──
            site_fields = ["id", "title", "upc", "parent__title", "brand__name", "manufacturer_sku", "normalized_data"]
            site_by_brand = defaultdict(list)
            site_no_brand = []

            site_qs = Product.objects.exclude(structure="parent")
            for row in site_qs.values(*site_fields).iterator(chunk_size=2000):
                title = row["title"] or ""
                parent_title = row["parent__title"] or ""
                upc = row["upc"] or ""
                msku = row.get("manufacturer_sku") or ""
                combined = f"{title} {upc} {parent_title}"

                nd = row["normalized_data"] or {}

                entry = {
                    "id": row["id"],
                    "tokens": _tokenize(combined),
                    "colors": _extract_terms(combined, tax_colors),
                    "sizes": _extract_terms(combined, tax_sizes),
                    "upc_norm": _norm_sku(upc),
                    "msku_norm": _norm_sku(msku),
                    "n_cat": (nd.get("normalized_category") or "").lower(),
                    "n_type": (nd.get("product_type") or "").lower(),
                    "n_model": (nd.get("model_name") or "").lower(),
                    "n_color": (nd.get("normalized_color") or "").lower(),
                    "n_size": (nd.get("normalized_size") or "").lower(),
                    "n_gender": (nd.get("gender") or "").lower(),
                }

                site_brand = (row["brand__name"] or "").lower()
                if site_brand:
                    site_by_brand[site_brand].append(entry)
                else:
                    site_no_brand.append(entry)

            # ── Match brand-by-brand ──
            matched_count = 0
            updates = []  # (id, oscar_id, confidence)
            brand_names = sorted(sup_by_brand.keys())
            total_brands = len(brand_names)

            for brand_idx, brand_key in enumerate(brand_names):
                brand_suppliers = sup_by_brand[brand_key]
                brand_sites = site_by_brand.get(brand_key, []) + site_no_brand
                brand_matched = 0

                for cand in brand_suppliers:
                    if not cand["tokens"] and not cand["sku_norm"] and not cand["ean_norm"]:
                        continue

                    best_id = None
                    best_score = 0.0

                    # Priority 1: SKU/EAN exact match (highest confidence)
                    if cand["sku_norm"] or cand["ean_norm"]:
                        for site in brand_sites:
                            if cand["sku_norm"] and (
                                cand["sku_norm"] == site["upc_norm"] or cand["sku_norm"] == site["msku_norm"]
                            ):
                                best_id = site["id"]
                                best_score = 0.95
                                break
                            if cand["ean_norm"] and (
                                cand["ean_norm"] == site["upc_norm"] or cand["ean_norm"] == site["msku_norm"]
                            ):
                                best_id = site["id"]
                                best_score = 0.95
                                break

                    # Priority 1.5: Gardener Normalized Features Exact Match (auto-match)
                    if not best_id and cand["n_cat"] and cand["n_model"] and cand["n_type"]:
                        for site in brand_sites:
                            if (
                                site["n_cat"] == cand["n_cat"]
                                and site["n_model"] == cand["n_model"]
                                and site["n_type"] == cand["n_type"]
                                and site["n_color"] == cand["n_color"]
                                and site["n_size"] == cand["n_size"]
                                and site["n_gender"] == cand["n_gender"]
                            ):
                                best_id = site["id"]
                                best_score = 0.99
                                break

                    # Priority 2: Token similarity (Jaccard)
                    if not best_id and cand["tokens"]:
                        for site in brand_sites:
                            if cand["colors"] and not cand["colors"] & site["colors"]:
                                continue
                            if cand["sizes"] and not cand["sizes"] & site["sizes"]:
                                continue

                            inter = len(cand["tokens"] & site["tokens"])
                            if inter == 0:
                                continue
                            union = len(cand["tokens"] | site["tokens"])
                            score = inter / union

                            if score > best_score and score > 0.45:
                                best_score = score
                                best_id = site["id"]

                    if best_id:
                        updates.append((cand["id"], best_id, best_score))
                        brand_matched += 1
                        matched_count += 1

                if brand_matched:
                    logger.info(
                        "Heuristic: %s — %d матчів [%d/%d]",
                        brand_key or "(no brand)",
                        brand_matched,
                        brand_idx + 1,
                        total_brands,
                    )

            # ── Bulk save ──
            if updates:
                from django.db import connection

                table = DealerProduct._meta.db_table
                with connection.cursor() as cursor:
                    for batch_start in range(0, len(updates), 500):
                        batch = updates[batch_start : batch_start + 500]
                        values_parts = []
                        params = []
                        for dp_id, oscar_id, conf in batch:
                            values_parts.append("(%s, %s, %s)")
                            params.extend([dp_id, oscar_id, conf])

                        sql = f"""
                            UPDATE {table} AS dp
                            SET canonical_product_id = v.oscar_id,
                                matching_status = CASE WHEN v.conf >= 0.95 THEN 'matched' ELSE 'pending_review' END,
                                matching_confidence = v.conf,
                                matching_notes = CASE WHEN v.conf >= 0.95 THEN 'Exact/Normalized Match' ELSE 'Heuristic (jaccard ' || ROUND(v.conf::numeric, 2)::text || ')' END
                            FROM (VALUES {",".join(values_parts)}) AS v(dp_id, oscar_id, conf)
                            WHERE dp.id = v.dp_id
                        """
                        cursor.execute(sql, params)

            return {"matched": matched_count, "total": sup_total, "brands": total_brands}

        return await sync_to_async(_execute)()
