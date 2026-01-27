"""
Editor UI Views - PIM Dashboard with AG Grid integration.
Provides professional product listing and management interface.
"""

from django.shortcuts import render
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Q

from ..core.a2ui import A2UIRenderer
from ..harvester.models import DealerProduct, Dealer, Brand


def sidebar_view(request):
    """Renders the main sidebar component."""
    return render(request, "editor_ui/sidebar.html")


def apply_smart_filtering(queryset, query_str, fields, stock_field="quantity"):
    """
    Applies smart filtering logic:
    Space = AND (narrow)
    Comma = OR (options)
    + = OR (groups)
    - = Exclude
    > / < = Stock Quantity Filter
    """
    if not query_str:
        return queryset

    final_q = Q()

    # Split by + for OR groups
    groups = [g.strip() for g in query_str.split("+") if g.strip()]

    for group in groups:
        group_q = Q()
        # Split by space for AND tokens
        tokens = [t.strip() for t in group.split() if t.strip()]

        for token in tokens:
            # Handle Stock Filters
            if token.startswith(">"):
                try:
                    val = int(token[1:])
                    group_q &= Q(**{f"{stock_field}__gt": val})
                    continue
                except ValueError:
                    pass
            if token.startswith("<"):
                try:
                    val = int(token[1:])
                    group_q &= Q(**{f"{stock_field}__lt": val})
                    continue
                except ValueError:
                    pass

            is_negative = token.startswith("-")
            if is_negative:
                raw_token = token[1:]
            else:
                raw_token = token

            if not raw_token:
                continue

            # Split by comma for OR options
            options = [o.strip() for o in raw_token.split(",") if o.strip()]
            if not options:
                continue

            # Combine options with OR
            options_q = Q()
            for opt in options:
                # Search across all specified fields for this option
                field_q = Q()
                for field in fields:
                    field_q |= Q(**{f"{field}__icontains": opt})
                options_q |= field_q

            if is_negative:
                group_q &= ~options_q
            else:
                group_q &= options_q

        final_q |= group_q

    return queryset.filter(final_q)


@csrf_exempt
def send_request(request):
    """Handles incoming agent commands from the UI."""
    command = request.POST.get("command")

    # Simulate Agent Response
    html = A2UIRenderer.render_thought("Overlord", f"Processing command: {command}")

    # Simulate a patch proposal (Test)
    if "update" in command.lower():
        html += A2UIRenderer.render_proposal(
            {"sku": "TRV-001", "changes": {"price": "1200 UAH", "stock": "50"}}
        )

    return HttpResponse(html)


def stream_updates(request):
    """Polling endpoint for agent status updates."""
    # Placeholder: Return latest thoughts from ContextUnit log
    return HttpResponse("")


# =============================================================================
# PIM Dashboard Views
# =============================================================================


def products_list_view(request):
    """
    Renders the PIM Products Dashboard with AG Grid.
    Full-featured product listing with filtering, search, and dark mode.
    """
    # Get initial stats for the dashboard header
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

    return render(request, "editor_ui/products_list.html", {"stats": stats})


def products_api(request):
    """
    JSON API endpoint for AG Grid data.
    Supports server-side pagination, filtering, and sorting.
    """
    # Get query parameters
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
    # Build queryset
    queryset = DealerProduct.objects.select_related("dealer", "brand").all()

    # Apply filters
    if dealer_filter:
        queryset = queryset.filter(dealer__code=dealer_filter)
    if brand_filter:
        queryset = queryset.filter(brand__name=brand_filter)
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
        import json

        try:
            filters = json.loads(filter_model)
            for col_id, filter_def in filters.items():
                # Map frontend colIds to model fields
                field_map = {
                    "dealer_name": "dealer__name",
                    "brand_name": "brand__name",
                    "price_retail_uah": "price_retail_uah",
                    "quantity": "quantity",
                }

                # Check for smart filter type or standard text/number types
                filter_type = filter_def.get("type")
                filter_val = filter_def.get("filter")

                db_field = field_map.get(col_id, col_id)

                if filter_type == "smart":
                    # Apply smart filtering to this specific column
                    queryset = apply_smart_filtering(queryset, filter_val, [db_field])
                elif filter_type == "contains":  # Standard AG Grid Text
                    queryset = queryset.filter(**{f"{db_field}__icontains": filter_val})
                elif filter_type == "equals":  # Standard AG Grid Number/Text
                    queryset = queryset.filter(**{f"{db_field}": filter_val})
                elif filter_type == "greaterThan":
                    queryset = queryset.filter(**{f"{db_field}__gt": filter_val})
                elif filter_type == "lessThan":
                    queryset = queryset.filter(**{f"{db_field}__lt": filter_val})
                # Add more standard AG Grid filter types if needed (startsWith, endsWith, inRange, etc.)

        except json.JSONDecodeError:
            pass

    # Apply sorting
    if sort_order == "desc":
        sort_field = f"-{sort_field}"

    # Map frontend field names to model fields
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

    # Get total count before pagination

    total_count = queryset.count()

    # Paginate
    products = queryset[start_row:end_row]

    # Serialize data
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
                "brand_name": p.brand.name if p.brand else "",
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
                "canonical_pk": p.canonical_pk,
                "url": p.url or "",
                "images_count": len(p.images) if p.images else 0,
                "metadata": p.metadata or {},
                "updated_at": p.updated_at.isoformat() if p.updated_at else "",
                "created_at": p.created_at.isoformat() if p.created_at else "",
            }
        )

    return JsonResponse(
        {
            "rows": rows,
            "totalCount": total_count,
        }
    )


