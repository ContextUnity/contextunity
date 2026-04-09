from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from cu.commerce.harvester.models import DealerProduct


@require_http_methods(["GET"])
def matcher_view(request):
    """Renders the HTML shell and AG-Grid container for the AI Matcher panel."""
    from cu.commerce.harvester.models import Dealer

    unmatched_count = DealerProduct.objects.filter(
        canonical_product__isnull=True,
        status__in=["raw", "enriched", "enriching", "error"],
    ).count()
    pending_review_count = DealerProduct.objects.filter(
        matching_status="pending_review",
    ).count()

    # Load dealers and brands for filters
    dealers = list(Dealer.objects.values("id", "name", "code").order_by("name"))

    # Get brands that exist in unmatched products
    brands = list(
        DealerProduct.objects.filter(
            brand__isnull=False,
            # We fetch all brands to let the filter explore even matched products, but we can limit
        )
        .values_list("brand__name", flat=True)
        .distinct()
        .order_by("brand__name")
    )

    return render(
        request,
        "pim/matcher.html",
        {
            "unmatched_count": unmatched_count,
            "pending_review_count": pending_review_count,
            "dealers": dealers,
            "brands": brands,
        },
    )
