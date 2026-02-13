"""
PIM Views — Stock / DealerProducts endpoints.
"""

import json

from django.http import JsonResponse
from django.shortcuts import render
from django.db.models import Q

from ...harvester.models import DealerProduct, Dealer, Brand
from .common import apply_smart_filtering


def stock_list_view(request):
    """
    Renders the PIM Stock Dashboard with AG Grid.
    Full-featured product listing with filtering, search, and dark mode.
    """
    stats = {
        "total_products": DealerProduct.objects.count(),
        "dealers": Dealer.objects.count(),
        "brands": Brand.objects.count(),
        "raw": DealerProduct.objects.filter(status="raw").count(),
        "normalized": DealerProduct.objects.filter(status="normalized").count(),
        "enriched": DealerProduct.objects.filter(status="enriched").count(),
        "matched": DealerProduct.objects.filter(status="matched").count(),
        "manual_review": DealerProduct.objects.filter(status="manual_review").count(),
        "dealers_list": Dealer.objects.all().order_by("name"),
        "brands_list": Brand.objects.all().order_by("name"),
    }

    return render(
        request, "pim/stock/stock.html", {"stats": stats, "pim_active": "stock"}
    )


def stock_api(request):
    """
    JSON API endpoint for AG Grid data.
    Supports server-side pagination, filtering, and sorting.
    """
    start_row = int(request.GET.get("startRow", 0))
    end_row = int(request.GET.get("endRow", 100))

    # Filters
    dealer_filter = request.GET.get("dealer", "")
    brand_filter = request.GET.get("brand", "")
    status_filter = request.GET.get("status", "")
    search_query = request.GET.get("search", "")

    # Sort
    sort_field = request.GET.get("sortField", "updated_at")
    sort_order = request.GET.get("sortOrder", "desc")

    # Build queryset
    queryset = DealerProduct.objects.select_related(
        "dealer", "brand", "wiki_brand"
    ).all()

    # Apply filters
    if dealer_filter:
        queryset = queryset.filter(dealer__code=dealer_filter)
    if brand_filter:
        queryset = queryset.filter(
            Q(brand__name=brand_filter) | Q(wiki_brand__name=brand_filter)
        )
    if status_filter:
        queryset = queryset.filter(status=status_filter)

    # Apply Smart Search
    if search_query:
        queryset = apply_smart_filtering(
            queryset,
            search_query,
            ["name", "sku", "ean", "category"],
            stock_field="quantity",
        )

    # Apply Column Filters (from AG Grid)
    filter_model = request.GET.get("filterModel")
    if filter_model:
        try:
            filters = json.loads(filter_model)
            for col_id, filter_def in filters.items():
                field_map = {
                    "dealer_name": "dealer__name",
                    "brand_name": "brand__name",
                    "price_retail_uah": "price_retail_uah",
                    "quantity": "quantity",
                }

                filter_type = filter_def.get("type")
                filter_val = filter_def.get("filter")
                db_field = field_map.get(col_id, col_id)

                if filter_type == "smart":
                    queryset = apply_smart_filtering(queryset, filter_val, [db_field])
                elif filter_type == "contains":
                    queryset = queryset.filter(**{f"{db_field}__icontains": filter_val})
                elif filter_type == "equals":
                    queryset = queryset.filter(**{f"{db_field}": filter_val})
                elif filter_type == "greaterThan":
                    queryset = queryset.filter(**{f"{db_field}__gt": filter_val})
                elif filter_type == "lessThan":
                    queryset = queryset.filter(**{f"{db_field}__lt": filter_val})
        except json.JSONDecodeError:
            pass

    # Apply sorting
    if sort_order == "desc":
        sort_field = f"-{sort_field}"

    field_mapping = {
        "dealer_name": "dealer__name",
        "brand_name": "brand__name",
        "-dealer_name": "-dealer__name",
        "-brand_name": "-brand__name",
    }
    sort_field = field_mapping.get(sort_field, sort_field)

    try:
        queryset = queryset.order_by(sort_field)
    except Exception:
        queryset = queryset.order_by("-updated_at")

    total_count = queryset.count()
    products = queryset[start_row:end_row]

    rows = []
    for p in products:
        rows.append(
            {
                "id": p.id,
                "sku": p.sku or "",
                "ean": p.ean or "",
                "name": p.name,
                "dealer_name": p.dealer.name if p.dealer else "",
                "dealer_code": p.dealer.code if p.dealer else "",
                "brand_name": (p.brand.name if p.brand else "")
                or (p.wiki_brand.name if p.wiki_brand else ""),
                "category": p.category or "",
                "description": p.description or "",
                "images": p.display_images or [],
                "params": p.params or {},
                "variant": p.variant or "",
                "price_retail_uah": float(p.price_retail_uah)
                if p.price_retail_uah
                else None,
                "price_sale_uah": float(p.price_sale_uah) if p.price_sale_uah else None,
                "quantity": p.quantity,
                "status": p.status,
                "status_display": p.get_status_display(),
                "normalized_category": p.normalized_category or "",
                "normalized_size": p.normalized_size or "",
                "normalized_color": p.normalized_color or "",
                "canonical_pk": p.canonical_product_id,
                "url": p.url or "",
                "images_count": len(p.images) if p.images else 0,
                "metadata": p.metadata or {},
                "updated_at": p.updated_at.isoformat() if p.updated_at else "",
                "created_at": p.created_at.isoformat() if p.created_at else "",
            }
        )

    return JsonResponse({"rows": rows, "totalCount": total_count})


def stock_filters_api(request):
    """
    Returns available filter options (dealers, brands, statuses).
    Used for populating filter dropdowns in the UI.
    """
    dealers = list(Dealer.objects.values_list("code", "name").order_by("name"))
    # Combine harvester brands + wiki brands
    harvester_brands = set(Brand.objects.values_list("name", flat=True))
    wiki_brands = set(
        DealerProduct.objects.filter(wiki_brand__isnull=False)
        .values_list("wiki_brand__name", flat=True)
        .distinct()
    )
    brands = sorted(harvester_brands | wiki_brands)

    statuses = [
        ("raw", "Raw"),
        ("normalized", "Normalized"),
        ("enriched", "Enriched"),
        ("matched", "Matched"),
        ("manual_review", "Manual Review"),
        ("ignored", "Ignored"),
    ]

    return JsonResponse(
        {
            "dealers": [{"code": d[0], "name": d[1]} for d in dealers],
            "brands": brands,
            "statuses": statuses,
        }
    )
