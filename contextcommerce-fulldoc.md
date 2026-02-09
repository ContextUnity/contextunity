# ContextCommerce — Technical Reference

**Project-agnostic PIM & e-commerce platform**

> Last updated: February 2026

---

## Architecture

ContextCommerce is the **engine** — a Django project with Oscar, Wagtail, and a harvester system. It is project-agnostic: all project-specific config (suppliers, credentials, connectors) lives in a separate project directory.

```
contextcommerce/                    ← Platform (agnostic)
├── config/settings.py              ← Django settings (reads .env)
├── config/urls.py                  ← URL routing
├── manage.py                       ← Django entry point
├── .env → project/.env             ← Symlink to active project
├── src/
│   ├── catalogue/                  ← Oscar Product (forked)
│   ├── harvester/                  ← DealerProduct, matching, import pipeline
│   ├── wiki/                       ← Wagtail: Brand, Technology snippets
│   ├── api/                        ← AI Enrich + AI Copilot endpoints
│   ├── core/                       ← TranslationMixin, LanguageSettings, middleware
│   ├── search/                     ← PostgreSQL FTS
│   └── editor_ui/                  ← PIM Frontend (AG Grid + HTMX)
└── templates/                      ← Admin overrides (matching, AI sidebar)

projects/traverse/                  ← Project instance
├── .env                            ← Single source of truth for env vars
├── .mise.toml                      ← All commands
├── harvester/config/suppliers/     ← Supplier TOML configs
├── harvester/fetchers/             ← Custom fetchers
├── harvester/transformers/         ← Custom transformers
├── connectors/                     ← Horoshop API connector
└── scripts/                        ← Sync & import scripts
```

### .env Strategy

`.env` lives in the project directory. ContextCommerce has a **symlink** `.env → project/.env`. Django `settings.py` reads it via `django-environ`. Mise also loads it via `_.file` directive. Result: one `.env`, works from both directories.

---

## Data Models

### catalogue (Oscar forked)

**Product** — master product record (Oscar `AbstractProduct` + extensions):
- `brand` → FK to `wiki.Brand`
- `technologies` → M2M to `wiki.Technology`
- `translations` → JSONField `{"en": {...}, "de": {...}}`
- `extra_attrs` → JSONField (AI enrichment data, SEO, etc.)
- `embedding_id`, `brain_unit_id` — Brain integration

**Category** — Oscar `AbstractCategory` (treebeard MP_Node) + `TranslationMixin`

**PatchAuditLog** — audit trail for AI/manual patches:
- `product`, `user`, `patch_type`, `field_name`, `old_value`, `new_value`
- `confidence`, `sources` (JSON), `applied_by` (user/auto/ai)

### harvester

**Dealer** — supplier identity (`name`, `code`, `config` JSON)

**DealerProduct** — raw product from supplier:
- `dealer`, `sku`, `name`, `category`, `url`
- `canonical_product` → FK to Oscar Product
- `matching_status` — pending/matched/manual/skipped/new_product/conflict
- `matching_confidence`, `matching_notes`
- `brand` → FK to `harvester.Brand`, `wiki_brand` → FK to `wiki.Brand`
- `metadata`, `enrichment` — JSONFields

**ImportRaw** — import audit record per file/source
**ImportPayload** — content-deduplicated raw payloads

### wiki (Wagtail snippets)

**Brand** — `name`, `country`, `logo`, `description`, translations
**Technology** — `name`, `description`, `icon`, translations

---

## Admin Interfaces

| URL | Interface | Purpose |
|-----|-----------|---------|
| `/django-admin/` | Django Admin (Jazzmin) | PIM Hub: Products, Categories, Harvester, Language Settings |
| `/admin/` | Wagtail Admin | Wiki: Brands, Technologies, Pages, Language Settings |
| `/dashboard/` | Oscar Dashboard | Orders, Partners, Reports |

### PIM Admin Features (implemented)

**Cross-admin navigation:** Jazzmin sidebar + top menu + user menu link to Wagtail and Oscar.

