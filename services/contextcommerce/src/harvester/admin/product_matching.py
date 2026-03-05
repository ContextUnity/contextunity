from django.db.models import Count, Q
from django.http import JsonResponse
from django.template.response import TemplateResponse
from django.urls import path
from oscar.core.loading import get_model

from ..models import Brand, Dealer, DealerProduct


class DealerProductMatchingMixin:
    """Provides matching dashboard views and HTMX APIs for DealerProductAdmin."""

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "matching/",
                self.admin_site.admin_view(self.matching_view),
                name="harvester_dealerproduct_matching",
            ),
            path(
                "matching/search/",
                self.admin_site.admin_view(self.matching_search_api),
                name="harvester_matching_search",
            ),
            path(
                "matching/link/",
                self.admin_site.admin_view(self.matching_link_api),
                name="harvester_matching_link",
            ),
            path(
                "matching/skip/",
                self.admin_site.admin_view(self.matching_skip_api),
                name="harvester_matching_skip",
            ),
        ]
        return custom_urls + urls

    def matching_view(self, request):
        """Unified matching dashboard: DealerProduct → Oscar Product."""
        get_model("catalogue", "Product")

        # Filters
        dealer_id = request.GET.get("dealer")
        brand_id = request.GET.get("brand")
        status_filter = request.GET.get("matching_status", "pending")
        search_q = request.GET.get("q", "")

        qs = DealerProduct.objects.select_related("dealer", "brand", "wiki_brand", "canonical_product")
        if dealer_id:
            qs = qs.filter(dealer_id=dealer_id)
        if brand_id:
            qs = qs.filter(brand_id=brand_id)
        if status_filter:
            qs = qs.filter(matching_status=status_filter)
        if search_q:
            qs = qs.filter(Q(name__icontains=search_q) | Q(sku__icontains=search_q))

        total_qs = DealerProduct.objects.all()
        stats = {
            "total": total_qs.count(),
            "pending": total_qs.filter(matching_status="pending").count(),
            "matched": total_qs.filter(matching_status="matched").count(),
            "manual": total_qs.filter(matching_status="manual").count(),
            "new_product": total_qs.filter(matching_status="new_product").count(),
            "skipped": total_qs.filter(matching_status="skipped").count(),
        }
        if stats["total"] > 0:
            stats["match_rate"] = round((stats["matched"] + stats["manual"]) / stats["total"] * 100, 1)
        else:
            stats["match_rate"] = 0

        page_num = int(request.GET.get("page", 1))
        per_page = 20
        items = qs.order_by("-updated_at")[(page_num - 1) * per_page : page_num * per_page]
        total_filtered = qs.count()
        total_pages = max(1, (total_filtered + per_page - 1) // per_page)

        context = {
            **self.admin_site.each_context(request),
            "title": "Product Matching Dashboard",
            "items": items,
            "stats": stats,
            "dealers": Dealer.objects.annotate(cnt=Count("products")).filter(cnt__gt=0).order_by("name"),
            "brands": Brand.objects.annotate(cnt=Count("dealerproduct")).filter(cnt__gt=0).order_by("name")[:50],
            "filters": {
                "dealer": dealer_id,
                "brand": brand_id,
                "matching_status": status_filter,
                "q": search_q,
            },
            "page_num": page_num,
            "total_pages": total_pages,
            "total_filtered": total_filtered,
            "matching_statuses": DealerProduct.MATCHING_STATUS_CHOICES,
            "opts": self.model._meta,
            "has_change_permission": self.has_change_permission(request),
        }
        return TemplateResponse(request, "admin/harvester/matching/index.html", context)

    def matching_search_api(self, request):
        """HTMX: search Oscar products for matching candidates."""
        OscarProduct = get_model("catalogue", "Product")
        q = request.GET.get("q", "").strip()
        if len(q) < 2:
            return JsonResponse({"results": []})

        results = (
            OscarProduct.objects.filter(Q(title__icontains=q) | Q(upc__icontains=q))
            .select_related("product_class", "brand")
            .order_by("title")[:10]
        )
        data = [
            {
                "id": p.id,
                "title": p.title,
                "upc": p.upc or "",
                "brand": p.brand.name if p.brand else "",
                "product_class": p.product_class.name if p.product_class else "",
                "structure": p.get_structure_display(),
            }
            for p in results
        ]
        return JsonResponse({"results": data})

    def matching_link_api(self, request):
        """HTMX: link DealerProduct to Oscar Product."""
        if request.method != "POST":
            return JsonResponse({"error": "POST required"}, status=405)
        dp_id = request.POST.get("dealer_product_id")
        product_id = request.POST.get("product_id")
        if not dp_id or not product_id:
            return JsonResponse({"error": "Missing IDs"}, status=400)

        try:
            dp = DealerProduct.objects.get(pk=dp_id)
            OscarProduct = get_model("catalogue", "Product")
            product = OscarProduct.objects.get(pk=product_id)
        except (DealerProduct.DoesNotExist, OscarProduct.DoesNotExist):
            return JsonResponse({"error": "Not found"}, status=404)

        dp.canonical_product = product
        dp.matching_status = "manual"
        dp.matching_notes = f"Manually linked by {request.user.username}"
        dp.save(update_fields=["canonical_product", "matching_status", "matching_notes"])
        return JsonResponse({"ok": True, "status": "manual", "product_title": product.title})

    def matching_skip_api(self, request):
        """HTMX: skip a DealerProduct from matching."""
        if request.method != "POST":
            return JsonResponse({"error": "POST required"}, status=405)
        dp_id = request.POST.get("dealer_product_id")
        if not dp_id:
            return JsonResponse({"error": "Missing ID"}, status=400)
        try:
            dp = DealerProduct.objects.get(pk=dp_id)
        except DealerProduct.DoesNotExist:
            return JsonResponse({"error": "Not found"}, status=404)

        dp.matching_status = "skipped"
        dp.matching_notes = f"Skipped by {request.user.username}"
        dp.save(update_fields=["matching_status", "matching_notes"])
        return JsonResponse({"ok": True, "status": "skipped"})
