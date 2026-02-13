"""
Editor UI Views — Dealer configuration endpoints.
"""

import json

from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Count, Max

from ...harvester.models import DealerProduct, Dealer


def dealers_list_view(request):
    """
    Renders the Dealer Editor Dashboard.
    Lists all dealers with their configuration status.
    """
    from ...harvester.models import ImportRaw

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
        "pim/dealers/dealers_list.html",
        {
            "dealers": dealers_data,
            "total_dealers": len(dealers_data),
            "pim_active": "dealers",
        },
    )


def dealers_api(request):
    """
    JSON API for dealers list.
    """
    from ...harvester.models import ImportRaw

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
    from ...harvester.models import ImportRaw

    dealer = get_object_or_404(Dealer, code=code)

    # Get recent imports
    recent_imports = ImportRaw.objects.filter(dealer=dealer).order_by("-received_at")[
        :10
    ]

    # Get products by status
    status_stats = (
        DealerProduct.objects.filter(dealer=dealer)
        .values("status")
        .annotate(count=Count("id"))
    )
    status_map = {s["status"]: s["count"] for s in status_stats}

    return render(
        request,
        "pim/dealers/dealer_edit.html",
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
