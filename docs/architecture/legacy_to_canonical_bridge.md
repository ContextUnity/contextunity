# Legacy-to-Canonical Codebase Bridge

**Status:** Verified
**Phase:** 0 (Preflight)
**Related Milestone:** 03 — Legacy-to-canonical codebase bridge exists
**Target:** Phase 1 (Breaking Storage Reset)

## Overview

This document maps the legacy terminology and service names—currently existing as hardcoded strings, database tables, and service directories in the ContextUnity codebase—to the canonical "Agentic Swarm Ecosystem" doctrine adopted in Phase 0.

Because Phase 1 will execute a **Breaking Storage Reset** and codebase realignment, this map serves as the single source of truth for tracking what needs to be renamed, dropped, or migrated. It prevents "ghost code" from surviving the transition and provides clear instructions for database migration scripts.

Public prose and documentation should avoid using the legacy names found in the left column, except when explicitly referring to the current, unmigrated implementation.

---

## 1. Mapped Vocabulary and Code Paths

The following table categorizes verified legacy entities currently active in the codebase and maps them to their target canonical definitions.

| Current path / term | Classification | Canonical target before CP-1 |
| --- | --- | --- |
| `contextunity/services/zero/` / ContextZero | **Done (2026-07-04)** — renamed `router/cortex/privacy/` → `router/cortex/shadower/`; internal imports, `pyproject.toml` `[privacy]` extra → `[shadower]`, Shield cross-references, and Griffe API docs updated | **RouterShadower** (`router/cortex/shadower/`) |
| `contextunity/services/view/` / ContextView | **Removed** — merged into `services/forge` (Forge Mode) | **ContextForge Forge Mode** |
| `contextunity/services/workshop/` / ContextWorkshop | **Removed** — merged into `services/forge` (Lab Mode) | **ContextForge Lab Mode + Forge shared** |
| `knowledge_nodes` | **Done (2026-07-04)** — CP-1a breaking preflight rename applied (Postgres + SQLite), verified against a live populated database | **BrainCell** / `cells` |
| `taxonomy_path` | **Done (2026-07-04)** — column rename applied by the same preflight | **`scope_path`** |
| `agent_experiences` | **Done (2026-07-04)** — CP-1a preflight rename applied | **BrainSynapse** / `synapses` |
| `blackboard_records` | **Done (2026-07-04)** — CP-1a preflight rename applied | **Blackboard** / `blackboard` |
| `knowledge_edges` | **Done (2026-07-04)** — CP-1a preflight rename applied | **CellEdges** / `cell_edges` |
| `knowledge_aliases` | **Done (2026-07-04)** — CP-1a preflight rename applied (not previously listed here) | **CellAliases** / `cell_aliases` |
| `agent_traces` | **Done (2026-07-04)** — CP-1a preflight rename applied; Event Journal v0 columns (`event_id`, `event_type`, `severity`, `status`, `payload`, `source_refs`) added in the same migration | **Event Journal** / `event_journal` |
| `HmacBackend`, `SessionTokenBackend`, `ServicePermissionInterceptor`, `shield.secrets`, `shield.signing`, `shield.firewall` | Existing Shield/security primitives | **ShieldVault / ShieldCipher / ShieldSigner / ShieldSentry** (during Phase 6 preflight) |

Done 2026-07-04: the `AdminGetKnowledgeNodes` gRPC/proto name was renamed to `AdminGetCells`; generated stubs and internal callers now use the canonical wire name.

---

## 2. Verified Implementation Paths

During the Phase 0 audit, the following critical code paths were identified as explicitly relying on the legacy nomenclature. These files will be the primary targets during Phase 1 refactoring and Alembic/Django database migrations.

### Data Storage & Tables (`knowledge_nodes`, `taxonomy_path`, `agent_traces`) — renamed 2026-07-04
* `contextunity/extensions/commerce/src/contextunity/commerce/harvester/migrations/0006_init_brain_schema.py` — historical Django migration; legacy names are expected here and are not renamed (migrations are frozen history)
* ~~`contextunity/services/router/src/contextunity/router/modules/providers/storage/postgres/store.py`~~ — **removed 2026-07-04**: this was a second, disconnected DDL schema duplicating Brain's canonical `cells` ownership, never reachable via `ComponentFactory` (no `sink: postgres` registration existed), zero test coverage
* ~~`contextunity/services/router/src/contextunity/router/modules/providers/storage/postgres/models.py`~~ — removed with the rest of that package
* ~~`services/view/.../brain_db/*`~~ — removed; Forge uses Brain Admin gRPC (`services/forge/data/brain_admin_client.py`)

### Services & Infrastructure (`ContextZero`, `ContextView`, `ContextWorkshop`)
* `contextunity/infrastructure/scripts/start_contextunity_services.sh`
* `contextunity/infrastructure/ansible/inventory/group_vars/all/vars.yml`
* `contextunity/infrastructure/pulumi/Pulumi.dev.yaml.example`
* `contextunity/services/forge/` (ContextForge — Forge Mode dashboards + Lab Mode + unified MCP)
* `contextunity/packages/core/src/contextunity/core/exceptions.py` (Error definitions referencing `Zero`)
* `contextunity/website/src/content/docs/zero.mdx` (Astro documentation)

---

## 3. Phase 1 Migration Implications

The findings listed above have direct implications for Phase 1 execution:

1. **Database Migrations (The Storage Reset) — done 2026-07-04:**
   * `services/brain/storage/postgres/schema.py` and `sqlite/schema.py` carry an idempotent preflight rename (`build_preflight_rename_sql()` / `apply_preflight_renames()`) that converts a pre-CP-1 database to canonical names on next startup; `services/brain/migrations/versions/0009_cp1_storage_reset.py` mirrors the same rename in the historical Alembic chain.
   * Data preservation: verified against a live populated Postgres database — data survives the rename, RLS stays enforced, and a migrated database is index/constraint-identical to a freshly created canonical one. This is a rename in place, not a drop/recreate.

2. **Codebase Structural Refactoring — done 2026-07-04:**
   * `services/view/` and `services/workshop/` are **merged into `services/forge/`** (complete). Ansible, CLI, and docs reference ContextForge.
   * The transitional `router/cortex/privacy/` module is renamed to `router/cortex/shadower/`, aligning with the RouterShadower canonical role. Internal imports, the `pyproject.toml` `[privacy]` → `[shadower]` extra, Shield's cross-service references, and the Griffe-generated API docs are all updated.

3. **Continuous Integration:**
   * The `AdminGetKnowledgeNodes` → `AdminGetCells` proto/RPC rename is complete; `packages/core/protos/brain.proto` and generated stubs were regenerated on 2026-07-04.
