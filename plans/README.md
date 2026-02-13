# ContextUnity Plans

## 🎯 CONTEXT UNITY — FOREVER!

**ContextUnity** is the central umbrella that brings all services together into unprecedented synergy. Each component has a specific role, but together they form a unified AI platform.

```
                        ┌───────────────────────┐
                        │     ContextUnity      │
                        │   (The Orchestrator)  │
                        └───────────┬───────────┘
                                    │
        ┌───────────────────────────┼───────────────────────────┐
        │                           │                           │
        ▼                           ▼                           ▼
┌───────────────┐           ┌───────────────┐           ┌───────────────┐
│ ContextRouter │◄─────────►│ ContextBrain  │◄──────────│ ContextWorker │
│   (Gateway)   │   gRPC    │   (Memory)    │   gRPC    │    (Jobs)     │
└───────┬───────┘           └───────────────┘           └───────┬───────┘
        │                           ▲                           │
        │                           │                           │
        ▼                           │                           ▼
┌───────────────┐           ┌───────────────┐           ┌───────────────┐
│  ContextCore  │           │ContextShield  │           │ContextCommerce│
│   (Protos)    │           │  (Security)   │           │    (PIM)      │
└───────────────┘           └───────────────┘           └───────────────┘
```

## Directory Structure

```
plans/
├── commerce/       # ContextCommerce PIM (9 plans)
├── router/         # ContextRouter AI Gateway (11 active plans)
├── brain/          # ContextBrain Knowledge Store (3 plans)
├── worker/         # ContextWorker Job Runner (1 plan)
├── core/           # ContextCore Protos & Contracts (1 plan)
├── shield/         # ContextShield Security (7 plans)
├── spatial/        # ContextSpatial 3D (3 plans)
├── studio/         # ContextStudio IDE (2 plans)
├── zero/           # ContextZero Privacy (1 plan)
├── view/           # ContextView Frontend (1 plan)
├── net/            # ContextNet Networking (1 plan)
└── archive/        # Archived plans (26 files)
```

## 🚨 Critical Priority: gRPC Integration

**Without gRPC, ContextToken/ContextUnit cannot work!**

| Service | gRPC Status | Impact |
|---------|-------------|--------|
| Brain | 📋 TODO | Router can't validate tokens |
| Commerce | 📋 TODO | Direct DB bypasses security |
| Worker | 📋 TODO | No audit trail |

## Current Status (2026-02)

### ✅ Completed

| Component | Implementation |
|-----------|----------------|
| Gardener Agent | `contextrouter/cortex/graphs/gardener.py` (753 lines) |
| Harvester (canonical) | `contextcommerce/src/harvester/` (Django app) |
| Brain Schema | pgvector + ltree + Cognee |
| DealerProduct Enrichment | Single JSON field pattern |
| Horoshop Import | `projects/traverse/connectors/` (9k products) |
| Wiki (Brands/Tech) | `contextcommerce/src/wiki/` (180 brands, 33 tech) |
| i18n (TranslationMixin) | `contextcommerce/src/core/translations.py` |
| Admin Copilot Phase 1 | Unfold + HTMX OOB swaps |

### 🔄 In Progress

| Task | Location | Priority |
|------|----------|----------|
| Product Matching | `commerce/canonical-product-model.md` | 🔴 CRITICAL |
| CanonicalSyncAgent | `commerce/canonical-product-model.md` | 🔴 CRITICAL |
| Oscar → Horoshop Push | `commerce/site-sync-strategy.md` | HIGH |
| Gardener E2E | `commerce/product-enrichment-pipeline.md` | HIGH |

### 📋 Deferred

- gRPC Integration (direct DB for now)
- GraphQL API (after frontend)
- Frontend (Nuxt) — separate phase
- Multi-tenant — enterprise phase

## 🌐 Ecosystem-Wide Plans

These plans affect **multiple services** and are coordinated at the ContextUnity level:

| Plan | Services Affected | Priority | Status |
|------|-------------------|----------|--------|
| `high-pydantic-ai-patterns-adoption.md` | Core, Router, Commerce, (Worker, Brain) | 🔴 High | 📋 Week 1-3 |

### Pydantic AI Patterns Adoption

**Scope**: Structured output generation, ModelRetry, Tool Registry, Evals framework

| Phase | Service | What |
|-------|---------|------|
| 1 | **Core** | Add `ModelRetry`, `StructuredOutput` primitives |
| 2-4 | **Router** | Add `structured_generate()`, Tool Registry, Evals |
| 5 | **Commerce** | Refactor Gardener to structured output |
| 9 | **Commerce** | Refactor Matcher to structured output |
| 7 | **Worker** | (Future) MCP Server |
| 8 | **Brain** | (Future) Streaming structured output |

## Component Plans

### ContextCommerce (commerce/) — The PIM

| Plan | Status |
|------|--------|
| `IMPLEMENTATION-ORDER.md` | Master |
| `product-enrichment-pipeline.md` | ✅ Core Done |
| `langgraph-agents.md` | 🔄 Partial |
| `connectors-architecture.md` | 📋 NEW |
| `site-integration-horoshop.md` | 📋 Phase 0 |
| `supplier-admin-config.md` | 📋 Pending |
| `admin-copilot-interface.md` | 📋 Pending |
| `canonical-product-model.md` | 📋 Pending |
| `mcp-apps-integration.md` | 📋 Pending |

### ContextRouter (router/) — The Gateway

| Plan | Status |
|------|--------|
| `IMPLEMENTATION-ORDER.md` | Master |
| `retrieval-architecture.md` | ✅ Active |
| `high-unified-memory-architecture.md` | 📋 Pro |
| `high-plugin-architecture.md` | 📋 Future |
| `high-observability-provenance-tracing.md` | 📋 Active |
| `high-google-voice-personal-assistant.md` | 📋 Pro |
| `mid-multi-instance-scaling.md` | 📋 Future |
| `high-rag-settings-evaluation-framework.md` | 📋 DevTool |
| `low-gcs-fuse-assets.md` | 📋 Infra |
| `high-pro-postgres-memory-suite.md` | 📋 Pro |

### ContextBrain (brain/) — The Memory

| Plan | Status |
|------|--------|
| `IMPLEMENTATION-ORDER.md` | 🔄 Phase 2 |
| `README.md` | Docs |
| `knowledge-architecture.md` | Docs |

### ContextWorker (worker/) — The Jobs

| Plan | Status |
|------|--------|
| `IMPLEMENTATION.md` | ✅ Done |

### ContextCore (core/) — The Contracts

| Plan | Status |
|------|--------|
| `IMPLEMENTATION.md` | 🔄 Active |

## Archive (26 files)

Plans consolidated, deprecated, or deferred. Kept for reference.

## Contributing

1. **gRPC First** — All new inter-service communication must use gRPC
2. **ContextUnit Everywhere** — Trace everything with ContextUnit
3. **ContextToken Required** — Validate permissions on every call
4. **Consolidate, Don't Duplicate** — One plan per concept
5. **Archive, Don't Delete** — Move obsolete to `archive/`

---

**🌟 CONTEXT UNITY — Synergy of all services into unprecedented AI capabilities!**