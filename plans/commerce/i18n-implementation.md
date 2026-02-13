# i18n Implementation (Wagtail + Oscar)

> Status: ✅ Core done (TranslationMixin, TranslatableModelAdmin, TranslationPanel)

## Architecture

```
TranslationMixin (src.core.translations)
├── Oscar Models (TranslatableModelAdmin)
├── Wagtail Snippets (TranslationPanel)
└── Wagtail Pages (TranslationPanel)
```

## Policy

- **EN canonical** — primary field is ALWAYS English
- **translations JSONField** — stores `{"uk": {"name": "...", "slug": "..."}}`
- **Auto-slug** — `transliterate` library for UK→Latin
- **Toggle UI** — 🇬🇧/📝 button switches between EN and original

## Target Models

| Model | Status | Translatable Fields |
|-------|--------|---------------------|
| ProductClass | ✅ | name |
| ProductAttribute | ✅ | name |
| AttributeOption | ✅ | option |
| Brand | ✅ | name, description |
| Technology | ✅ | name, description |
| TechnologyCategory | ✅ | name, description |
| Product | ⚠️ Planned | title, description |
| Category | ⚠️ Planned | name, description |

## API

```python
obj.get_name('uk')                      # Returns UK if exists, else EN
obj.set_translation('name', 'Назва', lang='uk')  # Auto-generates slug
obj.has_translation('name', lang='uk')
```

## Files

| File | Purpose |
|------|---------|
| `src/core/translations.py` | TranslationMixin |
| `src/core/translations_admin.py` | Django Admin TranslatableModelAdmin |
| `src/core/wagtail_panels.py` | Wagtail TranslationPanel |
| `src/core/static/admin/js/inline_translation.js` | Django Admin toggle |
| `src/core/static/admin/js/wagtail_translation_toggle.js` | Wagtail toggle |
| `src/core/static/admin/css/inline_translation.css` | Toggle styles |

## Migrations

- `catalogue.0035_jsonfield_translations`
- `src_wiki.0002_jsonfield_translations`
- `src_core.0001_language_settings`

## Dependencies

```toml
django-countries = "^8.2"
transliterate = "^1.10"
```
