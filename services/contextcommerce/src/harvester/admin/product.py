import json

from django.contrib import admin
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from ..models import (
    Brand,
    Dealer,
    DealerProduct,
    DealerProductPriceCurrent,
    DealerStockCurrent,
    DealerStockHist,
)
from .product_matching import DealerProductMatchingMixin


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
class DealerProductAdmin(DealerProductMatchingMixin, admin.ModelAdmin):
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
        ("Status", {"fields": ("status",)}),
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
        for img_url in image_urls[:5]:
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
