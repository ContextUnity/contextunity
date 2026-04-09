from django.contrib import admin
from oscar.core.loading import get_model

from .mixins import JazzminTranslatableAdmin

AttributeOption = get_model("catalogue", "AttributeOption")


@admin.register(AttributeOption)
class AttributeOptionAdmin(JazzminTranslatableAdmin):
    """AttributeOption admin with Unfold UI and translation toggle."""

    list_display = ["option", "group"]
    list_filter = ["group"]
    search_fields = ["option"]
    autocomplete_fields = ["group"]

    translatable_fields = ["option"]
    exclude = ["translations"]
