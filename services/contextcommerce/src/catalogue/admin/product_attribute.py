from django.contrib import admin
from oscar.core.loading import get_model

from .mixins import JazzminTranslatableAdmin

ProductAttribute = get_model("catalogue", "ProductAttribute")


@admin.register(ProductAttribute)
class ProductAttributeAdmin(JazzminTranslatableAdmin):
    """ProductAttribute admin with Unfold UI and translation toggle."""

    list_display = ["name", "code", "product_class", "type"]
    list_filter = ["product_class", "type"]
    search_fields = ["name", "code"]

    translatable_fields = ["name"]
    exclude = ["translations"]
