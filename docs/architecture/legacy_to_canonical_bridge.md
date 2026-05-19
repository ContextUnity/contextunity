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
| `contextunity/services/zero/` / ContextZero | Existing implementation source (currently living as `router/cortex/privacy/`) | **RouterShadower** (`router/cortex/shadower/`) |
| `contextunity/services/view/` / ContextView | Existing dashboard source | **ContextForge Forge Mode** |
| `contextunity/services/workshop/` / ContextWorkshop | Existing development/MCP source | **ContextForge Lab Mode + Forge shared** |
| `knowledge_nodes` | Legacy Brain knowledge table | **BrainCell** / `cells` |
| `taxonomy_path` | Legacy BrainCell scope column | **`scope_path`** |
| `agent_experiences` | Legacy Q-value learning-trace table | **BrainSynapse** / `synapses` |
| `blackboard_records` | Legacy Blackboard storage table | **Blackboard** / `blackboard` |
| `knowledge_edges` | Legacy KG relation table | **CellEdges** / `cell_edges` |
| `agent_traces` | Legacy trace/provenance table | **Event Journal** / `event_journal` |
| `HmacBackend`, `SessionTokenBackend`, `ServicePermissionInterceptor`, `shield.secrets`, `shield.signing`, `shield.firewall` | Existing Shield/security primitives | **ShieldVault / ShieldCipher / ShieldSigner / ShieldSentry** (during Phase 6 preflight) |

---

## 2. Verified Implementation Paths

During the Phase 0 audit, the following critical code paths were identified as explicitly relying on the legacy nomenclature. These files will be the primary targets during Phase 1 refactoring and Alembic/Django database migrations.

### Data Storage & Tables (`knowledge_nodes`, `taxonomy_path`, `agent_traces`)
* `contextunity/extensions/commerce/src/contextunity/commerce/harvester/migrations/0006_init_brain_schema.py`
* `contextunity/services/router/src/contextunity/router/modules/providers/storage/postgres/store.py`
* `contextunity/services/router/src/contextunity/router/modules/providers/storage/postgres/models.py`
* `contextunity/services/view/src/contextunity/view/data/brain_db/knowledge.py`
* `contextunity/services/view/src/contextunity/view/data/brain_db/traces.py`
* `contextunity/services/view/src/contextunity/view/data/brain_db/agents.py`

### Services & Infrastructure (`ContextZero`, `ContextView`, `ContextWorkshop`)
* `contextunity/infrastructure/scripts/start_contextunity_services.sh`
* `contextunity/infrastructure/ansible/inventory/group_vars/all/vars.yml`
* `contextunity/infrastructure/pulumi/Pulumi.dev.yaml.example`
* `contextunity/services/view/` (Django Admin Dashboard)
* `contextunity/services/workshop/` (MCP Server / IDE logic)
* `contextunity/packages/core/src/contextunity/core/exceptions.py` (Error definitions referencing `Zero`)
* `contextunity/website/src/content/docs/zero.mdx` (Astro documentation)

---

## 3. Phase 1 Migration Implications

The findings listed above have direct implications for Phase 1 execution:

1. **Database Migrations (The Storage Reset):**
   * Phase 1 must contain specific SQL migrations (Alembic/Django) to rename `knowledge_nodes` to `cells`, `knowledge_edges` to `cell_edges`, and `agent_traces` to `event_journal`.
   * Column renaming: `taxonomy_path` must become `scope_path`.
   * Data preservation vs. Reset: Phase 1 documentation must state whether the data within these tables will be migrated safely or simply dropped and recreated (given that Phase 1 represents a "reset").

2. **Codebase Structural Refactoring:**
   * `contextunity/services/view/` and `contextunity/services/workshop/` will be conceptually merged/re-classified as modes within `ContextForge`. Code directories do not necessarily need to be merged immediately, but the documentation, environment variables (e.g., `START_VIEW`), and Ansible roles must reflect the canonical name `ContextForge` over time.
   * `ContextZero` infrastructure remnants must be fully purged. The transitional `router/cortex/privacy/` module must be explicitly renamed to `router/cortex/shadower/` to align with the RouterShadower canonical role.

3. **Continuous Integration:**
   * Any change to `packages/core/protos/` to reflect these renames will require immediate regeneration of stubs via `uv run scripts/build_protos.py` to prevent cascading CI failures.