**Product edit page:**
- `brand_with_link` — clickable link to Wagtail Brand snippet
- `tech_links` — clickable links to Wagtail Technology snippets
- `dealer_products_link` — link to filtered DealerProducts
- AI Copilot sidebar (toggle button on right edge)

**Matching Dashboard** (`/django-admin/harvester/dealerproduct/matching/`):
- Filter by dealer, brand, status, text search
- Paginated (50/page), stats bar with match rate
- HTMX inline search for Oscar products per row
- Link and Skip APIs
- Keyboard navigation: J/K navigate, F find, S skip

**AI Copilot Sidebar** (on Product change form):
- Quick actions: Enrich All, Improve Description, Generate SEO, Classify, Translate, Find Matches
- SSE streaming for action responses
- Free-form chat with intent detection
- OOB field updates (highlight changed fields)
- Enrichment status display

**PatchAuditLog Admin** — read-only audit log with date hierarchy and filters.

---

## API Endpoints

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/ai/enrich-product/<pk>/` | POST | HTMX AI Enrich button (OOB swaps) |
| `/api/ai/product-panel/<pk>/` | GET | Enrichment status HTML fragment |
| `/api/ai/product-chat/<pk>/` | GET | SSE stream for quick actions |
| `/api/ai/product-chat/<pk>/` | POST | Chat message handler |

---

## i18n Strategy

- Primary language: configurable via **LanguageSettings** (default: Ukrainian)
- Accessed dynamically: `get_primary_language()` — never hardcode `"uk"`
- Primary language stored in main fields: `name`, `title`, `description`
- Other languages: `translations` JSONField `{"en": {"name": "...", "description": "..."}, "de": {...}}`
- `TranslationMixin` provides `get_translated(field, lang)` with fallback
- Admin: translation toggle buttons (🇬🇧/📝) per field
- Wagtail: `wagtail-localize` with DeepL machine translation
- LanguageSettings accessible from **both** Django Admin and Wagtail Admin (same DB record)
- See `docs/i18n-architecture.md` for full details

---

## Brain Integration

- `DealerProduct.post_save` signal queues sync to ContextBrain via Temporal
- `BRAIN_CLIENT_MODE=db` for direct DB access (default dev), `grpc` for production
- Products support pgvector embeddings for semantic search

---

## Running

All commands from project directory (e.g. `projects/traverse/`):

```bash
mise run commerce          # Django server on 0.0.0.0:8000
mise run migrate           # Run migrations
mise run makemigrations    # Create migrations
mise run harvest           # Run all suppliers
mise run harvest:supplier abris  # Run specific supplier
```

---

## Key Files

| File | Purpose |
|------|---------|
| `config/settings.py` | Django settings (reads .env via symlink) |
| `config/urls.py` | URL routing (django-admin, wagtail, oscar, api) |
| `src/catalogue/models.py` | Product, Category, PatchAuditLog |
| `src/catalogue/admin.py` | ProductAdmin, PatchAuditLogAdmin |
| `src/harvester/models.py` | Dealer, DealerProduct, ImportRaw, Brand |
| `src/harvester/admin.py` | DealerProductAdmin + Matching Dashboard |
| `src/wiki/models.py` | Brand, Technology snippets |
| `src/api/views/ai_enrich.py` | HTMX AI Enrich endpoint |
| `src/api/views/ai_panel.py` | AI Copilot sidebar endpoints |
| `src/core/models.py` | LanguageSettings (Wagtail BaseSiteSetting) |
| `src/core/admin.py` | LanguageSettings in Django Admin |
| `src/core/translations.py` | TranslationMixin, get_primary_language() |
| `src/pim/views/products.py` | PIM product detail + save (uses get_primary_language) |
| `src/editor_ui/views/products.py` | Editor UI product detail + save |
| `src/mcp/tools/enrichment.py` | MCP enrichment tool (dynamic language) |
| `templates/admin/harvester/matching/index.html` | Matching dashboard UI |
| `templates/admin/catalogue/product/change_form.html` | AI sidebar UI |