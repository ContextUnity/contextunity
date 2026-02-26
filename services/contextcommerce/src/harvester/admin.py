"""
Django Admin configuration for Harvester models.
Provides a professional interface for managing dealer products (PIM).
"""

import json

from django.contrib import admin
from django.db.models import Count, Q
from django.http import JsonResponse
from django.template.response import TemplateResponse
from django.urls import path
from django.utils.html import format_html
from django.utils.safestring import mark_safe
from oscar.core.loading import get_model

from .models import (
    Brand,
    Country,
    Dealer,
    DealerPriceColumn,
    DealerProduct,
    DealerProductPriceCurrent,
    DealerStockCurrent,
    DealerStockHist,
    ImportRaw,
    Taxonomy,
    TaxonomyMapping,
    TaxonomyTerm,
)


@admin.register(Dealer)
class DealerAdmin(admin.ModelAdmin):
    """
    Enhanced Dealer admin with full configuration editing.
    """

    list_display = ["name", "code", "product_count", "last_import", "config_preview"]
    search_fields = ["name", "code"]
    readonly_fields = ["product_count", "sources_display", "last_import"]
    list_filter = ["name"]
    ordering = ["name"]

    fieldsets = (
        (
            "Basic Info",
            {
                "fields": ("name", "code"),
            },
        ),
        (
            "Configuration",
            {
                "fields": ("config",),
                "description": "JSON configuration for this dealer. Includes sources, mapping rules, etc.",
            },
        ),
        (
            "Statistics",
            {
                "fields": ("product_count", "sources_display", "last_import"),
                "classes": ("collapse",),
            },
        ),
    )

    def product_count(self, obj):
        count = obj.products.count()
        return format_html(
            '<a href="/django-admin/harvester/dealerproduct/?dealer__id__exact={}">{} products</a>',
            obj.id,
            count,
        )

    product_count.short_description = "Products"

    def config_preview(self, obj):
        if obj.config:
            cfg = obj.config
            sources = cfg.get("sources", [])
            source_ids = [s.get("id", "?") for s in sources[:3]]
            return format_html(
                "<code>sources: {}</code>",
                ", ".join(source_ids) + ("..." if len(sources) > 3 else ""),
            )
        return "-"

    config_preview.short_description = "Sources"

    def sources_display(self, obj):
        if not obj.config:
            return "-"
        sources = obj.config.get("sources", [])
        if not sources:
            return "No sources configured"

        lines = []
        for s in sources:
            source_line = format_html(
                "• <strong>{}</strong>: {} ({})",
                s.get("id", "?"),
                s.get("type", "?"),
                s.get("format", "?"),
            )
            lines.append(source_line)
            if s.get("url"):
                url_line = format_html("  <small>{}...</small>", s.get("url")[:80])
                lines.append(url_line)

        return mark_safe("<br>".join(lines))

    sources_display.short_description = "Configured Sources"

    def last_import(self, obj):
        from .models import ImportRaw

        last = ImportRaw.objects.filter(dealer=obj).order_by("-received_at").first()
        if last:
            return format_html(
                '{} - <span class="text-muted">{}</span>',
                last.received_at.strftime("%Y-%m-%d %H:%M"),
                last.status,
            )
        return "Never"

    last_import.short_description = "Last Import"


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ["name", "country", "product_count"]
    search_fields = ["name"]
    list_filter = ["country"]
    autocomplete_fields = ["country"]

    def product_count(self, obj):
        return DealerProduct.objects.filter(brand=obj).count()

    product_count.short_description = "Products"


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ["name", "code"]
    search_fields = ["name", "code"]


class DealerStockCurrentInline(admin.TabularInline):
    model = DealerStockCurrent
    extra = 0
    readonly_fields = ["quantity", "valid_at"]
    can_delete = False


class DealerProductPriceCurrentInline(admin.TabularInline):
    model = DealerProductPriceCurrent
    extra = 0
    readonly_fields = ["column_name", "amount", "currency", "valid_at"]
    can_delete = False


