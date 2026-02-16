# ContextCommerce — Full Documentation

**Domain Platform of ContextUnity** — Product catalog, supplier ingestion, enrichment, matching, and taxonomy management for e-commerce operations.

---

## Overview

ContextCommerce provides the commerce domain surface for ContextUnity:

1. **Catalog and PIM** — Product/category CRUD, admin UI, editorial workflows
2. **Harvester Pipelines** — Supplier data ingestion via pluggable fetchers and transformers
3. **MCP Server** — 17 AI tools for product search, matching, enrichment, and supplier operations
4. **Temporal Integration** — Durable workflows for Brain synchronization
5. **Taxonomy System** — Hierarchical classification with Brain-backed semantic matching
6. **Wiki/Knowledge** — Brand and technology metadata for enrichment context
7. **Service Integration** — Stable gRPC contracts for Router/Worker/Brain

---

## Architecture

```
src/
├── catalogue/                ← Canonical product domain
│   ├── models.py             ← Product, Category, ProductAttribute (Oscar-based, 657 lines)
│   ├── admin.py              ← Rich admin UI with inline editors (819 lines)
│   ├── search.py             ← ProductSearchMixin (full-text + pgvector)
│   └── fixtures/             ← Seed data
│
├── harvester/                ← Supplier data ingestion
│   ├── models.py             ← Dealer, DealerProduct, Brand, Country, Stock, Price, Taxonomy
│   ├── registry.py           ← Registry (pluggable fetchers + transformers)
│   ├── config.py             ← Harvester configuration
│   ├── base.py               ← Base fetcher/transformer classes
│   ├── signals.py            ← Post-import signals
│   ├── fetchers/             ← Data source fetchers (HTTP, file, etc.)
│   ├── transformers/         ← Format parsers (XLSX, CSV, XML, JSON)
│   ├── services/             ← Harvester business logic
│   ├── skills/               ← AI-powered harvester skills
│   └── management/commands/  ← CLI: harvest, import_taxonomy_yaml, taxonomy_sync
│
├── pim/                      ← PIM admin views
│   ├── views/                ← Dashboard, product editing views
│   └── templates/            ← PIM templates
│
├── mcp/                      ← MCP Server (FastMCP)
│   ├── server.py             ← FastMCP "ContextCommerce" entry
│   └── tools/
│       ├── products.py       ← search_products, get_product, update_product, update_product_price, get_catalog_stats
│       ├── suppliers.py      ← search_dealer_products, get_dealer_product, list_dealers, list_unmatched_products
│       ├── matching.py       ← find_match_candidates, link_products, unlink_product, bulk_link_products
│       ├── enrichment.py     ← get_enrichment_status, list_enrichment_queue, enrich_product_description, get_taxonomy_tree
│       └── utils.py          ← log_info, log_progress
│
├── temporal/                 ← Temporal workflows for Brain sync
│   ├── worker.py             ← Temporal worker setup
│   ├── workflows/brain_sync.py ← SyncProductToBrainWorkflow, SyncDealerProductToBrainWorkflow
│   └── activities/brain_sync.py ← fetch_product, fetch_dealer_product, generate_embedding, upsert_to_brain
│
├── search/                   ← Catalog search
│   ├── search_handlers.py    ← Search handler logic
│   ├── facets.py             ← Faceted search configuration
│   └── views/                ← Search result views
│
├── wiki/                     ← Knowledge metadata
│   └── models/snippets.py    ← Brand, TechnologyType, Technology
│
├── api/                      ← REST API views
│   └── views/
│       ├── ai_enrich.py      ← AI enrichment endpoints
│       └── ai_panel.py       ← AI panel UI endpoints
│
├── modules/
│   ├── gardener/             ← Product classification module integration
│   ├── harvester/            ← Harvester module integration
│   └── sync/                 ← Channel synchronization workflows
│
└── core/                     ← App config, utilities, i18n support
    ├── translations.py       ← TranslationMixin for multilingual models
    └── management/commands/  ← taxonomy command
```

---

## Data Model

### Catalog Domain (`catalogue/models.py`)

Oscar-based product catalog with PatchAuditLog for change tracking.

### Harvester Domain (`harvester/models.py`)

