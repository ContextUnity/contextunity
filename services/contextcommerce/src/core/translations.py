"""Translation utilities for JSONField-based i18n.

This module provides a unified translation approach for all models
in ContextCommerce (Oscar catalogue, Wagtail wiki, etc.).

Strategy (Language-Agnostic):
- Primary field (e.g. `title`, `name`) = Canonical language (from LanguageSettings)
- `translations` JSONField = {"en": {"title": "...", "name": "..."}, "de": {...}}

By default, Ukrainian (uk) is the primary language. This can be changed
in Wagtail Settings > Language Settings.

Usage:
    class MyModel(TranslationMixin, models.Model):
        name = models.CharField(max_length=255)
        slug = models.SlugField(max_length=255)
        translations = models.JSONField(default=dict, blank=True)
    
    obj.get_name()       # Returns canonical (primary language)
    obj.get_name('en')   # Returns English translation or fallback to canonical
    obj.get_slug('en')   # Returns English slug or fallback to canonical
    
To add a new language:
- No migrations needed - just add translations to the JSONField
- Admin/API can set: obj.translations = {"en": {"name": "Name", "slug": "name"}}
"""

from __future__ import annotations

from django.utils.text import slugify


# Cache for primary language to avoid repeated DB queries
_primary_language_cache = None


def get_primary_language() -> str:
    """Get the primary language code from settings.
    
    Returns 'uk' by default, or the value from LanguageSettings.
    """
    global _primary_language_cache
    
    if _primary_language_cache is not None:
        return _primary_language_cache
    
    try:
        from src.core.models import LanguageSettings
        _primary_language_cache = LanguageSettings.get_primary_language()
        return _primary_language_cache
    except Exception:
        return 'uk'


def clear_language_cache():
    """Clear the cached primary language. Call after settings change."""
    global _primary_language_cache
    _primary_language_cache = None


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
    
    Key principle: The primary field (name, title, description) contains
    the CANONICAL value in the PRIMARY language (default: Ukrainian).
    Other languages are stored in the `translations` JSONField.
    
    Expects:
        - translations: JSONField with structure {"lang_code": {"field": "value"}}
        - Optional: slug field for canonical slug
    
    Usage:
        # Get canonical (primary language, e.g., Ukrainian)
        obj.get_translated('name')       # Returns canonical value
        
        # Get English translation (falls back to canonical if not available)
        obj.get_translated('name', 'en')
        
        # Shortcuts
        obj.get_name()                   # Canonical
        obj.get_name('en')               # English or fallback
        obj.get_slug('en')               # English slug or fallback
        
    Setting translations:
        obj.set_translation('en', 'name', 'English Name')
        # Auto-creates: translations['en']['slug'] = 'english-name'
    """
    
    def get_translated(self, field: str, lang: str | None = None) -> str:
        """Get translated value for field, falling back to canonical.
        
        Supports two translation structures:
        1. Lang-first (preferred): {"en": {"title": "...", "slug": "..."}}
        2. Field-first (legacy): {"title": {"en": "...", "uk": "..."}}
        
        Args:
            field: Field name to translate (e.g. 'name', 'description', 'slug')
            lang: Language code (e.g. 'en', 'de'). 
                  None = canonical (primary language).
                  Primary language code also returns canonical.
        
        Returns:
            Translated string or fallback to canonical field value.
        """
        primary = get_primary_language()
        
        # None or primary language = canonical (the main field)
        if lang is None or lang == primary:
            return getattr(self, field, '')
        
        translations = getattr(self, 'translations', {}) or {}
        
        # Try lang-first structure: {"en": {"title": "...", "slug": "..."}}
        if lang in translations:
            translated = translations[lang]
            if isinstance(translated, str):
                # Simple format - return for any field (backwards compat)
                return translated
            elif isinstance(translated, dict) and field in translated:
                return translated[field]
        
        # Try field-first structure: {"title": {"en": "...", "uk": "..."}}
        if field in translations:
            field_data = translations[field]
            if isinstance(field_data, dict) and lang in field_data:
                return field_data[lang]
        
        # Fallback to canonical (the main field)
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
        """Get translated slug, falling back to canonical.
        
        If no translated slug exists but translated name does,
        generates slug from translated name.
        """
        primary = get_primary_language()
        
        if lang is None or lang == primary:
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
                    return make_slug(translated['name'], transliterate=False)
        
        # Fallback to canonical slug
        return getattr(self, 'slug', '')
    
    def set_translation(self, lang: str, field: str, value: str, 
                        auto_slug: bool = True) -> None:
        """Set translation for a specific field and language.
        
        Args:
            lang: Language code (e.g. 'en', 'de')
            field: Field name (e.g. 'name', 'description')
            value: Translated value
            auto_slug: If True and field is 'name', auto-generate slug
        """
        if not hasattr(self, 'translations'):
            return
        
        primary = get_primary_language()
        
        # If setting primary language, update the main field directly
        if lang == primary:
            if hasattr(self, field):
                setattr(self, field, value)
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
            translations[lang]['slug'] = make_slug(value, transliterate=False)
        
        self.translations = translations
    
    def get_available_languages(self) -> list[str]:
        """Get list of available translation language codes."""
        translations = getattr(self, 'translations', {}) or {}
        return list(translations.keys())
    
    def get_canonical_language(self) -> str:
        """Get the canonical (primary) language code."""
        return get_primary_language()
    
    def update_slugs(self) -> None:
        """Regenerate all slugs from names.
        
        Call this after bulk name updates to ensure slugs are in sync.
        Updates both canonical slug and all translated slugs.
        """
        primary = get_primary_language()
        
        # Update canonical slug from name
        if hasattr(self, 'name') and hasattr(self, 'slug'):
            # For Ukrainian, transliterate to Latin
            if primary == 'uk':
                self.slug = make_slug(self.name, transliterate=True)
            else:
                self.slug = make_slug(self.name)
        
        # Update translated slugs
        translations = getattr(self, 'translations', {}) or {}
        for lang, data in translations.items():
            if isinstance(data, dict) and 'name' in data:
                # For non-Latin languages, transliterate
                needs_translit = lang in ('uk', 'bg', 'el')
                data['slug'] = make_slug(data['name'], transliterate=needs_translit)
        
        if translations:
            self.translations = translations
