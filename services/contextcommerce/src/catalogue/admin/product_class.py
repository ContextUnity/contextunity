from django.contrib import admin
from oscar.core.loading import get_model

from .mixins import JazzminTranslatableAdmin

ProductClass = get_model("catalogue", "ProductClass")
ProductAttribute = get_model("catalogue", "ProductAttribute")


class ProductAttributeInline(admin.TabularInline):
    """Inline for product class attributes."""

    model = ProductAttribute
    extra = 1
    fields = ["name", "code", "type", "required", "option_group"]
    autocomplete_fields = ["option_group"]


@admin.register(ProductClass)
class ProductClassAdmin(JazzminTranslatableAdmin):
    """ProductClass admin with Unfold UI and translation toggle."""

    list_display = ["name", "requires_shipping", "track_stock", "attribute_count"]
    search_fields = ["name"]
    inlines = [ProductAttributeInline]

    translatable_fields = ["name"]
    exclude = ["translations"]

    @admin.display(description="Attributes")
    def attribute_count(self, obj):
        return obj.attributes.count()
