"""Django Admin registration for core models.

Registers LanguageSettings in Django Admin so it's accessible
alongside Wagtail Settings. Both interfaces edit the same DB record.
"""

from django.contrib import admin

from .models import LanguageSettings


@admin.register(LanguageSettings)
class LanguageSettingsAdmin(admin.ModelAdmin):
    """LanguageSettings accessible in Django/Oscar admin.

    Same model as Wagtail Settings → Language Settings.
    Changes here are immediately reflected everywhere.
    """

    list_display = ("site", "primary_language", "additional_languages_display")
    list_editable = ("primary_language",)
    readonly_fields = ("site",)

    fieldsets = (
        (
            None,
            {
                "fields": ("site", "primary_language"),
            },
        ),
        (
            "Additional Languages",
            {
                "fields": (
                    "lang_en",
                    "lang_de",
                    "lang_fr",
                    "lang_pl",
                    "lang_es",
                    "lang_it",
                ),
                "description": "Enable additional languages for content translation.",
            },
        ),
    )

    def additional_languages_display(self, obj):
        return ", ".join(obj.additional_languages) or "—"

    additional_languages_display.short_description = "Additional Languages"

    def has_add_permission(self, request):
        # Only one per site — use Wagtail to create, here to view/edit
        return not LanguageSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False
