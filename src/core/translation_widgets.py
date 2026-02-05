"""Translation widgets for Wagtail admin.

Provides TranslatedCharFieldWidget and TranslatedTextFieldWidget that render
a field with a language toggle button (🇺🇦/🇬🇧) for switching between
primary and additional languages.

The widgets work with the translations JSONField to store/retrieve
translated values.
"""

from django import forms
from django.utils.safestring import mark_safe


class TranslatedCharWidget(forms.TextInput):
    """TextInput with language toggle button.
    
    Renders:
    - Text input for the field value
    - Flag button to toggle between languages
    - Hidden data for storing translations
    
    JavaScript (wagtail_translation_toggle.js) handles the toggle behavior.
    """
    
    template_name = 'widgets/translated_char.html'
    
    def __init__(self, field_name='', *args, **kwargs):
        self.field_name = field_name
        super().__init__(*args, **kwargs)
    
    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        
        # Add translation attributes for JS
        attrs = context['widget']['attrs']
        attrs['data-translatable'] = 'true'
        attrs['data-field-name'] = self.field_name or name
        attrs['class'] = f"{attrs.get('class', '')} translatable-field".strip()
        
        context['widget']['attrs'] = attrs
        return context


class TranslatedTextWidget(forms.Textarea):
    """Textarea with language toggle button."""
    
    template_name = 'widgets/translated_text.html'
    
    def __init__(self, field_name='', *args, **kwargs):
        self.field_name = field_name
        super().__init__(*args, **kwargs)
    
    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        
        attrs = context['widget']['attrs']
        attrs['data-translatable'] = 'true'
        attrs['data-field-name'] = self.field_name or name
        attrs['class'] = f"{attrs.get('class', '')} translatable-field".strip()
        attrs['rows'] = attrs.get('rows', 6)
        
        context['widget']['attrs'] = attrs
        return context
