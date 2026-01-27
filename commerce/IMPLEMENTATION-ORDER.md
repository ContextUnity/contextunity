# ContextCommerce Implementation Plan (Ordered)

## Overview

Цей документ консолідує всі плани ContextCommerce в порядку впровадження від базової інфраструктури до повноцінної AI-платформи.

## Implementation Phases

### Phase 1: Foundation & Data Model (Weeks 1-4)

**1.1 Site Integration & Horoshop Sync**
- **Plan:** `site-integration-horoshop.md`
- **Priority:** CRITICAL
- **Complexity:** HIGH
- **Dependencies:** None
- **Status:** In Progress (Phase 0)
- **Description:** Consolidates Site Sync schema (`site_catalog`) and Horoshop API integration (read/write).
- **Key Deliverables:**
  - `site_catalog` schema (raw/staging/normalized/matching)
  - Horoshop API Client
  - Importer & Matcher Agents
  - Two-way sync (Content & Stock)

**1.2 Supplier Configuration Admin**
- **Plan:** `supplier-admin-config.md`
- **Priority:** HIGH
- **Complexity:** MEDIUM
- **Dependencies:** None
- **Description:** Move supplier configs from TOML to Django Admin for easier management and credential security.

### Phase 2: Intelligent Enrichment (Weeks 5-8)

**2.1 Product Enrichment Pipeline (Gardener)**
- **Plan:** `product-enrichment-pipeline.md`
- **Technical Detail:** `langgraph-agents.md`
- **Priority:** HIGH
- **Complexity:** HIGH
- **Dependencies:** 1.1
- **Status:** Partially Implemented (Gardener graph exists in Router)
- **Description:** Automatic classification and enrichment of products using Agents.
- **Key Deliverables:**
  - Gardener Agent (Taxonomy, NER, Tech extraction)
  - Knowledge Graph population
  - Migration of Harvester to Worker/Router architecture

**2.2 Admin Copilot Interface**
- **Plan:** `admin-copilot-interface.md`
- **Priority:** MEDIUM
- **Complexity:** HIGH
- **Dependencies:** 2.1
- **Description:** Interactive Django Admin interface with Chat and Mutable Diff Forms for managing Agent proposals.
- **Key Deliverables:**
  - HTMX+Alpine UI
  - SSE Streaming from Router
  - Patch permission model

### Phase 3: Advanced Features (Weeks 9-12)

**3.1 Canonical Product Model**
- **Plan:** `canonical-product-model.md`
- **Priority:** MEDIUM
- **Complexity:** MEDIUM
- **Dependencies:** 1.1, 2.1
- **Description:** Definition of the central Oscar `Product` structure and `ProductClass` mapping logic.

**3.2 MCP Apps Integration**
- **Plan:** `mcp-apps-integration.md`
- **Priority:** LOW
- **Complexity:** HIGH
- **Dependencies:** 2.2
- **Description:** Embedded interactive mini-apps within the Admin Copilot chat (e.g., Match Reviewer).

### Phase 4: Enterprise Features (Weeks 13-16)

**4.1 Multi-tenant Support**
- **Priority:** HIGH
- **Complexity:** HIGH
- **Dependencies:** All previous phases
- **Description:** Isolation for multi-tenant deployments (Row-level security, tenant-aware caching).

**4.2 Advanced Analytics**
- **Priority:** LOW
- **Description:** Memory usage analytics, User behavior insights.

## Status Summary

| Plan | Status | Implementation Ref |
|------|--------|-------------------|
| `site-integration-horoshop.md` | 📋 Phase 0 | - |
| `supplier-admin-config.md` | 📋 Pending | - |
| `product-enrichment-pipeline.md` | ✅ Core Done | `contextrouter/cortex/graphs/gardener.py` (753 lines) |
| `langgraph-agents.md` | 🔄 Partial | Gardener ✅, Matcher 📋, Lexicon 📋 |
| `admin-copilot-interface.md` | 📋 Pending | - |
| `canonical-product-model.md` | 📋 Pending | - |
| `mcp-apps-integration.md` | 📋 Pending | - |

### Gardener Implementation Status (as of 2026-01)

| Task | Status | Location |
|------|--------|----------|
| Taxonomy Classification | ✅ Done | `classify_taxonomy_node` |
| NER Extraction | ✅ Done | `extract_ner_node` |
| Parameters Extraction | ✅ Done | `extract_params_node` |
| Technology Extraction | ✅ Done | `extract_tech_node` |
| KG Relations | ✅ Done | `create_kg_relation` |
| DealerProduct.enrichment field | ✅ Done | `harvester/models.py` |

### Harvester Migration Status

| Component | Status | Location |
|-----------|--------|----------|
| Orchestrator | ✅ Done | `contextworker/harvester/orchestrator.py` |
| Scheduler | ✅ Done | `contextworker/harvester/scheduler.py` |
| Supplier Configs | ✅ Done | `contextworker/harvester/suppliers/` |
| CLI Commands | ✅ Done | `mise tasks` |

## Notes

- **Validation:** Always verify existing code in `contextworker` and `contextrouter` before starting a new phase.
- **Archive:** Old consolidated plans moved to `plans/archive/`.