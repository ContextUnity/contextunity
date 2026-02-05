"""Wagtail Panels with translation toggle support.

Provides TranslationPanel - a FieldPanel that renders fields with
a language toggle button (🇺🇦/🇬🇧) for switching between languages.

Usage:
    from src.core.wagtail_panels import TranslationPanel
    
    panels = [
        TranslationPanel("name"),      # CharField with toggle
        TranslationPanel("description", widget_type="textarea"),  # Textarea
    ]
    
The toggle button allows switching between primary language (from LanguageSettings)
and additional languages. Values are stored in the `translations` JSONField.
"""

from wagtail.admin.panels import FieldPanel

from .translation_widgets import TranslatedCharWidget, TranslatedTextWidget


class TranslationPanel(FieldPanel):
    """Wagtail Panel with inline translation toggle.
    
    Adds a flag button (🇺🇦/🇬🇧) next to the field that allows switching
    between primary and additional languages.
    
    The toggle saves/loads values from the translations JSONField.
    
    Args:
        field_name: Name of the field to render
        widget_type: "input" (default) or "textarea"
    """
    
    def __init__(self, field_name, widget_type="input", **kwargs):
        self._field_name = field_name
        self._widget_type = widget_type
        
        # Remove widget from kwargs to avoid conflict
        kwargs.pop('widget', None)
        
        # Choose widget based on type
        if widget_type == "textarea":
            widget = TranslatedTextWidget(field_name=field_name)
        else:
            widget = TranslatedCharWidget(field_name=field_name)
        
        super().__init__(field_name, widget=widget, **kwargs)
    
    def clone_kwargs(self):
        kwargs = super().clone_kwargs()
        # Remove parent's widget, we'll recreate it
        kwargs.pop('widget', None)
        kwargs['widget_type'] = self._widget_type
        return kwargs
