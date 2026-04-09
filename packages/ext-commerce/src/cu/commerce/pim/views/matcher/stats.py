from django.db.models import Q
from django.http import JsonResponse
from rest_framework.decorators import api_view

from cu.commerce.harvester.models import DealerProduct


@api_view(["GET"])
def matcher_stats_api(request):
    """Returns matching statistics for a selected brand."""
    brand = request.GET.get("brand", "")
    if not brand:
        return JsonResponse({"error": "Brand required"}, status=400)

    from django.apps import apps

    Product = apps.get_model("catalogue", "Product")

    supplier_total = DealerProduct.objects.filter(brand__name__iexact=brand).count()
    site_total = Product.objects.filter(Q(brand__name__iexact=brand) | Q(title__icontains=brand)).count()
    matched = DealerProduct.objects.filter(brand__name__iexact=brand, canonical_product__isnull=False).count()

    percent = (matched / supplier_total * 100) if supplier_total > 0 else 0

    return JsonResponse(
        {
            "supplier_count": supplier_total,
            "site_count": site_total,
            "matched_count": matched,
            "percent": round(percent, 1),
        }
    )
