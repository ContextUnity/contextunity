"""Inline translation admin utilities for ContextCommerce.

Simple inline language toggle per field:
- Flag button next to name/description fields
- Clicking toggles translation for THAT field only
- No separate translations block needed
"""

from django import forms
from django.contrib import admin


class InlineTranslationWidget(forms.TextInput):
    """Text input with inline language toggle button.
    
    Shows a flag button that toggles between canonical and translations.
    Translations stored in model.translations JSONField.
    """
    
    template_name = 'admin/widgets/inline_translation.html'
    
    def __init__(self, field_name: str = 'name', languages: list = None, attrs=None):
        """
        Args:
            field_name: The field this widget is for (name, description, etc.)
            languages: List of language codes for toggle, e.g. ['uk']
        """
        super().__init__(attrs)
        self.field_name = field_name
        self.languages = languages or ['uk']


class InlineTranslationTextarea(forms.Textarea):
    """Textarea with inline language toggle button."""
    
    template_name = 'admin/widgets/inline_translation_textarea.html'
    
    def __init__(self, field_name: str = 'description', languages: list = None, attrs=None):
        attrs = attrs or {}
        attrs.setdefault('rows', 4)
        super().__init__(attrs)
        self.field_name = field_name
        self.languages = languages or ['uk']


class TranslatableAdminMixin:
    """Mixin that adds inline translation toggles to specified fields.
    
    Usage:
        class BrandAdmin(TranslatableAdminMixin, admin.ModelAdmin):
            translatable_fields = ['name', 'description']
    
    For each translatable field, a flag button appears that toggles
    between the canonical value and translations.
    Languages are loaded dynamically from LanguageSettings.
    """
    
    translatable_fields = []  # Override in subclass
    change_form_template = 'admin/translatable_change_form.html'
    
    class Media:
        js = ('admin/js/inline_translation.js',)
        css = {
            'all': ('admin/css/inline_translation.css',)
        }
    
    def changeform_view(self, request, object_id=None, form_url='', extra_context=None):
        import json
        from src.core.models import LanguageSettings
        
        extra_context = extra_context or {}
        
        # Get available languages from settings
        available_languages = LanguageSettings.get_available_languages()
        extra_context['available_languages'] = json.dumps(available_languages)
        
        if object_id:
            obj = self.get_object(request, object_id)
            if obj and hasattr(obj, 'translations'):
                extra_context['translations_json'] = json.dumps(obj.translations or {})
                extra_context['translatable_fields'] = json.dumps(self.translatable_fields)
        else:
            extra_context['translations_json'] = '{}'
            extra_context['translatable_fields'] = json.dumps(self.translatable_fields)
        
        return super().changeform_view(request, object_id, form_url, extra_context)


# Alias for backward compatibility
TranslatableModelAdmin = TranslatableAdminMixin
