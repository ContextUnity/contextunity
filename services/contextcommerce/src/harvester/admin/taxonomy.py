from django.contrib import admin
from django.utils.html import format_html

from ..models import Taxonomy, TaxonomyMapping, TaxonomyTerm


@admin.register(Taxonomy)
class TaxonomyAdmin(admin.ModelAdmin):
    list_display = ["key", "name", "brain_unit_id", "last_sync_at"]
    search_fields = ["key", "name"]
    readonly_fields = ["last_sync_at", "created_at"]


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