def products_filters_api(request):
    """
    Returns available filter options (dealers, brands, statuses).
    Used for populating filter dropdowns in the UI.
    """
    dealers = list(Dealer.objects.values_list("code", "name").order_by("name"))
    brands = list(Brand.objects.values_list("name", flat=True).order_by("name"))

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


# =============================================================================
# Dealer Editor Views
# =============================================================================


def dealers_list_view(request):
    """
    Renders the Dealer Editor Dashboard.
    Lists all dealers with their configuration status.
    """
    from ..harvester.models import ImportRaw
    from django.db.models import Count, Max

    dealers = Dealer.objects.annotate(
        product_count=Count("products"),
    ).order_by("name")

    # Get last import dates
    last_imports = ImportRaw.objects.values("dealer_id").annotate(
        last_import=Max("received_at")
    )
    last_import_map = {li["dealer_id"]: li["last_import"] for li in last_imports}

    dealers_data = []
    for d in dealers:
        config = d.config or {}
        sources = config.get("sources", [])
        dealers_data.append(
            {
                "id": d.id,
                "name": d.name,
                "code": d.code,
                "product_count": d.product_count,
                "source_count": len(sources),
                "sources": [s.get("id", "?") for s in sources],
                "last_import": last_import_map.get(d.id),
                "has_config": bool(config),
            }
        )

    return render(
        request,
        "editor_ui/dealers_list.html",
        {
            "dealers": dealers_data,
            "total_dealers": len(dealers_data),
        },
    )


def dealers_api(request):
    """
    JSON API for dealers list.
    """
    from ..harvester.models import ImportRaw
    from django.db.models import Count, Max

    dealers = Dealer.objects.annotate(
        product_count=Count("products"),
    ).order_by("name")

    last_imports = ImportRaw.objects.values("dealer_id").annotate(
        last_import=Max("received_at")
    )
    last_import_map = {li["dealer_id"]: li["last_import"] for li in last_imports}

    rows = []
    for d in dealers:
        config = d.config or {}
        sources = config.get("sources", [])
        rows.append(
            {
                "id": d.id,
                "name": d.name,
                "code": d.code,
                "product_count": d.product_count,
                "source_count": len(sources),
                "sources": [s.get("id", "?") for s in sources],
                "last_import": last_import_map.get(d.id).isoformat()
                if last_import_map.get(d.id)
                else None,
                "has_config": bool(config),
            }
        )

    return JsonResponse({"dealers": rows})


def dealer_edit_view(request, code):
    """
    Renders the dealer edit page with JSON editor for config.
    """
    from django.shortcuts import get_object_or_404
    import json

    dealer = get_object_or_404(Dealer, code=code)

    # Get recent imports
    from ..harvester.models import ImportRaw

    recent_imports = ImportRaw.objects.filter(dealer=dealer).order_by("-received_at")[
        :10
    ]

    # Get products by status
    from django.db.models import Count

    status_stats = (
        DealerProduct.objects.filter(dealer=dealer)
        .values("status")
        .annotate(count=Count("id"))
    )
    status_map = {s["status"]: s["count"] for s in status_stats}

    return render(
        request,
        "editor_ui/dealer_edit.html",
        {
            "dealer": dealer,
            "config_json": json.dumps(
                dealer.config or {}, indent=2, ensure_ascii=False
            ),
            "recent_imports": recent_imports,
            "product_count": DealerProduct.objects.filter(dealer=dealer).count(),
            "status_stats": status_map,
        },
    )


@csrf_exempt
def dealer_detail_api(request, code):
    """
    API endpoint for dealer details and config update.
    GET: Returns dealer information
    PUT/POST: Updates dealer configuration
    """
    from django.shortcuts import get_object_or_404
    import json

    dealer = get_object_or_404(Dealer, code=code)

    if request.method in ("PUT", "POST"):
        try:
            data = json.loads(request.body)

            if "name" in data:
                dealer.name = data["name"]
            if "config" in data:
                dealer.config = data["config"]

            dealer.save()

            return JsonResponse(
                {
                    "success": True,
                    "message": f"Dealer {code} updated successfully",
                }
            )
        except json.JSONDecodeError as e:
            return JsonResponse(
                {"success": False, "error": f"Invalid JSON: {e}"}, status=400
            )
        except Exception as e:
            return JsonResponse({"success": False, "error": str(e)}, status=500)

    # GET
    config = dealer.config or {}
    return JsonResponse(
        {
            "id": dealer.id,
            "name": dealer.name,
            "code": dealer.code,
            "config": config,
            "product_count": dealer.products.count(),
        }
    )
