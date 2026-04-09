from django.db.models import Q
from django.http import JsonResponse
from rest_framework.decorators import api_view

from cu.commerce.harvester.models import DealerProduct


def _serialize_canonical_product(cp):
    """Helper to serialize an Oscar Product for the matcher UI."""
    if not cp:
        return None
    cat_name = ""
    first_cat = cp.categories.first()
    if first_cat:
        cat_name = first_cat.name
    return {
        "id": cp.id,
        "title": cp.title,
        "upc": getattr(cp, "upc", "") or "",
        "category": cat_name,
    }


@api_view(["GET"])
def pending_matches_api(request):
    """
    AG-Grid server-side data source for the Matcher panel.

    Returns DealerProducts in `pending_review` status with their
    suggested canonical product for human approval.
    """
    start_row = int(request.GET.get("startRow", 0))
    end_row = int(request.GET.get("endRow", 100))
    limit = end_row - start_row

    status_filter = request.GET.get("status", "pending_review")
    dealer_filter = request.GET.get("dealer", "")
    brand_filter = request.GET.get("brand", "")
    search_query = request.GET.get("search", "")

    rows = []

    if status_filter == "unmatched":
        # Unlinked supplier products (DealerProducts without canonical Oscar product)
        queryset = DealerProduct.objects.filter(
            canonical_product__isnull=True,
        ).exclude(matching_status="pending_review")

        if dealer_filter:
            queryset = queryset.filter(dealer__code=dealer_filter)
        if brand_filter:
            queryset = queryset.filter(brand__name__iexact=brand_filter)
        if search_query:
            queryset = queryset.filter(
                Q(name__icontains=search_query)
                | Q(sku__icontains=search_query)
                | Q(brand__name__icontains=search_query)
                | Q(category__icontains=search_query)
            )

        queryset = queryset.select_related("dealer", "brand").order_by("dealer__name", "brand__name", "name")
        total = queryset.count()
        page = queryset[start_row:end_row]

        for dp in page:
            rows.append(
                {
                    "id": dp.id,
                    "dealer_name": dp.dealer.name if dp.dealer else str(dp.dealer_id),
                    "brand": str(dp.brand) if dp.brand else "",
                    "category": dp.category,
                    "name": dp.name,
                    "sku": dp.sku,
                    "variant": dp.variant,
                    "quantity": dp.quantity,
                    "price_retail_uah": str(dp.price_retail_uah) if dp.price_retail_uah else None,
                    "matching_status": "unmatched",
                }
            )

        return JsonResponse(
            {
                "rows": rows,
                "lastRow": total if len(rows) < limit else -1,
                "totalRowCount": total,
            }
        )

    # Default (pending_review, matched) uses DealerProduct
    if status_filter == "matched":
        queryset = DealerProduct.objects.filter(
            matching_status__in=["matched", "manual", "approved"],
            canonical_product__isnull=False,
        )
    else:  # pending_review
        queryset = DealerProduct.objects.filter(matching_status="pending_review")

    if dealer_filter:
        queryset = queryset.filter(dealer__code=dealer_filter)
    if brand_filter:
        queryset = queryset.filter(brand__name__iexact=brand_filter)

    queryset = queryset.select_related("canonical_product", "dealer").prefetch_related("canonical_product__categories")

    # ── Server-side sorting (AG Grid sends sortField + sortDir) ──
    sort_field = request.GET.get("sortField", "")
    sort_dir = request.GET.get("sortDir", "asc")
    SORT_MAP = {
        "matching_confidence": "matching_confidence",
        "matching_status": "matching_status",
        "name": "name",
        "sku": "sku",
        "dealer_name": "dealer__name",
        "brand": "brand__name",
        "quantity": "quantity",
        "price_retail_uah": "price_retail_uah",
    }
    if sort_field in SORT_MAP:
        order = SORT_MAP[sort_field]
        if sort_dir == "desc":
            order = f"-{order}"
        queryset = queryset.order_by(order, "id")
    else:
        queryset = queryset.order_by("-matching_confidence", "id")

    # Search filter
    if search_query:
        queryset = queryset.filter(
            Q(name__icontains=search_query)
            | Q(sku__icontains=search_query)
            | Q(brand__name__icontains=search_query)
            | Q(canonical_product__title__icontains=search_query)
            | Q(canonical_product__upc__icontains=search_query)
        )

    total = queryset.count()
    page = queryset[start_row:end_row]

    for dp in page:
        suggested = _serialize_canonical_product(dp.canonical_product)

        # For pending_review: canonical_product is None, read proposed Oscar ID from notes
        if not suggested and dp.matching_status == "pending_review" and dp.matching_notes:
            import re as _re

            m = _re.search(r"proposed_oscar_id:(\d+)", dp.matching_notes)
            if m:
                from django.apps import apps

                Product = apps.get_model("catalogue", "Product")
                try:
                    proposed = Product.objects.prefetch_related("categories").get(pk=int(m.group(1)))
                    suggested = _serialize_canonical_product(proposed)
                except Product.DoesNotExist:
                    pass

        rows.append(
            {
                "id": dp.id,
                "dealer_name": dp.dealer.name if dp.dealer else str(dp.dealer_id),
                "sku": dp.sku,
                "name": dp.name,
                "variant": dp.variant,
                "quantity": dp.quantity,
                "brand": str(dp.brand) if dp.brand else "",
                "category": dp.category,
                "price_retail_uah": str(dp.price_retail_uah) if dp.price_retail_uah else None,
                "matching_status": dp.matching_status,
                "matching_confidence": dp.matching_confidence,
                "matching_notes": dp.matching_notes,
                "suggested_product": suggested,
            }
        )

    return JsonResponse(
        {
            "rows": rows,
            "lastRow": total if len(rows) < limit else -1,
            "totalRowCount": total,
        }
    )
