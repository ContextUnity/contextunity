# ContextCommerce — Full Documentation

**Domain Platform of ContextUnity** — Product catalog, supplier ingestion, enrichment, matching, and taxonomy management for e-commerce operations.

---

## Overview

ContextCommerce provides the commerce domain surface for ContextUnity:

1. **Catalog and PIM** — Product/category CRUD, admin UI, editorial workflows
2. **Harvester Pipelines** — Supplier data ingestion via pluggable fetchers and transformers
3. **MCP Server** — 17 AI tools for product search, matching, enrichment, and supplier operations
4. **Background Tasks** — Huey (Redis) tasks for image sync, brain sync, and product matching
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
│   ├── models/               ← Dealer, DealerProduct, Brand, Country, Stock, Price, Taxonomy
│   ├── registry.py           ← Registry (pluggable fetchers + transformers)
│   ├── config.py             ← Harvester configuration
│   ├── base.py               ← Base fetcher/transformer classes
│   ├── signals.py            ← Post-import signals
│   ├── fetchers/             ← Data source fetchers (HTTP, file, etc.)
│   ├── transformers/         ← Format parsers (XLSX, CSV, XML, JSON)
│   ├── services/             ← Harvester business logic
│   ├── skills/               ← AI-powered harvester skills
│   └── management/commands/  ← CLI: harvest, import_taxonomy_yaml, taxonomy_sync, sync_images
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
├── tasks/                    ← Background tasks via Huey (Redis)
│   ├── images.py             ← sync_images_task, get_image_sync_status
│   ├── brain_sync.py         ← sync_product_to_brain, sync_dealer_product_task
│   ├── matcher.py            ← run_matcher_task, run_matcher_dispatch_task
│   ├── harvester.py          ← run_harvest_task
│   ├── gardener.py           ← run_gardener_task
│   └── sync.py               ← run_sync_task
│
├── modules/                  ← Business logic pipelines (async, gRPC-based)
│   ├── harvester/            ← Vendor data import (Fetch → Transform → Save)
│   ├── gardener/             ← AI product enrichment (Router graph)
│   ├── matcher/              ← Product matching pipeline (DuckDB + RLM)
│   └── sync/                 ← Channel sync (Horoshop, Prom, Rozetka)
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
└── core/                     ← App config, utilities, i18n support
    ├── images.py             ← ImageProcessor — unified image download, WebP conversion, SEO paths
    ├── translations.py       ← TranslationMixin for multilingual models
    └── management/commands/  ← taxonomy command
```

---

## Data Model

### Catalog Domain (`catalogue/models.py`)

Oscar-based product catalog with PatchAuditLog for change tracking.

### Harvester Domain (`harvester/models/`)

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

## Background Tasks (Huey)

Background processing via Huey + Redis (`python manage.py run_huey`):

| Task | Module | Trigger |
|------|--------|---------|
| `sync_images_task` | `src/tasks/images.py` | Post-import, PIM admin, mise |
| `sync_product_to_brain` | `src/tasks/brain_sync.py` | Django post_save signal |
| `sync_dealer_product_task` | `src/tasks/brain_sync.py` | Django post_save signal |
| `run_matcher_task` | `src/tasks/matcher.py` | Management command |
| `run_matcher_dispatch_task` | `src/tasks/matcher.py` | PIM admin UI |

**Note:** `src/modules/` contains business logic pipelines (harvester, gardener, sync) that are triggered via Huey background tasks (`src/tasks/`). These run in the Commerce process — no separate worker service required.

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


---

## Component Docs: services/contextcommerce/src/harvester/README.md

# harvester module

`harvester` provides project-agnostic ingestion primitives for raw supplier/catalog inputs.

## responsibilities

- parse source records into normalized structures
- validate required fields and schema constraints
- prepare handoff payloads for matching/enrichment stages

Project-specific connector behavior should be implemented in project repositories, not in this service module documentation.



---

## Component Docs: services/contextcommerce/src/mcp/README.md

# ContextCommerce MCP Server

Product catalog operations exposed via [Model Context Protocol](https://modelcontextprotocol.io/) (MCP)
for AI assistants (Antigravity, Cursor, Claude Desktop).

## Quick Start

```bash
# stdio (for AI clients)
mise run mcp

# SSE (for web clients / debugging)
mise run mcp:sse

