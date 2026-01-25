# ContextCommerce Architecture: Headless PIM & Commerce Backend

## 1. System Overview

**ContextCommerce** is the intelligent backend core. It acts as a PIM (Product Information Management) and Headless Commerce engine.
**Traverse** is the specific e-commerce storefront (Nuxt) consuming ContextCommerce APIs.

### The Separation of Concerns
* **Repo A: ContextCommerce (The Brain)**
    * **Tech:** Django, Oscar, Wagtail, Postgres, ContextRouter, Celery.
    * **Role:** Data Aggregation (Harvester), Data Enrichment (Agents), Management UI (AG-UI), **Horoshop Sync**.
    * **Interface:** Internal Admin/Editor for the owner (You).
* **Repo B: Traverse Storefront (The Face)**
    * **Tech:** Nuxt 3 (Vue.js), Tailwind.
    * **Role:** Customer experience, Catalog browsing, Checkout.
    * **Interface:** Public website.

---

## 2. ContextCommerce (Backend) Implementation

### 2.1. Environment Management (Recommended)
Use **mise** for tool versions and **uv** for Python package management.
- `mise install`
- `uv sync`
- `uv run python manage.py ...`

### 2.1. Directory Structure & Plugins
Core logic is generic. Traverse-specific logic is injected via plugins.

```text
context-commerce/
├── config/                 # Django Settings
├── src/
│   ├── api/                # REST/GraphQL API for Nuxt (Oscar + Wagtail APIs)
│   ├── catalogue/          # Canonical Product Models
│   ├── harvester/          # Abstract Harvester Engine
│   ├── commerce_graph/     # Agent Logic (Gardener, Mutator, etc.)
│   └── editor_ui/          # AG-UI: The HTMX-based PIM Interface for YOU
└── plugins/                # <-- TRAVERSE LOGIC LIVES HERE
    └── traverse_conf/
        ├── adapters.py     # Traverse Supplier Parsers
        └── pricing.py      # Traverse-specific pricing rules (retail_price_ua, sale_price_uah)
```

### 2.2. The AG-UI (Admin/PIM Interface)
This is **NOT** the public site. This is a Django-native interface for managing the catalog, powered by HTMX for agent interactivity.

* **URL:** `/manage/product/{id}/`
* **Stack:** Django Templates + HTMX.
* **Function:**
    * Agent Chat Overlay (Sidebar).
    * Live Field Mutation (Agent updates DB -> HTMX updates input field).
    * Visual Matching of Supplier Products.

### 2.3. API Layer for Traverse (Nuxt)
ContextCommerce must expose endpoints for the storefront:
* `GET /api/v2/products/` (Oscar API + Wagtail Content)
* `GET /api/v2/pages/` (Wagtail API for CMS pages like "About Us")
* `POST /api/v2/basket/` (Oscar Checkout API)

---

## 3. Database Strategy

### 3.1. Relational (PostgreSQL)
* **SupplierProduct (Buffer):** Stores raw JSON from plugins.
    * Polling/Push from Harvester adapters.
    * Fields: `source_sku`, `raw_name`, `raw_price`, `json_data`, `supplier_id`.
* **Product (Canonical):** Clean, enriched data in Oscar/Wagtail.
    * Reuses existing `retail_price_ua`, `sale_price_uah`.
* **Queue Tables:** `WikiApprovalQueue`, `UnmatchedQueue`.

### 3.2. Knowledge Graph (ContextBrain)
* Managed by **Gardener**.
* Stores ontology: `Brand --(makes)--> Product --(uses)--> Tech`.
* Logical separation: PostgreSQL with `pgvector` migrated from ContextRouter.
* Shared memory for agents (Redis/Postgres).

---

## 4. Implementation Roadmap

### Phase 1: ContextCommerce Core (The Foundation)
1.  **Setup:** Django + Oscar + Wagtail + DRF.
2.  **API:** Enable `django-oscar-api`. Test fetching a product list via `curl`.
3.  **Harvester Base:** Create `SupplierProduct` model and `BaseAdapter`.
4.  **Brain Setup:** Initialize ContextBrain DB (pgvector) and migrate logic from Router.

### Phase 2: Traverse Integration (The Plugin)
1.  Create `plugins/traverse_conf`.
2.  Implement `TraverseOutdoorAdapter` (parses specific suppliers).
3.  Run import. Verify `SupplierProduct` table is populated.

### Phase 3: The Agentic PIM (The AG-UI)
1.  Build the **Matcher View** (`src/editor_ui/views.py`):
    * Left: Raw Data. Right: Canonical Form.
    * Connect **Matcher Agent** to propose links using multi-stage matching.
2.  Build the **Editor View**:
    * Connect **Mutator Agent** to edit Description/Title fields via HTMX.
    * Implement "Draft & Commit" workflow using Wagtail Revisions.

### Phase 4: Traverse Storefront (Nuxt)
1.  Initialize Nuxt project (separate repo).
2.  Connect to ContextCommerce API.
3.  Build PLP (Product Listing Page) and PDP (Product Detail Page).

### Phase 5: Horoshop API Integration (Direct Sync)
1. **Phase 0 — Importer**: Create `SiteHoroshopImporter` to populate `site_catalog` tables via API instead of XML.
2. **Phase 1 — Parity**: Run dual-sync (XML + API) to verify data consistency.
3. **Phase 2 — Migration**: Switch Source of Truth to Horoshop API; decommission XML.
4. **Phase 3 — Write-back**: Enable automated status and price updates back to Horoshop.

### Phase 6: Automatic Content Completion (Agent Workflows)
1. **Inventory Scanner**: Identify in-stock products with missing content.
2. **Research & Copywriting**: Use **Lexicon** (Perplexity) and LLMs to generate descriptions/SEO.
3. **Audit & Push**: Review generated content in AG-UI and push to Horoshop.