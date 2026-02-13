# ContextCommerce — Implementation Order

> Останнє оновлення: 2026-02-09

## Overview

ContextCommerce — Django + Oscar + Wagtail PIM platform. Цей документ визначає порядок впровадження функціоналу.

**Архітектурні рішення:**
- **ContextCommerce** = project-agnostic platform (engine). Не знає про конкретних постачальників/магазини
- **Traverse** = project instance (thin layer): `.env`, supplier configs, connectors, scripts
- `.env` живе в traverse, symlink в contextcommerce
- **Harvester** canonical в `contextcommerce/src/harvester/` (Django app)
- **Oscar Product** = SSoT (після реалізації push-back до Horoshop)
- **gRPC** — відкладено, поки direct DB access
- **GraphQL API** — відкладено до реалізації фронтенду

## Phase 1: Core Pipeline (Current)

### 1.1 Product Matching ❌ CRITICAL
- **Plan:** `canonical-product-model.md`, `rlm-deep-product-matching.md`
- **Status:** Models ready, matcher not implemented
- **What:** DealerProduct → Oscar Product linking (50k → 9k)
- **Deliverables:**
  - Rule-based matcher (SKU, brand+name)
  - LangGraph Matcher Agent with vector search
  - Manual matching UI

### 1.2 CanonicalSyncAgent ❌ CRITICAL
- **Plan:** `canonical-product-model.md`
- **What:** Enriched DealerProduct → Oscar Product creation/update
- **Deliverables:**
  - ProductClass resolution
  - PARENT/CHILD variant creation
  - Category/Brand linking

### 1.3 Oscar → Horoshop Push ❌ HIGH
- **Plan:** `site-sync-strategy.md`, **`oscar-to-horoshop-push.md`** (detailed)
- **What:** Reverse sync to make Oscar SSoT
- **Deliverables (phased):**
  - **Phase 1 (MVP):** Price/stock push via `/api/catalog/import/`
  - **Phase 1:** `HoroshopSyncConfig` Django Admin model (granular toggles)
  - **Phase 1:** `HoroshopSyncLog` audit trail
  - **Phase 2:** Content push (title, description, SEO, brand)
  - **Phase 3:** Images push with `images_override` / `gallery_common_override`
  - **Phase 4:** Characteristics, categories, icons, incremental sync

## Phase 2: Enrichment & Quality

### 2.1 Gardener E2E ⚠️ 70%
- **Plan:** `ai-agents-pipeline.md`
- **Status:** Core nodes done, E2E not tested
- **Deliverables:**
  - E2E test flow
  - ContextBrain integration verification
  - `/v1/gardener/run` endpoint

### 2.2 Image Pipeline ⚠️ Structure only
- **What:** Cloudflare R2 upload, WebP conversion, dedup
- **Deliverables:**
  - Background upload workflow
  - Oscar ProductImage from extra_attrs

### 2.3 Supplier Admin Config 📋
- **Plan:** `supplier-admin-config.md`
- **What:** TOML → Django Admin migration

## Phase 3: Intelligence

### 3.1 Lexicon Agent 📋
- **Plan:** `ai-agents-pipeline.md`
- **What:** AI research for Wiki content (Perplexity)

### 3.2 Unified PIM Admin ✅
- **Plan:** `unified-pim-admin.md`
- **Status:** Phases 1–3 implemented
- **What:** Cross-admin navigation, Matching Dashboard, AI Copilot sidebar, PatchAuditLog

### 3.3 Admin Copilot ✅
- **Plan:** `admin-copilot-interface.md`
- **Status:** Implemented (Jazzmin + HTMX + SSE)
- **What:** AI sidebar with quick actions, SSE streaming, chat. Placeholder until ContextRouter agents wired.

## Phase 4: Deferred

| Item | Plan | Notes |
|------|------|-------|
| GraphQL API | `graphql-frontend-api.md` | After frontend |
| gRPC Integration | - | Direct DB for now |
| Overlord Agent | `ai-agents-pipeline.md` | After all agents |
| MCP Apps | `mcp-apps-integration.md` | ✅ MCP Server implemented (`src/mcp/`) |
| Frontend (Nuxt) | `frontend-nuxt.md` | Separate phase |
| Multi-tenant | - | Enterprise phase |

## Status Summary

| Plan | Status |
|------|--------|
| `site-sync-strategy.md` | ✅ Import done, push planned (`oscar-to-horoshop-push.md`) |
| `ai-agents-pipeline.md` | Gardener ✅, Matcher 📋, Lexicon 📋 |
| `admin-copilot-interface.md` | ✅ Implemented (sidebar + SSE + chat) |
| `unified-pim-admin.md` | ✅ Phases 1–3 implemented |
| `canonical-product-model.md` | ⚠️ Models ready, sync pending |
| `wiki-architecture.md` | ✅ Done |
| `i18n-implementation.md` | ✅ TranslationMixin done |
| `supplier-admin-config.md` | 📋 Pending |
| `connectors-architecture.md` | ✅ Archived (implemented in traverse/connectors/) |
| `graphql-frontend-api.md` | 📋 Deferred |
| `mcp-apps-integration.md` | ✅ MCP Server implemented (FastMCP, 16 tools) |

### Completed Components

| Component | Location |
|-----------|----------|
| Gardener graph (753 lines) | `contextrouter/cortex/graphs/gardener.py` |
| Harvester Django app | `contextcommerce/src/harvester/` |
| Wiki (Brands, Technologies) | `contextcommerce/src/wiki/` |
| Horoshop Connector | `projects/traverse/connectors/` |
| TranslationMixin (i18n) | `contextcommerce/src/core/translations.py` |
| PIM Admin (Jazzmin) | `src/catalogue/admin.py`, `src/harvester/admin.py` |
| Matching Dashboard | `src/harvester/admin.py` + `templates/admin/harvester/matching/` |
| AI Copilot Sidebar | `templates/admin/catalogue/product/change_form.html` |
| AI Panel/Chat API | `src/api/views/ai_panel.py` (SSE + chat) |
| PatchAuditLog | `src/catalogue/models.py` + migration 0036 |
| MCP Server (16 tools) | `src/mcp/` (products, suppliers, matching, enrichment) |
| .env symlink architecture | `contextcommerce/.env → projects/traverse/.env` |

## Notes

- Traverse-specific plans consolidated in `projects/traverse/PLAN.md`
- Old plans archived in `plans/archive/`
- ContextCommerce is project-agnostic; traverse is the first project instance