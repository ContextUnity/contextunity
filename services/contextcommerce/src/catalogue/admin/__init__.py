"""Django Admin for Oscar catalogue models with Jazzmin UI and AI enrichment.

Features:
- Jazzmin modern admin UI with collapsible fieldsets
- Translation toggles (🇬🇧/📝) for translatable fields
- AI Enrich button with HTMX OOB swaps
- Rich text editing for description fields via CKEditor
- Variant management (parent/child products)
- Product attributes inline editing
- SEO meta fields
"""

from django.contrib import admin
from oscar.core.loading import get_model

from src.catalogue.models import PatchAuditLog

from .attribute_option import AttributeOptionAdmin
from .attribute_option_group import AttributeOptionGroupAdmin
from .category import CategoryAdmin, CategoryForm
from .patch_audit_log import PatchAuditLogAdmin
from .product import ProductAdmin, ProductForm
from .product_attribute import ProductAttributeAdmin
from .product_attribute_value import ProductAttributeValueAdmin
from .product_class import ProductClassAdmin

Category = get_model("catalogue", "Category")
Product = get_model("catalogue", "Product")
ProductClass = get_model("catalogue", "ProductClass")
ProductAttribute = get_model("catalogue", "ProductAttribute")
ProductAttributeValue = get_model("catalogue", "ProductAttributeValue")
AttributeOptionGroup = get_model("catalogue", "AttributeOptionGroup")
AttributeOption = get_model("catalogue", "AttributeOption")

# Unregister default Oscar admins if they exist
for model in [
    Category,
    Product,
    ProductClass,
    ProductAttribute,
    ProductAttributeValue,
    AttributeOptionGroup,
    AttributeOption,
]:
    try:
        admin.site.unregister(model)
    except admin.sites.NotRegistered:
        pass

# Register our customized admins
admin.site.register(Category, CategoryAdmin)
admin.site.register(ProductClass, ProductClassAdmin)
admin.site.register(ProductAttribute, ProductAttributeAdmin)
admin.site.register(ProductAttributeValue, ProductAttributeValueAdmin)
admin.site.register(AttributeOptionGroup, AttributeOptionGroupAdmin)
admin.site.register(AttributeOption, AttributeOptionAdmin)
admin.site.register(Product, ProductAdmin)
admin.site.register(PatchAuditLog, PatchAuditLogAdmin)

__all__ = [
    "CategoryAdmin",
    "CategoryForm",
    "ProductClassAdmin",
    "ProductAttributeAdmin",
    "ProductAttributeValueAdmin",
    "AttributeOptionGroupAdmin",
    "AttributeOptionAdmin",
    "ProductAdmin",
    "ProductForm",
    "PatchAuditLogAdmin",
]
