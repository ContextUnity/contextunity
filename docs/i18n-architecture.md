# i18n Architecture — ContextCommerce

## Overview

ContextCommerce uses a **JSONField-based translation system** that is
language-agnostic. The primary (canonical) language is configurable
via **LanguageSettings**, accessible from both admin interfaces:

| Interface | Path |
|-----------|------|
| **Wagtail Admin** | Settings → Language Settings (`/admin/settings/src_core/languagesettings/`) |
| **Django Admin** | Core Utilities → Language Settings (`/django-admin/src_core/languagesettings/`) |

> Both interfaces edit the **same DB record** (`BaseSiteSetting`).
> Changes in either admin are reflected everywhere immediately.

## Language Configuration

### Where to Change

```
Wagtail CMS Admin → Settings → Language Settings
  └─ Primary Language: "uk" (Ukrainian)
  └─ Additional Languages: ☑ English, ☐ Deutsch, ...

OR

Django Admin (Jazzmin) → Core Utilities → Language Settings
  └─ Same fields, same DB record
  └─ Site field is read-only (created via Wagtail)
```

### Settings Chain

```
LanguageSettings.primary_language = "uk"   ← DB (shared by Wagtail + Django Admin)
         ↓
get_primary_language() → "uk"              ← cached, src/core/translations.py
         ↓
TranslationMixin uses this to decide       ← which field is canonical
         ↓
PIM / Editor UI / MCP tools                ← all use get_primary_language()
```

### Code — How to Get the Primary Language

```python
# ✅ CORRECT — use the centralized function
from src.core.translations import get_primary_language
lang = get_primary_language()  # → "uk"

# ✅ CORRECT — resolve once, use throughout a view/function
primary_lang = get_primary_language()
title = obj.get_translated("title", primary_lang)
seo = extra_attrs.get("seo", {}).get(primary_lang, {})

# ❌ WRONG — hardcoded language
lang = "uk"

# ❌ WRONG — default parameter at module level (stale value)
def my_func(lang="uk"):  # Don't do this
```

### Files Using `get_primary_language()`

| File | Usage |
|------|-------|
| `src/pim/views/products.py` | SEO read/write, translation save |
| `src/editor_ui/views/products.py` | SEO read/write, translation save |
| `src/mcp/tools/enrichment.py` | Default language for AI enrichment |
| `src/core/middleware.py` | Admin interface language |

## TranslationMixin

All translatable models inherit from `TranslationMixin` and add a
`translations` JSONField:

```python
class MyModel(TranslationMixin, models.Model):
    name = models.CharField(max_length=255)        # canonical value (primary lang)
    translations = models.JSONField(default=dict)   # {"en": {"name": "..."}, ...}
```

### Reading Translations

```python
obj.get_translated("name")       # canonical (primary language)
obj.get_translated("name", "en") # English, fallback to canonical
```

### Writing Translations

```python
obj.set_translation("en", "name", "English Name")  # stores in JSONField
obj.set_translation("uk", "name", "Назва")          # writes to main field
```

## Catalogue Models with Translations

| Model | Canonical Field(s) | What's Translated |
|-------|-------------------|-------------------|
| `Product` | `title`, `description`, `slug` | Title, description, slug per lang |
| `Category` | `name`, `slug` | Category name per lang |
| `ProductClass` | `name` | Product type name per lang |
| `ProductAttribute` | `name` | Attribute label per lang |
| `ProductAttributeValue` | `value_text` | Attribute value per lang |
| `AttributeOption` | `option` | Option label per lang |
| `AttributeOptionGroup` | `name` | Group name per lang |

## ProductAttribute — Source Keys & Mapping

Every `ProductAttribute` has a `source_keys` JSONField that maps external
system identifiers to this Oscar attribute:

```python
class ProductAttribute:
    source_keys = JSONField(default=dict)
    # {"horoshop": "brend", "prom": "brand_name"}
    
    needs_review = BooleanField(default=False)
    # True for auto-generated attributes that haven't been manually verified
```

### Current State (as of 2026-02-09)

| Metric | Count |
|--------|-------|
| Total attributes | 152 |
| With `source_keys` | **152 (100%)** |
| Needs review | 0 |
| Legacy Cyrillic-coded | **0 (all cleaned up)** |

### How Source Keys are Used

During attribute sync (`sync_product_attributes`), the resolution order is:

1. **DB source_keys index** — lookup `source_keys__horoshop` across all attrs
2. **Python HOROSHOP_ATTR_MAP** — hardcoded mapping fallback
3. **Auto-generate** from camelCase → `needs_review=True`

Auto-generated attributes get `needs_review=True` and appear in the
MCP `get_catalog_stats` output under `attributes.needs_review`.

### Legacy Cleanup (completed 2026-02-09)

The following cleanup was performed:
- **122 old Cyrillic-coded attributes** (e.g. `бренд`, `країна_бренду`) → deleted
- **3 duplicate `weight_g` attributes** (no `source_keys`) → deleted  
- **17,854 ProductAttributeValues** re-mapped to new attributes with proper codes
- All 152 remaining attributes have `source_keys` populated

## Horoshop Language Mapping

Horoshop API uses non-standard language codes:

| Horoshop key | ISO 639-1 | Language |
|-------------|-----------|----------|
| `ua` | `uk` | Ukrainian |
| `en` | `en` | English |

This mapping is defined in `HOROSHOP_LANG_MAP` in `sync_products.py`.
The sync function uses `get_primary_language()` to determine which
Horoshop value becomes canonical, and stores all other languages
in the `translations` JSONField.

## MCP Integration

The MCP `get_product` tool returns attribute translations in the
`attributes_i18n` field:

```json
{
  "attributes_i18n": {
    "Бренд": {
      "en": { "name": "Brand", "value": "Icebreaker" }
    }
  }
}
```

The `get_catalog_stats` tool includes attribute health metrics:

```json
{
  "attributes": {
    "total": 152,
    "needs_review": 0,
    "with_source_keys": 152
  }
}
```

The `enrich_product_description` tool defaults to the primary language
via `get_primary_language()` when no language is specified.

## PIM Interface

The PIM product detail modal supports a language toggle (UK/EN buttons)
in the header. When switched:

- Attribute **names** show `av.translations[lang].name` (fallback to canonical)
- Attribute **values** show `av.translations[lang].value` (fallback to canonical)
- Product **title** switches to translated version

This is implemented via Alpine.js reactive state in `_tab_attrs.html`.

## Django Admin Integration

`LanguageSettings` is registered in both admin interfaces:

### Wagtail (`@register_setting`)
- Accessible via sidebar: Settings → Language Settings
- Full edit form with panels

### Django Admin (`src/core/admin.py`)
- Accessible via sidebar: Core Utilities → Language Settings
- Field `site` is read-only (prevents editing the FK)
- Cannot add/delete records (only one per site)
- Jazzmin icon: `fas fa-globe`

```python
# src/core/admin.py
@admin.register(LanguageSettings)
class LanguageSettingsAdmin(admin.ModelAdmin):
    list_display = ('site', 'primary_language', 'additional_languages_display')
    readonly_fields = ('site',)
    # ...
```
