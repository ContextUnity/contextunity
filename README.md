# ContextCommerce

[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE.md)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![Django](https://img.shields.io/badge/framework-Django-green.svg)](https://www.djangoproject.com/)
[![GitHub](https://img.shields.io/badge/GitHub-ContextUnity-black.svg)](https://github.com/ContextUnity/contextcommerce)
[![Docs](https://img.shields.io/badge/docs-contextcommerce.dev-green.svg)](https://contextcommerce.dev)

> ⚠️ **Early Version**: This is an early version of ContextCommerce. Documentation is actively being developed, and the API may change.

## What is ContextCommerce?

ContextCommerce is the e-commerce processing hub of the ContextUnity ecosystem. Built on **Django**, it handles product harvesting, catalog management, and provides the business domain for AI-powered agents.

Think of it as the **domain layer** where:
- **Product data lives** — Master catalog with rich attributes
- **Suppliers integrate** — Automated feed harvesting and normalization
- **AI agents enrich** — Taxonomy classification and product matching
- **Channels sync** — Push to external platforms (Horoshop, Prom)

## Key Features

- **🌾 Harvester System** — Ingest product feeds from multiple suppliers with pluggable transformers
- **🏷️ Taxonomy Management** — Define categories, colors, sizes, brands in YAML; sync to Brain
- **🔗 Product Matching** — Link supplier items to master catalog using AI agents
- **📊 Oscar E-commerce** — (Optional) Full checkout flow via Django Oscar
- **🎨 Editor UI** — AG-UI based product editor for manual refinement

## Getting Started

### Prerequisites

- Python 3.13+
- PostgreSQL
- `uv` package manager

### Installation

1. **Clone & Install**:
   ```bash
   uv sync
   ```

2. **Environment**: Create `.env` based on `.env.example`:
   ```bash
   DATABASE_URL=postgres://user:pass@host:5432/commerce
   BRAIN_GRPC_HOST=localhost:50051
   TEMPORAL_HOST=localhost:7233
   ```

3. **Migrations**:
   ```bash
   uv run python manage.py migrate
   ```

### Running

```bash
# Start Django development server
uv run python manage.py runserver

# Database shell
mise run db_shell
```

## Harvester System

Each supplier has a dedicated transformer that parses their specific format:

```python
# src/harvester/transformers/suppliers/camping_trade.py
class CampingTradeTransformer(BaseTransformer):
    SUPPLIER_CODE = "camping-trade"
    
    def parse_row(self, row: dict) -> DealerProductData:
        return DealerProductData(
            external_id=row["SKU"],
            title=row["Название"],
            price=Decimal(row["Цена"]),
            stock=int(row.get("Остаток", 0)),
        )
```

### Running Harvester

```bash
# Via mise
mise run harvest --supplier camping-trade

# Full refresh (re-import all)
mise run harvest --supplier camping-trade --full
```

## Taxonomy Synchronization

Taxonomy is defined in YAML and synced to Brain:

```yaml
# src/harvester/metadata/categories.yaml
categories:
  - code: clothing
    name_uk: Одяг
    name_en: Clothing
    children:
      - code: jackets
        name_uk: Куртки
        name_en: Jackets
```

```bash
# Push to Brain
mise run taxonomy_sync
```

## Project Structure

```
src/
├── catalogue/           # Oscar product models
├── harvester/           # Supplier ingestion
│   ├── models.py        # DealerProduct, ImportRaw
│   ├── transformers/    # Supplier-specific parsers
│   └── metadata/        # Taxonomy YAML files
├── modules/             # Temporal activities
│   ├── gardener/        # Enrichment activities
│   └── matcher/         # Matching activities
├── editor_ui/           # AG-UI product editor
└── config/              # Django settings
```

## Documentation

- [Full Documentation](https://contextcommerce.dev) — complete guides and API reference
- [Technical Reference](./contextcommerce-fulldoc.md) — architecture deep-dive
- [Harvester Guide](https://contextcommerce.dev/guides/harvester/) — adding new suppliers

## ContextUnity Ecosystem

ContextCommerce is part of the [ContextUnity](https://github.com/ContextUnity) platform:

| Service | Role | Documentation |
|---------|------|---------------|
| **ContextCore** | Shared types and gRPC contracts | [contextcore.dev](https://contextcore.dev) |
| **ContextBrain** | Semantic knowledge store | [contextbrain.dev](https://contextbrain.dev) |
| **ContextRouter** | AI agent orchestration | [contextrouter.dev](https://contextrouter.dev) |
| **ContextWorker** | Background task execution | [contextworker.dev](https://contextworker.dev) |

## Useful Development Links

| URL | Description |
|-----|-------------|
| `http://localhost:8000/ag-ui/products/` | PIM Dashboard |
| `http://localhost:8000/ag-ui/dealers/` | Dealers Editor |
| `http://localhost:8000/django-admin/` | Django Admin |
| `http://localhost:8000/dashboard/` | Oscar Dashboard |
| `http://localhost:8000/admin/` | Wagtail CMS |

## License

This project is licensed under the terms specified in [LICENSE.md](LICENSE.md).
