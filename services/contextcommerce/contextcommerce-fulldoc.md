# ContextCommerce — Full Documentation

**Domain Platform of ContextUnity**

ContextCommerce provides the commerce domain surface for ContextUnity: product catalog operations, ingestion/normalization pipelines, enrichment integration points, and service-facing APIs used by Router, Worker, and project deployments.

---

## Overview

ContextCommerce is intentionally project-agnostic and focuses on reusable domain capabilities:

1. **Catalog and PIM APIs** — product/category CRUD and editorial workflows
2. **Harvester Pipelines** — supplier/source ingest, transform, and normalization
3. **Sync Orchestration Hooks** — channel synchronization adapters and workflows
4. **Wiki/Knowledge Metadata** — brand/technology snippets for enrichment context
5. **Service Integration Contracts** — stable boundaries for Router/Worker/Brain

---

## Core Boundaries

- **What belongs here**
  - Generic commerce domain logic
  - Data model and API contracts
  - Reusable sync/ingest primitives
- **What does not belong here**
  - Project-specific rules or naming
  - Tenant/business custom logic
  - Project deployment playbooks (move to `cu-projects/<project>/`)

---

## Runtime Architecture

Primary areas in `services/contextcommerce/src/`:

- `catalogue/` - canonical product and category domain models
- `pim/` - PIM UI views and API endpoints
- `harvester/` - source fetching, transformation, and import execution
- `modules/sync/` - channel synchronization workflows/adapters
- `wiki/` - lightweight metadata/snippet models for brand/technology context
- `mcp/` - MCP server entry points for tool-level integrations

---

## Integration Contracts

- **ContextRouter**: calls tools/workflows for enrichment/matching and orchestration
- **ContextWorker**: executes long-running workflows and schedules
- **ContextBrain**: stores and queries semantic/taxonomy knowledge through service boundaries
- **ContextCore**: supplies ContextUnit/ContextToken contracts and generated service interfaces

---

## Configuration and Safety

- Configuration is loaded through service config entry points (no ad-hoc env loading in business code).
- Project-specific resource paths are injected through explicit env vars and infrastructure start scripts.
- Security and authorization checks must remain explicit at service boundaries.

---

## Migrations

- **Squashed migrations**: `catalogue` uses squashed migration files (e.g. `0001_initial_squashed_0033_...`, `0034_i18n_squashed_0040_...`). **Delete old migrations after applying** — once the squashed migration has been applied in all environments, you can remove the old migration files it replaces (listed in the `replaces` attribute).
- Run: `uv run python manage.py migrate` from the service root.

---

## Migrated Service Notes (from retired `services/contextcommerce/docs/`)

- **PostgreSQL search migration**
  - migration and index rollout should be idempotent
  - backward-compatible query behavior must be preserved during rollout
  - performance baseline capture is required before/after migration

---

## Documentation Policy

- `contextcommerce-fulldoc.md` is the canonical in-repo service reference.
- Doc-site pages under `docs/commerce/` remain user-facing documentation.
- Project-specific implementation details must live under `cu-projects/<project>/`.

---

*Last updated: February 2026*
