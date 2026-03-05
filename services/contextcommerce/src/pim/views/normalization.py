"""
PIM Normalization Dashboard View.

Allows operators to review, edit, and re-normalize products
(both Dealer products and Oscar catalog products).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from django.apps import apps
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from src.harvester.models import DealerProduct, TaxonomyTerm


def normalization_view(request):
    """Render the Normalization SPA shell."""
    return render(
        request,
        "pim/normalization/list.html",
        {"title": "Нормалізація Gardener", "pim_active": "normalization"},
    )


def _build_category_name_map() -> dict[str, str]:
    """Build slug → human-readable name map for categories."""
    return dict(TaxonomyTerm.objects.filter(domain="categories").values_list("slug", "name"))


def normalization_api(request):
    """API to fetch products for normalization review.

    All matching products are returned at once — ag-grid handles
    client-side pagination/virtual scrolling efficiently.
    """
    source = request.GET.get("source", "dealer")
    search = request.GET.get("brand", "").strip()

    results = []
    total = 0

    # Build category slug → name lookup
    cat_names = _build_category_name_map()

    if source == "dealer":
        qs = DealerProduct.objects.select_related("brand", "dealer")
        if search:
            # Try brand first; if nothing — fall back to name search
            brand_qs = qs.filter(brand__name__icontains=search)
            name_qs = qs.filter(name__icontains=search)
            qs = brand_qs | name_qs
            qs = qs.distinct()

        # Only show items that have been through Gardener v2
        qs = qs.filter(enrichment__contains={"gardener": {"version": "2.0"}}).order_by("-updated_at")

        total = qs.count()

        for dp in qs.iterator():
            gardener = (dp.enrichment or {}).get("gardener", {})
            cat_slug = dp.normalized_category or ""
            results.append(
                {
                    "id": dp.id,
                    "dealer": dp.dealer.code,
                    "brand": dp.brand.name if dp.brand else "",
                    "name": dp.name,
                    "variant": dp.variant or "",
                    "original_sku": dp.sku or "",
                    "product_type": dp.product_type or "",
                    "model_name": dp.model_name or "",
                    "normalized_category": cat_slug,
                    "category_display": cat_names.get(cat_slug, cat_slug),
                    "normalized_color": dp.normalized_color or "",
                    "original_color": gardener.get("original_color", ""),
                    "original_size": gardener.get("original_size", ""),
                    "normalized_size": dp.normalized_size or "",
                    "gender": gardener.get("gender", ""),
                    "manufacturer_sku": gardener.get("manufacturer_sku", ""),
                    "method": gardener.get("method", ""),
                    "confidence": gardener.get("confidence", 0),
                    "taxonomy_candidates": gardener.get("taxonomy_candidates", []),
                }
            )
    else:
        # Oscar
        Product = apps.get_model("catalogue", "Product")
        qs = Product.objects.select_related("brand")

        if search:
            from django.db.models import Q

            qs = qs.filter(Q(brand__name__icontains=search) | Q(title__icontains=search)).distinct()

        qs = qs.filter(normalized_data__contains={"gardener_version": "2.0"}).order_by("-date_updated")

        total = qs.count()

        for p in qs.iterator():
            nd = p.normalized_data or {}
            cat_slug = nd.get("normalized_category", "")
            results.append(
                {
                    "id": p.id,
                    "dealer": "SITE",
                    "brand": p.brand.name if p.brand else "",
                    "name": p.title,
                    "variant": getattr(p, "canonical_variant", "") or "",
                    "original_sku": getattr(p, "upc", "") or "",
                    "product_type": nd.get("product_type", ""),
                    "model_name": nd.get("model_name", ""),
                    "normalized_category": cat_slug,
                    "category_display": cat_names.get(cat_slug, cat_slug),
                    "normalized_color": nd.get("normalized_color", ""),
                    "original_color": nd.get("original_color", ""),
                    "original_size": nd.get("original_size", ""),
                    "normalized_size": nd.get("normalized_size", ""),
                    "gender": nd.get("gender", ""),
                    "manufacturer_sku": nd.get("manufacturer_sku", ""),
                    "method": nd.get("method", ""),
                    "confidence": nd.get("confidence", 0),
                    "taxonomy_candidates": nd.get("taxonomy_candidates", []),
                }
            )

    return JsonResponse(
        {
            "products": results,
            "total": total,
        }
    )


@require_POST
def normalization_save_api(request):
    """Save manual corrections to normalized data."""
    try:
        data = json.loads(request.body)
        source = data.get("source", "dealer")
        updates = data.get("updates", [])

        if not updates:
            return JsonResponse({"success": True, "updated": 0})

        updated_count = 0
        now_iso = datetime.now(tz=timezone.utc).isoformat()

        if source == "dealer":
            for upd in updates:
                try:
                    dp = DealerProduct.objects.get(id=upd["id"])

                    for field in (
                        "product_type",
                        "model_name",
                        "normalized_category",
                        "normalized_color",
                        "normalized_size",
                    ):
                        if field in upd:
                            setattr(dp, field, upd[field])

                    enrichment = dp.enrichment or {}
                    gardener = enrichment.get("gardener", {})

                    if "gender" in upd:
                        gardener["gender"] = upd["gender"]
                    if "manufacturer_sku" in upd:
                        gardener["manufacturer_sku"] = upd["manufacturer_sku"]

                    gardener["method"] = "manual"
                    gardener["normalized_at"] = now_iso
                    gardener["confidence"] = 1.0

                    enrichment["gardener"] = gardener
                    dp.enrichment = enrichment
                    dp.save()
                    updated_count += 1
                except DealerProduct.DoesNotExist:
                    pass
        else:
            Product = apps.get_model("catalogue", "Product")
            for upd in updates:
                try:
                    p = Product.objects.get(id=upd["id"])
                    nd = p.normalized_data or {}

                    for field in (
                        "product_type",
                        "model_name",
                        "normalized_category",
                        "normalized_color",
                        "normalized_size",
                        "gender",
                        "manufacturer_sku",
                    ):
                        if field in upd:
                            nd[field] = upd[field]

                    nd["method"] = "manual"
                    nd["normalized_at"] = now_iso
                    nd["confidence"] = 1.0

                    p.normalized_data = nd
                    p.save(update_fields=["normalized_data"])
                    updated_count += 1
                except Product.DoesNotExist:
                    pass

        return JsonResponse({"success": True, "updated": updated_count})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)


@require_POST
def normalization_rerun_api(request):
    """Trigger Gardener v2 normalization for specific selected products."""
    import asyncio

    from contextcore.sdk import RouterClient
    from contextcore.token_utils import extract_token_from_http_request
    from contextcore.tokens import mint_service_token

    try:
        data = json.loads(request.body)
        source = data.get("source", "dealer")
        brand = data.get("brand", "")
        ids = data.get("ids", [])
        custom_hint = data.get("custom_prompt", "")

        if not ids:
            return JsonResponse({"error": "Не вибрано жодного товару"}, status=400)

        # Resolve tenant from token
        token_obj = extract_token_from_http_request(request)
        if token_obj:
            tenant_id = token_obj.allowed_tenants[0] if token_obj.allowed_tenants else "traverse"
        else:
            tenant_id = "traverse"

        async def _run_gardener():
            # Mint an explicit per-tenant token as requested by architectural rules
            token = mint_service_token(
                token_id="commerce-gardener-view",
                permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
                allowed_tenants=(tenant_id,),
                ttl_s=600,
            )
            async with RouterClient(token=token) as client:
                resp = await client.execute_agent(
                    graph_name="gardener",
                    payload={
                        "brand": brand,
                        "source": source,
                        "ids": ids,
                        "custom_hint": custom_hint,
                        "only_new": False,
                        "force": True,
                        "batch_size": len(ids),
                    },
                    tenant_id=tenant_id,
                )
                return resp

        # Fire and forget (in a real app this should use Huey, but for now we block/wait or run async inline)
        # Assuming the IDs aren't too many (1-50), we can just run it synchronously inline for instant feedback.
        # Given it's a batch LLM call, it might take ~10 seconds.
        asyncio.run(_run_gardener())

        return JsonResponse({"success": True, "message": f"Відправлено на ре-нормалізацію ({len(ids)} шт.)"})
    except Exception as e:
        import traceback

        traceback.print_exc()
        return JsonResponse({"error": str(e)}, status=400)
