from django.contrib import admin
from oscar.core.loading import get_model

ProductAttributeValue = get_model("catalogue", "ProductAttributeValue")


@admin.register(ProductAttributeValue)
class ProductAttributeValueAdmin(admin.ModelAdmin):
    """Standalone list view for all product attribute values."""

    list_display = ["product", "attribute", "value_text_short", "product_class_display"]
    list_filter = ["attribute__product_class", "attribute"]
    search_fields = ["product__title", "product__upc", "attribute__name", "value_text"]
    raw_id_fields = ["product", "attribute"]
    list_select_related = ["product", "attribute", "attribute__product_class"]
    list_per_page = 50

    @admin.display(description="Value")
    def value_text_short(self, obj):
        v = obj.value_text or str(obj.value or "")
        return v[:80] + "…" if len(v) > 80 else v

    @admin.display(description="Product Type")
    def product_class_display(self, obj):
        pc = obj.attribute.product_class if obj.attribute else None
        return pc.name if pc else "—"
