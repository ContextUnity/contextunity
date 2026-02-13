# ContextCommerce

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE.md)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![Django](https://img.shields.io/badge/framework-Django-green.svg)](https://www.djangoproject.com/)

> ⚠️ **Early Version**: API may change. Documentation is actively being developed.

## What is ContextCommerce?

ContextCommerce is a **project-agnostic PIM & e-commerce platform** built on Django + Oscar + Wagtail. It provides the domain layer for product catalog management, supplier harvesting, and AI-powered enrichment.

**Key principle:** ContextCommerce is the **engine** — it knows nothing about specific suppliers or shops. Project-specific configuration (suppliers, credentials, connectors) lives in a separate **project directory** (e.g. `projects/traverse/`).

### Architecture

```
contextcommerce/              ← Platform (agnostic)
├── config/                   ← Django settings, URLs
├── src/
│   ├── catalogue/            ← Oscar Product models + PatchAuditLog
│   ├── harvester/            ← DealerProduct, ImportRaw, matching
│   ├── wiki/                 ← Wagtail snippets: Brand, Technology
│   ├── api/                  ← AI Enrich, AI Panel endpoints
│   ├── core/                 ← TranslationMixin, LanguageSettings, middleware
│   ├── search/               ← PostgreSQL FTS (replaces Haystack)
│   └── pim/                  ← PIM Frontend (AG Grid + HTMX)
├── templates/                ← Admin templates (matching, AI sidebar)
├── manage.py
└── .env → project/.env       ← Symlink to project's .env

projects/traverse/            ← Project instance (Traverse-specific)
├── .env                      ← Single source of truth for all env vars
├── .mise.toml                ← All commands (commerce, harvest, sync...)
├── harvester/                ← Supplier configs, fetchers, transformers
├── connectors/               ← Horoshop API connector
└── scripts/                  ← Sync scripts
```

### How .env works

The `.env` file lives in the **project directory** (e.g. `projects/traverse/.env`). ContextCommerce has a symlink `.env → project/.env`, so Django `settings.py` reads it transparently. All credentials, DB URLs, and project-specific config are in one place.

## Key Features

- **�️ PIM Hub** — Django Admin (Jazzmin) as primary interface with cross-links to Wagtail and Oscar
- **🌾 Harvester** — Ingest product feeds from multiple suppliers with pluggable fetchers/transformers
- **🔗 Product Matching** — Dashboard for linking DealerProduct → Oscar Product (HTMX, keyboard shortcuts)
- **🤖 AI Copilot** — Sidebar panel on Product edit with quick actions and SSE streaming chat
- **🌐 i18n** — Configurable primary language via LanguageSettings, TranslationMixin with JSONField for multi-language support
- **📊 Oscar E-commerce** — Full checkout flow via Django Oscar
- **📝 Wiki** — Wagtail snippets for Brands and Technologies with rich content pages

## Getting Started

ContextCommerce is designed to be used **from a project directory**, not standalone.

### For Traverse project:

```bash
cd projects/traverse

# Start infrastructure
mise run dev

# Run migrations
mise run migrate

# Start Django server
mise run commerce

# Create superuser
cd ../../contextcommerce && uv run python manage.py createsuperuser
```

### Standalone development (without a project):

```bash
cd contextcommerce
cp .env.example .env   # Edit with your values
uv sync
uv run python manage.py migrate
uv run python manage.py runserver
```

## Admin Interfaces

| URL | Interface | Purpose |
|-----|-----------|---------|
| `/django-admin/` | **Django Admin (Jazzmin)** | PIM Hub: Products, Categories, Harvester, Language Settings |
| `/admin/` | **Wagtail Admin** | Wiki content: Brands, Technologies, Pages, Language Settings |
| `/dashboard/` | **Oscar Dashboard** | Orders, Partners, Reports, Vouchers |
| `/django-admin/harvester/dealerproduct/matching/` | **Matching Dashboard** | Link DealerProducts to Oscar Products |

## Project Structure

```
config/                      # Django project config
├── settings.py              # All settings (reads .env)
├── urls.py                  # URL routing
└── wsgi.py / asgi.py

src/
├── catalogue/               # Oscar product models (forked)
│   ├── models.py            # Product, Category, PatchAuditLog
│   ├── admin.py             # ProductAdmin + AI sidebar + PatchAuditLogAdmin
│   └── middleware.py         # Product URL redirects
├── harvester/               # Supplier data management
│   ├── models.py            # Dealer, DealerProduct, ImportRaw, Brand, etc.
│   ├── admin.py             # DealerProductAdmin + Matching Dashboard
│   └── signals.py           # Brain sync on save
├── wiki/                    # Wagtail content
│   ├── models.py            # Brand, Technology snippets + wiki Pages
│   └── wagtail_hooks.py     # Admin customization
├── api/                     # REST endpoints
│   ├── views/ai_enrich.py   # HTMX AI Enrich button
│   └── views/ai_panel.py    # AI Copilot sidebar (SSE + chat)
├── core/                    # Shared utilities
│   ├── models.py            # LanguageSettings (Wagtail BaseSiteSetting)
│   ├── admin.py             # LanguageSettings in Django Admin
│   ├── translations.py      # TranslationMixin, get_primary_language()
│   └── translations_admin.py # Admin translation toggles
├── search/                  # PostgreSQL FTS
└── pim/                     # PIM Frontend (AG Grid + HTMX)

templates/
├── admin/catalogue/product/change_form.html  # AI Copilot sidebar
└── admin/harvester/matching/index.html       # Matching dashboard
```

## ContextUnity Ecosystem

| Service | Role |
|---------|------|
| **ContextCore** | Shared types and gRPC contracts |
| **ContextBrain** | Semantic knowledge store |
| **ContextRouter** | AI agent orchestration (Gardener, Matcher, Mutator) |
| **ContextWorker** | Background task execution (Temporal) |

## License

This project is licensed under the terms specified in [LICENSE.md](LICENSE.md).