@admin.register(DealerProduct)
class DealerProductAdmin(admin.ModelAdmin):
    """
    Main PIM interface for managing dealer products.
    Provides filtering, search, bulk actions, and a matching dashboard.
    """

    list_display = [
        "sku",
        "name_short",
        "dealer",
        "brand",
        "category_short",
        "matching_status_badge",
        "price_display",
        "quantity",
        "status_badge",
        "updated_at",
    ]
    list_filter = [
        "dealer",
        "status",
        "matching_status",
        "brand",
        ("updated_at", admin.DateFieldListFilter),
    ]
    search_fields = ["sku", "name", "ean", "category"]
    readonly_fields = [
        "created_at",
        "updated_at",
        "images_preview",
        "params_display",
        "metadata_display",
    ]
    autocomplete_fields = ["dealer", "brand"]
    list_per_page = 50
    date_hierarchy = "updated_at"
    ordering = ["-updated_at"]

    fieldsets = (
        ("Identification", {"fields": ("dealer", "sku", "ean", "name", "url")}),
        (
            "Classification",
            {
                "fields": ("category", "brand", "variant"),
                "classes": ("collapse",),
            },
        ),
        (
            "Normalization",
            {
                "fields": (
                    "normalized_category",
                    "normalized_size",
                    "normalized_color",
                    "canonical_product",
                ),
                "classes": ("collapse",),
            },
        ),
        (
            "Pricing & Stock",
            {
                "fields": ("price_retail_uah", "price_sale_uah", "quantity"),
            },
        ),
        (
            "Status",
            {
                "fields": ("status",),
            },
        ),
        (
            "Content",
            {
                "fields": ("description", "images_preview"),
                "classes": ("collapse",),
            },
        ),
        (
            "Raw Data",
            {
                "fields": ("params_display", "metadata_display"),
                "classes": ("collapse",),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("created_at", "updated_at"),
                "classes": ("collapse",),
            },
        ),
    )

    inlines = [DealerStockCurrentInline, DealerProductPriceCurrentInline]

    actions = ["mark_as_normalized", "mark_as_manual_review", "mark_as_ignored"]

    # ------------------------------------------------------------------
    # Matching Dashboard (custom admin view)
    # ------------------------------------------------------------------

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

    def name_short(self, obj):
        if len(obj.name) > 50:
            return obj.name[:50] + "..."
        return obj.name

    name_short.short_description = "Name"
    name_short.admin_order_field = "name"

    def category_short(self, obj):
        if obj.category and len(obj.category) > 30:
            return obj.category[:30] + "..."
        return obj.category or "-"

    category_short.short_description = "Category"

    def price_display(self, obj):
        if obj.price_sale_uah and obj.price_retail_uah:
            if obj.price_sale_uah < obj.price_retail_uah:
                return format_html(
                    '<span style="color: red; font-weight: bold;">{}</span> / {}',
                    f"{obj.price_sale_uah:,.0f}",
                    f"{obj.price_retail_uah:,.0f}",
                )
        if obj.price_retail_uah:
            return f"{obj.price_retail_uah:,.0f}"
        return "-"

    price_display.short_description = "Price (UAH)"

    def matching_status_badge(self, obj):
        colors = {
            "pending": "#f59e0b",
            "matched": "#10b981",
            "manual": "#3b82f6",
            "new_product": "#8b5cf6",
            "conflict": "#ef4444",
            "skipped": "#6b7280",
        }
        color = colors.get(obj.matching_status, "#6b7280")
        return format_html(
            '<span style="background:{}; color:#fff; padding:2px 8px; border-radius:4px; font-size:11px;">{}</span>',
            color,
            obj.get_matching_status_display(),
        )

    matching_status_badge.short_description = "Match"
    matching_status_badge.admin_order_field = "matching_status"

    def status_badge(self, obj):
        colors = {
            "raw": "#6c757d",
            "normalized": "#0d6efd",
            "matched": "#198754",
            "manual_review": "#ffc107",
            "ignored": "#dc3545",
        }
        color = colors.get(obj.status, "#6c757d")
        return format_html(
            '<span style="background-color: {}; color: white; padding: 2px 8px; '
            'border-radius: 4px; font-size: 11px;">{}</span>',
            color,
            obj.get_status_display(),
        )

    status_badge.short_description = "Status"
    status_badge.admin_order_field = "status"

    def images_preview(self, obj):
        image_urls = obj.display_images
        if not image_urls:
            return "-"

        html_parts = []
        for img_url in image_urls[:5]:  # Max 5 images
            html_parts.append(
                format_html(
                    '<img src="{}" style="max-height: 100px; border-radius: 4px;" />',
                    img_url,
                )
            )

        if len(image_urls) > 5:
            html_parts.append(format_html('<span style="padding: 10px;">+{} more</span>', len(image_urls) - 5))

        return mark_safe(f'<div style="display: flex; gap: 8px; flex-wrap: wrap;">{"".join(html_parts)}</div>')

    images_preview.short_description = "Images"

    def params_display(self, obj):
        if not obj.params:
            return "-"

        return format_html(
            '<pre style="max-height: 200px; overflow: auto; background: #f5f5f5; padding: 10px;">{}</pre>',
            json.dumps(obj.params, indent=2, ensure_ascii=False),
        )

    params_display.short_description = "Parameters (JSON)"

    def metadata_display(self, obj):
        if not obj.metadata:
            return "-"

        return format_html(
            '<pre style="max-height: 200px; overflow: auto; background: #f5f5f5; padding: 10px;">{}</pre>',
            json.dumps(obj.metadata, indent=2, ensure_ascii=False),
        )

    metadata_display.short_description = "Metadata (JSON)"

    @admin.action(description="Mark selected as Normalized")
    def mark_as_normalized(self, request, queryset):
        updated = queryset.update(status="normalized")
        self.message_user(request, f"{updated} products marked as normalized.")

    @admin.action(description="Mark selected for Manual Review")
    def mark_as_manual_review(self, request, queryset):
        updated = queryset.update(status="manual_review")
        self.message_user(request, f"{updated} products marked for manual review.")

    @admin.action(description="Mark selected as Ignored")
    def mark_as_ignored(self, request, queryset):
        updated = queryset.update(status="ignored")
        self.message_user(request, f"{updated} products marked as ignored.")