# Direct command
uv run python -m src.mcp.server
uv run python -m src.mcp.server --sse --port 8100
```

## Architecture

```
src/mcp/
├── __init__.py
├── __main__.py
├── django_setup.py          # Django ORM bootstrap (standalone)
├── server.py                # FastMCP entry point (17 tools)
└── tools/
    ├── products.py          # 5 tools — Oscar catalogue products
    ├── suppliers.py         # 4 tools — DealerProduct (supplier inventory)
    ├── matching.py          # 4 tools — Product linking/matching
    └── enrichment.py        # 4 tools — LLM enrichment & taxonomy
```

## Tools Reference

### Products (`tag: products`)

| Tool | Type | Description |
|------|------|-------------|
| `search_products` | query | Search Oscar products by title, brand, category, structure, stock |
| `get_product` | query | Full product detail (variants, stock, images, attributes, linked suppliers) |
| `update_product` | mutate | Edit title, description, UPC, visibility |
| `update_product_price` | mutate | Update price, sale_price, stock quantity |
| `get_catalog_stats` | query | Catalog-wide statistics dashboard |

### Suppliers (`tag: suppliers`)

| Tool | Type | Description |
|------|------|-------------|
| `search_dealer_products` | query | Multi-filter search (name, dealer, SKU, EAN, status) |
| `get_dealer_product` | query | Full detail with enrichment, params, images |
| `list_dealers` | query | All suppliers with product counts and match rates |
| `list_unmatched_products` | query | Products not yet linked to Oscar |

### Matching (`tag: matching`)

| Tool | Type | Description |
|------|------|-------------|
| `find_match_candidates` | query | Multi-strategy candidate finder (SKU → EAN → name → brand+type) |
| `link_products` | mutate | Link supplier → Oscar with price/stock sync |
| `unlink_product` | mutate | Remove a product link |
| `bulk_link_products` | mutate | Link multiple products at once (with progress) |

### Enrichment (`tag: enrichment`)

| Tool | Type | Description |
|------|------|-------------|
| `get_enrichment_status` | query | Check enrichment tasks and results |
| `list_enrichment_queue` | query | Products pending enrichment |
| `enrich_product_description` | mutate | Generate description via LLM (ContextRouter) |
| `get_taxonomy_tree` | query | Browse category hierarchy |

## Client Configuration

### Antigravity

Config file: `~/.gemini/antigravity/mcp_config.json`

```json
{
    "mcpServers": {
        "contextcommerce": {
            "command": "uv",
            "args": ["run", "python", "-m", "src.mcp.server"],
            "cwd": "/home/oleksii/Projects/cu/contextcommerce"
        }
    }
}
```

### Cursor / Claude Desktop

Add to your MCP client settings:

```json
{
    "mcpServers": {
        "contextcommerce": {
            "command": "uv",
            "args": ["run", "python", "-m", "src.mcp.server"],
            "cwd": "/path/to/contextcommerce"
        }
    }
}
```

### SSE (Web / Remote)

```bash
mise run mcp:sse  # starts on port 8100
```

Connect clients to: `http://localhost:8100/mcp`

## Data Model

```
DealerProduct (harvester, ~50k)
  ├── dealer (FK → Dealer, 15+ suppliers)
  ├── brand (FK → Brand)
  ├── canonical_product (FK → Product, nullable)  ← the "link"
  ├── price_retail_uah, price_sale_uah
  ├── quantity, sku, ean
  ├── enrichment (JSON — taxonomy, NER, params)
  └── matching_status (pending/matched/manual/new_product/conflict/skipped)

Oscar Product (catalogue, ~9k)
  ├── structure: standalone | parent | child
  ├── product_class (FK → ProductClass)
  ├── categories (M2M → Category, treebeard)
  ├── StockRecord: price, num_in_stock
  ├── sale_price (native field)
  ├── images (ProductImage)
  ├── attributes (ProductAttributeValue)
  └── translations, extra_attrs (JSON)
```

## Tech Stack

- **FastMCP 2.14.5** — MCP framework (v3 compatible API)
- **Django ORM** — direct DB access via standalone bootstrap
- **Transport**: stdio (default) or SSE
- **Tags**: `products`, `suppliers`, `matching`, `enrichment`, `query`, `mutate`

## Future Improvements

When FastMCP 3.0 reaches stable:
- Upgrade to v3 and use `LocalProvider` for modular tool registration
- Add MCP Resources for static data (brand list, dealer codes, taxonomy)
- Add `--reload` flag for development
- Consider authentication for SSE transport



---
