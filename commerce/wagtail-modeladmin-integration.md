# Category Import & Admin Integration

> Оновлено: 2026-02-08

## Category Import (EN Canonical)

### Status
- [x] Extract categories from `pages/export` API (144 categories, 116 with EN)
- [x] Create `import_categories_v2.py` with EN canonical + UK translations
- [ ] Delete current categories and reimport
- [ ] Verify treebeard hierarchy and i18n toggle

### Strategy
- EN name as `name` field (canonical), EN slug
- UK name/slug in `translations.uk` JSONField
- Fallback: transliteration for 28 categories without EN in API

### Files
| File | Purpose |
|------|---------|
| `projects/traverse/scripts/import_categories_v2.py` | Import script |
| `projects/traverse/scripts/horoshop_pages_export.json` | Raw API data |

---

## Admin Architecture Decision

**Decision: Do NOT use wagtail-modeladmin** (deprecated in Wagtail 5+).

**Current approach:**
- **Oscar models** → Django Admin + `TranslatableModelAdmin` (Unfold theme)
- **Wiki models** → Wagtail Snippets
- **Wiki pages** → Wagtail Page editor

**Future:** Unified PIM admin (see `admin-copilot-interface.md`)
