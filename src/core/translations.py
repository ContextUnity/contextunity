"""Translation utilities for JSONField-based i18n.

This module provides a unified translation approach for all models
in ContextCommerce (Oscar catalogue, Wagtail wiki, etc.).

Strategy:
- Primary field (e.g. `name`, `slug`) = English (canonical)
- `translations` JSONField = {"uk": {"name": "...", "slug": "..."}, ...}

Usage:
    class MyModel(TranslationMixin, models.Model):
        name = models.CharField(max_length=255)
        slug = models.SlugField(max_length=255)
        translations = models.JSONField(default=dict, blank=True)
    
    obj.get_name()       # Returns English (canonical)
    obj.get_name('uk')   # Returns Ukrainian or fallback to English
    obj.get_slug('uk')   # Returns Ukrainian slug or fallback to English
    
To add a new language:
- No migrations needed - just add translations to the JSONField
- Admin/API can set: obj.translations = {"uk": {"name": "Назва", "slug": "nazva"}}
"""

from __future__ import annotations
from typing import Any

from django.utils.text import slugify


def transliterate_uk(text: str) -> str:
    """Transliterate Ukrainian text to Latin characters.
    
    Uses standard Ukrainian transliteration (simplified).
    """
    try:
        from transliterate import translit
        return translit(text, 'uk', reversed=True)
    except Exception:
        return text


def make_slug(text: str, transliterate: bool = False) -> str:
    """Create a URL-safe slug from text.
    
    Args:
        text: Text to slugify
        transliterate: If True, transliterate from Ukrainian first
    """
    if transliterate:
        text = transliterate_uk(text)
    return slugify(text)


class TranslationMixin:
    """Mixin providing translation methods for JSONField translations.
    
    Expects:
        - translations: JSONField with structure {"lang_code": {"field": "value"}}
        - Optional: slug field for English canonical slug
    
    Usage:
        obj.get_translated('name')       # English (canonical)
        obj.get_translated('name', 'uk') # Ukrainian or fallback
        obj.get_name()                   # Shortcut for get_translated('name')
        obj.get_name('uk')               # Shortcut for get_translated('name', 'uk')
        obj.get_slug('uk')               # Get Ukrainian slug
        
    Auto-slug:
        When setting translations, slugs are auto-generated:
        obj.set_translation('uk', 'name', 'Куртка')
        # Auto-creates: translations['uk']['slug'] = 'kurtka'
    """
    
    def get_translated(self, field: str, lang: str | None = None) -> str:
        """Get translated value for field, falling back to English.
        
        Args:
            field: Field name to translate (e.g. 'name', 'description', 'slug')
            lang: Language code (e.g. 'uk', 'de'). None = English canonical.
        
        Returns:
            Translated string or fallback to English field value.
        """
        # None means English (canonical)
        if lang is None:
            return getattr(self, field, '')
        
        translations = getattr(self, 'translations', {}) or {}
        
        if lang in translations:
            translated = translations[lang]
            # Support both simple and nested structures:
            # {"uk": "Назва"} or {"uk": {"name": "Назва", "description": "Опис"}}
            if isinstance(translated, str):
                # Simple format - return for any field (backwards compat)
                return translated
            elif isinstance(translated, dict) and field in translated:
                return translated[field]
        
        # Fallback to English (the main field)
        return getattr(self, field, '')
    
    def get_name(self, lang: str | None = None) -> str:
        """Get translated name, falling back to canonical."""
        return self.get_translated('name', lang)
    
    def get_title(self, lang: str | None = None) -> str:
        """Get translated title (alias for Product), falling back to canonical."""
        return self.get_translated('title', lang)
    
    def get_description(self, lang: str | None = None) -> str:
        """Get translated description, falling back to canonical."""
        return self.get_translated('description', lang)
    
    def get_slug(self, lang: str | None = None) -> str:
        """Get translated slug, falling back to English.
        
        If no translated slug exists but translated name does,
        generates slug from translated name.
        """
        if lang is None:
            return getattr(self, 'slug', '')
        
        translations = getattr(self, 'translations', {}) or {}
        
        if lang in translations:
            translated = translations[lang]
            if isinstance(translated, dict):
                # Return slug if exists
                if 'slug' in translated:
                    return translated['slug']
                # Auto-generate from name if name exists
                if 'name' in translated:
                    return make_slug(translated['name'], transliterate=True)
        
        # Fallback to English slug
        return getattr(self, 'slug', '')
    
    def set_translation(self, lang: str, field: str, value: str, 
                        auto_slug: bool = True) -> None:
        """Set translation for a specific field and language.
        
        Args:
            lang: Language code (e.g. 'uk', 'de')
            field: Field name (e.g. 'name', 'description')
            value: Translated value
            auto_slug: If True and field is 'name', auto-generate slug
        """
        if not hasattr(self, 'translations'):
            return
        
        translations = self.translations or {}
        
        if lang not in translations:
            translations[lang] = {}
        
        if isinstance(translations[lang], str):
            # Convert simple format to nested for multiple fields
            old_value = translations[lang]
            translations[lang] = {'name': old_value}
        
        translations[lang][field] = value
        
        # Auto-generate slug when name is set
        if auto_slug and field == 'name' and hasattr(self, 'slug'):
            translations[lang]['slug'] = make_slug(value, transliterate=True)
        
        self.translations = translations
    
    def get_available_languages(self) -> list[str]:
        """Get list of available translation language codes."""
        translations = getattr(self, 'translations', {}) or {}
        return list(translations.keys())
    
    def update_slugs(self) -> None:
        """Regenerate all slugs from names.
        
        Call this after bulk name updates to ensure slugs are in sync.
        Updates both English slug and all translated slugs.
        """
        # Update English slug from name
        if hasattr(self, 'name') and hasattr(self, 'slug'):
            self.slug = make_slug(self.name)
        
        # Update translated slugs
        translations = getattr(self, 'translations', {}) or {}
        for lang, data in translations.items():
            if isinstance(data, dict) and 'name' in data:
                data['slug'] = make_slug(data['name'], transliterate=True)
        
        if translations:
            self.translations = translations
