from django.contrib import admin
from oscar.core.loading import get_model

from .mixins import JazzminTranslatableAdmin

AttributeOptionGroup = get_model("catalogue", "AttributeOptionGroup")
AttributeOption = get_model("catalogue", "AttributeOption")


class AttributeOptionInline(admin.TabularInline):
    """Inline for attribute options."""

    model = AttributeOption
    extra = 3


@admin.register(AttributeOptionGroup)
class AttributeOptionGroupAdmin(JazzminTranslatableAdmin):
    """AttributeOptionGroup admin with Unfold UI and translation toggle."""

    list_display = ["name", "option_count"]
    search_fields = ["name"]
    inlines = [AttributeOptionInline]

    translatable_fields = ["name"]
    exclude = ["translations"]

    @admin.display(description="Options")
    def option_count(self, obj):
        return obj.options.count()