@admin.register(Taxonomy)
class TaxonomyAdmin(admin.ModelAdmin):
    list_display = ["key", "name", "brain_unit_id", "last_sync_at"]
    search_fields = ["key", "name"]
    readonly_fields = ["last_sync_at", "created_at"]


@admin.register(DealerPriceColumn)
class DealerPriceColumnAdmin(admin.ModelAdmin):
    list_display = [
        "dealer",
        "column_key",
        "column_name",
        "currency",
        "is_active",
        "is_retail",
    ]
    list_filter = ["dealer", "is_active", "is_retail", "currency"]
    search_fields = ["column_key", "column_name"]


# Register stock history for auditing (read-only)
@admin.register(DealerStockHist)
class DealerStockHistAdmin(admin.ModelAdmin):
    list_display = ["product", "dealer", "quantity", "changed_at"]
    list_filter = ["dealer", "changed_at"]
    readonly_fields = ["dealer", "product", "quantity", "changed_at", "raw_payload"]
    search_fields = ["product__sku", "product__name"]
    date_hierarchy = "changed_at"
    ordering = ["-changed_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ImportRaw)
class ImportRawAdmin(admin.ModelAdmin):
    """Admin for viewing import history with deduplication tracking."""

    list_display = [
        "dealer",
        "source",
        "status_badge",
        "row_count",
        "size_display",
        "received_at",
        "processed_at",
    ]
    list_filter = ["dealer", "status", "received_at"]
    search_fields = ["source", "last_comment", "content_hash"]
    date_hierarchy = "received_at"
    ordering = ["-received_at"]
    readonly_fields = [
        "dealer",
        "source",
        "content_hash",
        "size_bytes",
        "row_count",
        "received_at",
        "processed_at",
        "status",
        "last_comment",
        "payload_preview",
    ]

    fieldsets = (
        (
            "Import Info",
            {
                "fields": ("dealer", "source", "status", "last_comment"),
            },
        ),
        (
            "Data",
            {
                "fields": ("row_count", "size_bytes", "content_hash"),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("received_at", "processed_at"),
            },
        ),
        (
            "Payload Preview",
            {
                "fields": ("payload_preview",),
                "classes": ("collapse",),
            },
        ),
    )

    def status_badge(self, obj):
        colors = {
            "new": "#f59e0b",
            "ok": "#10b981",
            "duplicate": "#6b7280",
            "transformed": "#3b82f6",
            "error": "#ef4444",
        }
        color = colors.get(obj.status, "#6b7280")
        return format_html(
            '<span style="background:{}; color:#fff; padding:2px 8px; border-radius:4px; font-size:11px;">{}</span>',
            color,
            obj.get_status_display(),
        )

    status_badge.short_description = "Status"
    status_badge.admin_order_field = "status"

    def size_display(self, obj):
        if obj.size_bytes > 1024 * 1024:
            return f"{obj.size_bytes / (1024 * 1024):.1f} MB"
        elif obj.size_bytes > 1024:
            return f"{obj.size_bytes / 1024:.1f} KB"
        return f"{obj.size_bytes} B"

    size_display.short_description = "Size"

    def payload_preview(self, obj):

        if obj.payload and obj.payload.payload:
            preview = json.dumps(obj.payload.payload, indent=2, ensure_ascii=False)
            if len(preview) > 2000:
                preview = preview[:2000] + "\n... (truncated)"
            return format_html('<pre style="max-height:400px; overflow:auto;">{}</pre>', preview)
        return "-"

    payload_preview.short_description = "Payload"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


# Customize admin site header
admin.site.site_header = "ContextCommerce PIM"
admin.site.site_title = "PIM Admin"
admin.site.index_title = "Product Information Management"


@admin.register(TaxonomyTerm)
class TaxonomyTermAdmin(admin.ModelAdmin):
    list_display = ["domain", "name", "slug", "mapping_count"]
    list_filter = ["domain"]
    search_fields = ["name", "slug"]
    ordering = ["domain", "name"]

    def mapping_count(self, obj):
        return obj.mappings.count()

    mapping_count.short_description = "Mappings"


@admin.register(TaxonomyMapping)
class TaxonomyMappingAdmin(admin.ModelAdmin):
    list_display = [
        "term",
        "raw_value",
        "domain_display",
        "source",
        "is_approved_badge",
        "updated_at",
    ]
    list_filter = ["term__domain", "source", "is_approved", "updated_at"]
    search_fields = ["raw_value", "term__name", "term__slug"]
    autocomplete_fields = ["term"]
    ordering = ["-updated_at"]
    actions = ["approve_selected"]

    def domain_display(self, obj):
        return obj.term.domain

    domain_display.short_description = "Domain"
    domain_display.admin_order_field = "term__domain"

    def is_approved_badge(self, obj):
        if obj.is_approved:
            return format_html('<span style="color: green;">✓ Approved</span>')
        return format_html('<span style="color: orange;">⏳ Pending</span>')

    is_approved_badge.short_description = "Status"
    is_approved_badge.admin_order_field = "is_approved"

    @admin.action(description="Approve selected mappings")
    def approve_selected(self, request, queryset):
        cnt = queryset.update(is_approved=True)
        self.message_user(request, f"{cnt} mappings approved.")

    def get_queryset(self, request):
        """Optimize query."""
        return super().get_queryset(request).select_related("term")

from .models import HoroshopProductSyncStatus, HoroshopSyncConfig, HoroshopSyncLog


@admin.register(HoroshopSyncConfig)
class HoroshopSyncConfigAdmin(admin.ModelAdmin):
    list_display = ["id", "enabled", "dry_run", "last_sync_at", "incremental_mode"]
    actions = ["run_manual_push"]

    def has_add_permission(self, request):
        if self.model.objects.exists():
            return False
        return super().has_add_permission(request)

    @admin.action(description="Запустити Push (якщо увімкнено)")
    def run_manual_push(self, request, queryset):
        import sys
        sys.path.append("/home/oleksii/Projects/cu-projects/traverse")
        from connectors.push_products import push_to_horoshop

        for config in queryset:
            try:
                push_to_horoshop(config.id, trigger="manual_admin")
                self.message_user(request, f"Push triggered for config {config.id}")
            except Exception as e:
                self.message_user(request, f"Error triggering push for {config.id}: {e}", level="ERROR")

@admin.register(HoroshopSyncLog)
class HoroshopSyncLogAdmin(admin.ModelAdmin):
    list_display = ["status", "started_at", "products_pushed", "products_errored", "triggered_by"]
    readonly_fields = [
        "status", "started_at", "finished_at",
        "products_pushed", "products_created", "products_updated",
        "products_errored", "errors", "sync_config_snapshot", "api_responses"
    ]

@admin.register(HoroshopProductSyncStatus)
class HoroshopProductSyncStatusAdmin(admin.ModelAdmin):
    list_display = ["product", "last_push_status", "exclude_from_sync", "last_pushed_at"]
    search_fields = ["product__upc", "product__title"]
    list_filter = ["last_push_status", "exclude_from_sync"]

