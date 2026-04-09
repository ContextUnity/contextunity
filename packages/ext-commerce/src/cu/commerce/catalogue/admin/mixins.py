from django.contrib import admin

from cu.commerce.core.translations_admin import TranslatableModelAdmin


class JazzminTranslatableAdmin(TranslatableModelAdmin, admin.ModelAdmin):
    """Combined ModelAdmin with Jazzmin UI and translation support.

    Inherits:
    - TranslatableAdminMixin for inline translation toggles (first for MRO)
    - admin.ModelAdmin (Django) for Jazzmin styling
    """

    pass
