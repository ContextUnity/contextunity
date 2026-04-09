import json

from django.contrib import admin
from django.utils.html import format_html

from ..models import ImportRaw


@admin.register(ImportRaw)
class ImportRawAdmin(admin.ModelAdmin):
    """Admin for viewing import history with deduplication tracking."""

    list_display = ["dealer", "source", "status_badge", "row_count", "size_display", "received_at", "processed_at"]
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
        ("Import Info", {"fields": ("dealer", "source", "status", "last_comment")}),
        ("Data", {"fields": ("row_count", "size_bytes", "content_hash")}),
        ("Timestamps", {"fields": ("received_at", "processed_at")}),
        ("Payload Preview", {"fields": ("payload_preview",), "classes": ("collapse",)}),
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
