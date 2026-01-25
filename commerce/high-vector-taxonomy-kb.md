# Vector Knowledge Base + Taxonomy for Products

## Overview

Цей план описує створення паралельної, multi-tenant vector-enabled knowledge base для продуктів/брендів/категорій/технологій/статей поруч з існуючим PostgreSQL schema Harvester, з agent-based injection (NER/taxonomy/KG), Cognee integration.

## Goals

- Додати **semantic + hybrid search** по products, brands, technologies, categories, supplier catalogs, articles
- Встановити **taxonomy** що є стабільним і queryable
- Зберегти існуючий Harvester DB і pipeline інтактним
- Підготуватися для **agent workflows** з optional shared memory (Redis)

## Current State

### Traverse / Harvester

- Primary store: PostgreSQL (schemas: `public`, `site_catalog`, `products`)
- Product enrichment вже існує через `harvester products enrich` + scheduler
- Site taxonomy існує в `site_catalog.category` + `site_catalog.product`

### ContextRouter

- Has Postgres provider з `pgvector`, `tsvector`, `ltree` support
- Uses `knowledge_nodes` table з `struct_data` (JSONB), `taxonomy_path` (LTREE)

## Architecture Decision

**Важливе рішення:**
- **Harvester стає модулем ContextCommerce**, назва модуля залишається `harvester`
- Harvester DB schema залишається OLTP source of truth
- ContextRouter integration для vector KB працює паралельно (Option B - separate Postgres DB)

## Taxonomy Design

Дві паралельні taxonomies:
- **Catalog taxonomy** - derived from `products.category` і `products.site_product.category_path`
- **Knowledge taxonomy** - curated list + LLM-assisted expansions

З'єднання через metadata: `catalog_category_id`, `site_category_path`, `topic_tags`

## Data Modeling

### Node Types
- `node_kind`: `entity` (product/brand/category) або `chunk` (article/description)
- `source_type`: `product`, `brand`, `category`, `technology`, `article`, `site_product`

### Product Content Template
- product name, brand, catalog/site category paths
- model/color/variant/sex, key attributes, site description (chunked)

### Struct Data Fields
- `product_id`, `dealer_id`, `sku`, `brand_id`, `brand_name`
- `category_id`, `category_name`, `category_path`
- `site_offer_id`, `url`, `updated_at`, `llm_enriched_at`

## Agent-Based Injection

Pipeline з agents:
- **NER agent** - outputs entities в `struct_data`
- **Taxonomy agent** - outputs canonical `taxonomy_path` (ltree)
- **KG builder agent (Cognee)** - extracts concept nodes/edges/aliases

**Important:** Кожна agent stage є idempotent і може бути rerun

## MVP Inject Flow

Trigger після `harvester transform` / `site-sync normalize` / `products enrich`:
1. Build exporter що produce "documents to upsert"
2. Upsert into vector DB через ContextRouter PostgresProvider

## Perplexity Integration

Інтегрувати на **ContextRouter** level як agent tool:
- Add connector/wrapper що calls Perplexity
- Enforce domain allowlist з Traverse config
- Apply caching + rate limiting через Redis (scoped за `tenant_id`)

## Redis Shared Memory

Keys with TTL:
- `agents:{tenant}:{thread_id}:memory`
- `cache:retrieval:{hash(query+filters)}`
- `locks:inject:{job}`

## Definition of Done

- [ ] Separate Postgres DB з pgvector для vector KB
- [ ] Knowledge nodes extracted з Harvester DB
- [ ] Taxonomy agent з canonical taxonomy paths
- [ ] Product embeddings stored
- [ ] Hybrid search (vector + FTS)
- [ ] Perplexity integration
- [ ] Redis shared memory для agents
- [ ] Incremental updates на основі watermarks