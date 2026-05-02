---
name: contextunity-commerce-internals
description: Manage contextunity.commerce PIM, harvester, taxonomy, and product matching.
---

# Commerce Operations Skill

Use this skill to manage the PIM (Product Information Management) system, run harvesters, and manage product catalogs.

## Architecture

```
packages/commerce/
├── src/
│   ├── harvester/           # Multi-supplier ingestion
│   │   ├── management/commands/  # Django management commands
│   │   ├── transformers/    # Supplier-specific data transforms
│   │   └── models.py        # Dealer, DealerProduct models
│   ├── catalogue/           # Oscar product catalog
│   ├── config/              # Django settings
│   └── taxonomy/            # Category management
└── manage.py                # Django entry point
```

## Running Commerce

```bash
cd packages/commerce

# Django management
uv run python manage.py migrate
uv run python manage.py runserver

# Run harvester
uv run python manage.py harvester_run <supplier_code>

# Taxonomy sync to Brain
uv run python manage.py taxonomy_sync

# Run tests
uv run --package contextunity.commerce pytest
```

## Common Tasks

### Run Harvester for a Supplier
```bash
uv run python manage.py harvester_run <supplier_code> --full
```

### Check Supplier Status
```sql
SELECT code, name, is_active, last_run FROM harvester_dealer;
```

### Review Enrichment Queue
```sql
SELECT status, count(*) FROM harvester_dealerproduct GROUP BY status;
```

### Product Matching
Product matching uses RLM (Recursive Language Model) via Router:
```bash
uv run python manage.py match_products --supplier <code> --batch-size 50
```

### Taxonomy Sync
Push taxonomy from Commerce to Brain:
```bash
uv run python manage.py taxonomy_sync --domain category
uv run python manage.py taxonomy_sync --domain color
```

## Key Config

```bash
DJANGO_SETTINGS_MODULE=config.settings
DATABASE_URL=postgres://user:pass@localhost:5432/commerce
CU_BRAIN_GRPC_URL=localhost:50051
```

## Proto Reference

Commerce RPCs defined in `packages/core/protos/commerce.proto`.
Key methods: GetProducts, UpdateEnrichment, UpsertDealerProduct, CreateKGRelation.

## Agent Squad Roles

### 1. Overlord (Dispatcher)
- Routes user intent in the PIM Chat.
- Triggers background tasks (e.g., Harvester sync).

### 2. Matcher (The Linker)
- Identifies links between `SupplierProduct` (Raw) and `Product` (Canonical).
- Use Oscar DB + ContextBrain for identification.
- If confidence < 95%, push to `UnmatchedQueue`.

### 3. Lexicon (Researcher)
- Fills CMS content (Wiki pages).
- Uses `Perplexity` for research.
- Creates Draft Wagtail pages for review.

### 4. Mutator (Real-time Editor)
- Operates on the PIM Product Editor page.
- Modifies form fields using HTMX OOB swaps.
- Never saves automatically without `commit_changes()` or user confirmation.

### 5. Gardener (Ontologist)
- Synchronizes product attributes with ContextBrain's Knowledge Graph.
- Ensures relationship mapping: `Product -> USES -> Material`.

## Development Guidelines
- **No Nuxt code**: ContextCommerce agents only touch Django code/templates.
- **Audit Logging**: Use Wagtail Revisions for all data changes.
- **Validation**: Strict validation for all admin actions.
- **HTMX Safety**: Use `hx-swap-oob="true"` for AI-driven field updates.
