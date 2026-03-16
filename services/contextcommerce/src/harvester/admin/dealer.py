from django.contrib import admin
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from ..models import Dealer, DealerPriceColumn, ImportRaw


@admin.register(Dealer)
class DealerAdmin(admin.ModelAdmin):
    """Enhanced Dealer admin with full configuration editing."""

    list_display = ["name", "code", "product_count", "last_import", "config_preview"]
    search_fields = ["name", "code"]
    readonly_fields = ["product_count", "sources_display", "last_import"]
    list_filter = ["name"]
    ordering = ["name"]

    fieldsets = (
        ("Basic Info", {"fields": ("name", "code")}),
        ("Configuration", {"fields": ("config",), "description": "JSON configuration for this dealer."}),
        ("Statistics", {"fields": ("product_count", "sources_display", "last_import"), "classes": ("collapse",)}),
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
        last = ImportRaw.objects.filter(dealer=obj).order_by("-received_at").first()
        if last:
            return format_html(
                '{} - <span class="text-muted">{}</span>',
                last.received_at.strftime("%Y-%m-%d %H:%M"),
                last.status,
            )
        return "Never"

    last_import.short_description = "Last Import"


@admin.register(DealerPriceColumn)
class DealerPriceColumnAdmin(admin.ModelAdmin):
    list_display = ["dealer", "column_key", "column_name", "currency", "is_active", "is_retail"]
    list_filter = ["dealer", "is_active", "is_retail", "currency"]
    search_fields = ["column_key", "column_name"]
