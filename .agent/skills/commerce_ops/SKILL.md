---
name: Commerce Operations
description: Manage ContextCommerce PIM, harvester, taxonomy, and product matching.
---

# Commerce Operations Skill

Use this skill to manage the PIM (Product Information Management) system, run harvesters, and manage product catalogs.

## Architecture

```
services/contextcommerce/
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
cd services/contextcommerce

# Django management
uv run python manage.py migrate
uv run python manage.py runserver

# Run harvester
uv run python manage.py harvester_run <supplier_code>

# Taxonomy sync to Brain
uv run python manage.py taxonomy_sync

# Run tests
uv run --package contextcommerce pytest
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
CONTEXTBRAIN_GRPC_URL=localhost:50051
```

## Proto Reference

Commerce RPCs defined in `services/contextcore/protos/commerce.proto`.
Key methods: GetProducts, UpdateEnrichment, UpsertDealerProduct, CreateKGRelation.
