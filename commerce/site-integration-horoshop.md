# Site Integration & Horoshop Sync Strategy

## Overview

This plan consolidates the architecture for synchronizing the internal **Harvester/Commerce** catalog with the external **Horoshop** storefront. It replaces legacy XML-based synchronization plans with a direct API-first approach, while maintaining a normalized `site_catalog` in the database for mapping.

## Goals

1.  **Direct API Integration**: Replace manual XML file exchange with Horoshop API (read/write).
2.  **Site Catalog Schema**: Maintain a `site_catalog` schema in Postgres to store the external state (categories, products, offers) for matching.
3.  **Two-Way Sync**:
    *   **Read**: Import orders and unknown products/categories from Horoshop.
    *   **Write**: Push enriched content, price updates, and stock status to Horoshop.
4.  **Automatic Enrichment**: Use Agents (Gardener) to fill missing content on the site.

---

## 1. Database Architecture (`site_catalog` Schema)

We use a "Twin" pattern where we mirror the external site's state in our DB.

### A. Normalized Site Catalog
*   `site_catalog.category`: Replicates Horoshop category tree.
*   `site_catalog.product`: The "Offer" or "Product" entry from Horoshop.
    *   `site_id` (Horoshop ID)
    *   `sku` / `vendor_code`
    *   `price`, `old_price`, `currency`
    *   `stock_status`
    *   `url`
    *   `raw_data` (JSON dump from API)

### B. Matching Layer
*   `site_catalog.product_match`: Links `harvester_dealer_product` (Supplier) <-> `site_catalog.product` (Site).
    *   `dealer_product_id`
    *   `site_product_id`
    *   `method` (sku_exact, name_fuzzy, manual)
    *   `confidence` (0.0 - 1.0)
    *   `is_active` (boolean)

---

## 2. Horoshop API Integration Strategy

### Unknowns to Resolve
*   **Auth**: Token type? Headers?
*   **Endpoints**: Catalog structure? Product updates?
*   **Rate Limits**: Requests per minute?

### Phase 0: Discovery & Client (In Progress)
*   Create a simple script (`scripts/test_horoshop.py`) to hit the API with provided credentials.
*   Confirm: `GET /products`, `GET /categories`, `PUT /products/{id}`.

### Phase 1: The "Twin" Importer (Read-Only)
*   **Worker** Agent (`SiteImporter`) runs periodically (e.g., nightly).
*   Fetches full catalog from Horoshop API.
*   Upserts into `site_catalog.product` / `site_catalog.category`.
*   **Goal**: We have a queryable SQL copy of the site.

### Phase 2: Matching
*   **Matcher Agent** (Router) runs over unmatched `harvester_dealer_product`.
*   Tries to find corresponding `site_catalog.product`.
*   Strategy:
    1.  Exact SKU match.
    2.  Normalized SKU match.
    3.  Exact Name match.
    4.  Vector/Fuzzy search (LLM assisted).

### Phase 3: Content Write-Back
*   **Content Update Agent**:
    *   Identifies enriched products with poor content on Site.
    *   Generates Description/SEO.
    *   Pushes updates via Horoshop API (e.g. `PUT /products/{id}`).
*   **Price/Stock Sync**:
    *   When Supplier stock/price changes -> Calculate retail price -> Push to Horoshop.

---

## 3. Implementation Plan

### Step 1: Migration for `site_catalog`
Create Alembic migration in `contextbrain` (since all DB goes there) for `site_catalog` schema.

```python
# schema: site_catalog
# tables: category, product, product_match
```

### Step 2: Horoshop Client in Worker
Implement `HoroshopClient` in `contextworker/integrations/horoshop.py`.

### Step 3: Importer Workflow
Implement Temporal/Worker workflow to fetch and save to DB.

### Step 4: Integrator in Commerce/Admin
Add UI in Django Admin to view `site_catalog` and manage matches manually.

---

## 4. Current Status vs Plan

*   **Existing**: `yml_transformer.py` (Generic import, can be used as fallback).
*   **Missing**: `site_catalog` DB tables.
*   **Missing**: Horoshop API client.
*   **Action**: Prioritize Step 1 (DB Schema) and Step 2 (Client).