| Model | Purpose |
|-------|---------|
| `Dealer` | Supplier/vendor definition |
| `ImportPayload` | Import job tracking |
| `ImportRaw` | Raw import data storage |
| `Country` | Country reference |
| `Brand` | Brand reference |
| `DealerProduct` | Supplier-side product (pre-matching) |
| `DealerStockCurrent` | Current stock levels |
| `DealerStockHist` | Historical stock data |
| `DealerPriceColumn` | Price column definitions |
| `DealerProductPriceCurrent` | Current prices |
| `DealerProductPriceHist` | Historical prices |
| `Taxonomy` | Hierarchical category taxonomy |
| `TaxonomyTerm` | Individual taxonomy terms |
| `TaxonomyMapping` | Term-to-product mappings |

### Wiki Domain (`wiki/models/snippets.py`)

| Model | Purpose |
|-------|---------|
| `Brand` | Brand knowledge snippets for enrichment |
| `TechnologyType` | Technology category classification |
| `Technology` | Technology details for product context |

---

## MCP Server (17 tools)

### Products (5 tools)

| Tool | Tags | Description |
|------|------|-------------|
| `search_products` | query | Search catalog products |
| `get_product` | query | Get product by ID |
| `update_product` | mutate | Update product fields |
| `update_product_price` | mutate | Update pricing |
| `get_catalog_stats` | query | Catalog statistics |

### Suppliers (4 tools)

| Tool | Tags | Description |
|------|------|-------------|
| `search_dealer_products` | query | Search supplier products |
| `get_dealer_product` | query | Get supplier product by ID |
| `list_dealers` | query | List all dealers |
| `list_unmatched_products` | query | Find unmatched products |

### Matching (4 tools)

| Tool | Tags | Description |
|------|------|-------------|
| `find_match_candidates` | query | Find matching candidates for supplier product |
| `link_products` | mutate | Link supplier product to catalog product |
| `unlink_product` | mutate | Remove product link |
| `bulk_link_products` | mutate | Batch product linking |

### Enrichment (4 tools)

| Tool | Tags | Description |
|------|------|-------------|
| `get_enrichment_status` | query | Check enrichment status |
| `list_enrichment_queue` | query | List pending enrichments |
| `enrich_product_description` | mutate | AI-powered description enrichment |
| `get_taxonomy_tree` | query | Get taxonomy hierarchy |

### Running MCP Server

```bash
# stdio mode (Cursor/Claude Desktop)
uv run python -m src.mcp.server

# SSE mode (web clients)
uv run python -m src.mcp.server --sse --port 8100
```

---

## Harvester Pipeline

Pluggable fetcher + transformer architecture:

```python
from harvester.registry import Registry

# Register a custom fetcher
@Registry.register_fetcher("my_supplier")
class MySupplierFetcher(BaseFetcher):
    async def fetch(self) -> bytes:
        ...

# Register a custom transformer
@Registry.register_transformer("xlsx")
class XlsxTransformer(BaseTransformer):
    def transform(self, raw_data: bytes) -> list[dict]:
        ...
```

### CLI

```bash
# Run harvest for a dealer
uv run python manage.py harvest --dealer=my_supplier

# Import taxonomy from YAML
uv run python manage.py import_taxonomy_yaml taxonomy.yaml

# Sync taxonomy to Brain
uv run python manage.py taxonomy_sync
```

---

## Temporal Integration

Brain synchronization via durable workflows:

| Workflow | Purpose |
|----------|---------|
| `SyncProductToBrainWorkflow` | Sync catalog products to Brain vectors |
| `SyncDealerProductToBrainWorkflow` | Sync supplier products to Brain |

Activities: `fetch_product`, `fetch_dealer_product`, `generate_embedding`, `upsert_to_brain`

---

## Integration Contracts

| Service | Role | Integration |
|---------|------|-------------|
| **ContextRouter** | AI orchestration | Calls enrichment/matching tools |
| **ContextWorker** | Workflow execution | Registers harvest workflows |
| **ContextBrain** | Knowledge storage | Taxonomy, product vectors via gRPC |
| **ContextCore** | Type system | ContextUnit/ContextToken contracts |

---

## Configuration

- Django settings via `settings.py`
- Harvester config via `harvester/config.py`
- Configuration loaded through service config entry points
- Project-specific resource paths injected via env vars

---

## Migrations

- `catalogue`: squashed migrations (0001_initial_squashed_0033, 0034_i18n_squashed_0040)
- Run: `uv run python manage.py migrate`

---

*Last updated: February 2026*
