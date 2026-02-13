---
description: How to implement i18n translation toggles across Wagtail and Oscar admin
---

# Implementing Translation Toggles (Wagtail + Oscar)

## Overview
Add 🇬🇧/📝 toggle buttons next to translatable fields in admin interfaces.
- **Canonical**: Primary language in primary field (name, description)
- **Translations**: Stored in `translations` JSONField per language
- Primary language is dynamic: use `get_primary_language()`, never hardcode `"uk"`

> **Full reference:** See `docs/i18n-architecture.md` for complete i18n details,
> including LanguageSettings, source_keys, and attribute mapping.

## Prerequisites
1. Model must use `TranslationMixin` from `src.core.translations`
2. Model must have `translations = JSONField(default=dict)`

---

## Part 1: Wagtail Snippets (Brand, Technology)

### Step 1: Create TranslationPanel widget

```bash
# Create the wagtail panels module
touch src/core/wagtail_panels.py
```

Create `src/core/wagtail_panels.py`:
```python
from wagtail.admin.panels import FieldPanel

class TranslationPanel(FieldPanel):
    """Wagtail Panel with inline translation toggle (🇬🇧/📝)."""
    
    def __init__(self, field_name, *args, **kwargs):
        self.is_translatable = True
        super().__init__(field_name, *args, **kwargs)
    
    class BoundPanel(FieldPanel.BoundPanel):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            # Add CSS class for JS targeting
            if hasattr(self, 'field') and self.field:
                self.field.widget.attrs['class'] = \
                    self.field.widget.attrs.get('class', '') + ' translatable-field'
```

### Step 2: Create Wagtail JS

Create `src/core/static/admin/js/wagtail_translation_toggle.js`:
```javascript
// Wagtail-specific translation toggle
// Finds .translatable-field inputs and adds 🇬🇧/📝 button
// Uses same logic as inline_translation.js
```

### Step 3: Register JS in Wagtail hooks

Update `src/wiki/wagtail_hooks.py`:
```python
from wagtail import hooks
from django.templatetags.static import static
from django.utils.html import format_html

@hooks.register('insert_global_admin_css')
def global_admin_css():
    return format_html(
        '<link rel="stylesheet" href="{}">',
        static('admin/css/inline_translation.css')
    )

@hooks.register('insert_global_admin_js')
def global_admin_js():
    return format_html(
        '<script src="{}"></script>',
        static('admin/js/wagtail_translation_toggle.js')
    )
```

### Step 4: Update snippet panels

Update `src/wiki/models/snippets.py`:
```python
from src.core.wagtail_panels import TranslationPanel

class Brand(...):
    panels = [
        MultiFieldPanel([
            TranslationPanel("name"),
            FieldPanel("slug"),
            ...
        ], heading=_("Identity")),
        MultiFieldPanel([
            TranslationPanel("description"),
        ], heading=_("Content")),
    ]
```

---

## Part 2: Oscar Admin (Product, Category)

### Already implemented via `TranslatableModelAdmin`

Update `src/catalogue/admin.py`:
```python
from src.core.translations_admin import TranslatableModelAdmin

@admin.register(Category)
class CategoryAdmin(TranslatableModelAdmin):
    translatable_fields = ['name', 'description']
    exclude = ['translations']  # Managed by toggle

@admin.register(Product)
class ProductAdmin(TranslatableModelAdmin):
    translatable_fields = ['title', 'description']
    exclude = ['translations']
```

---

## Part 3: Wagtail Pages (BrandPage, TechnologyPage)

Pages work differently — they use `content_panels`:

```python
class BrandPage(Page):
    intro = TextField(...)
    content = RichTextField(...)
    translations = JSONField(default=dict)
    
    content_panels = Page.content_panels + [
        TranslationPanel('intro'),
        TranslationPanel('content'),
        FieldPanel('translations', classname='hidden'),
    ]
```

---

## Testing

1. Start dev server: `mise run serve`
2. Go to Wagtail admin: http://127.0.0.1:8000/admin/
3. Edit a Brand snippet
4. Check for 🇬🇧 button next to Name field
5. Click toggle, enter original name
6. Save and verify `translations` JSON updated

---

## Files to Create/Modify

| File | Action |
|------|--------|
| `src/core/wagtail_panels.py` | Create |
| `src/core/static/admin/js/wagtail_translation_toggle.js` | Create |
| `src/wiki/wagtail_hooks.py` | Modify (add hooks) |
| `src/wiki/models/snippets.py` | Modify (use TranslationPanel) |
| `src/wiki/models/pages.py` | Modify (use TranslationPanel) |
| `src/catalogue/admin.py` | Modify (use TranslatableModelAdmin) |
