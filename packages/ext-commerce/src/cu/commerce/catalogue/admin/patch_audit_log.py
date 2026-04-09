from django.contrib import admin
from django.utils.html import format_html

from cu.commerce.catalogue.models import PatchAuditLog


class PatchAuditLogInline(admin.TabularInline):
    """Inline audit log on Product change form."""

    model = PatchAuditLog
    extra = 0
    readonly_fields = [
        "patch_type",
        "field_name",
        "old_value",
        "new_value",
        "confidence",
        "applied_by",
        "applied_at",
        "user",
    ]
    can_delete = False
    max_num = 0

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PatchAuditLog)
class PatchAuditLogAdmin(admin.ModelAdmin):
    """Read-only audit log for AI and manual patches."""

    list_display = [
        "product_link",
        "patch_type",
        "field_name",
        "applied_by",
        "confidence_display",
        "user",
        "applied_at",
    ]
    list_filter = ["patch_type", "applied_by", "applied_at"]
    search_fields = ["product__title", "product__upc", "field_name"]
    readonly_fields = [
        "product",
        "user",
        "patch_type",
        "field_name",
        "old_value",
        "new_value",
        "confidence",
        "sources",
        "applied_at",
        "applied_by",
    ]
    date_hierarchy = "applied_at"
    ordering = ["-applied_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Product")
    def product_link(self, obj):
        return format_html(
            '<a href="/django-admin/catalogue/product/{}/change/">{}</a>',
            obj.product_id,
            obj.product,
        )

    @admin.display(description="Confidence")
    def confidence_display(self, obj):
        if obj.confidence is None:
            return "—"
        return f"{obj.confidence:.0%}"
