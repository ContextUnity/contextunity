# Phase 0 Codebase Inspection Audit

> Historical snapshot from 2026-05-18. It records what the Phase 0 audit saw;
> it is not a current code map. View/Workshop were later replaced by Forge, and
> current inspection guidance is in `docs/testing/codebase_inspection.md`.

**Date:** 2026-05-18
**Context:** CU-235 — Actual codebase inspection checklist

## 1. Scope & Findings

The codebase was scanned against the checklist that existed at the time.

### 1.1 Service Paths
* **Router**: `services/router/`
* **Brain**: `services/brain/`
* **Worker**: `services/worker/`
* **Shield**: `services/shield/`
* **View (Dashboard/MCP)**: `services/view/`
* **Zero**: Completely purged from the ecosystem (verified via recent decommissioning).

### 1.2 DB Models & Migrations
* **Brain**: Vector/Knowledge Graph store uses Alembic migrations at `services/brain/migrations/`.
* **View**: Django ORM models and migrations located at `services/view/src/contextunity/view/migrations/`.

### 1.3 Proto Contracts
* All gRPC definitions reside centrally in `packages/core/protos/`.
* Discovered protos: `admin.proto`, `shield.proto`, `brain.proto`, `contextunit.proto`, `worker.proto`, `router.proto`.

### 1.4 Tests & CI
* Extensive unit and integration tests found per-service under `services/<service>/tests/` and `packages/core/tests/`.
* Substantial anchors include security, token serialization, Cortex memory injection, and manifest validation.

### 1.5 Manifest Compiler Implementation
* The `Cortex` component is physically located at `services/router/src/contextunity/router/cortex/`.
* Test coverage for compiler features (fanout compiler, cycle detection, memory injection, manifest validation) is present under `services/router/tests/unit/cortex/`.

### 1.6 Local Bootstrap / CLI State
* Found `docker-compose.yml` in the root `contextunity/` directory managing local service orchestration.
* Pyproject configuration is split via workspaces in `pyproject.toml` (uv workspace setup).

### 1.7 Security Boundaries & Shortcuts
* `Shield` acts as the firewall intercepting gRPC streams, handling ContextToken logic and Ed25519 signatures.
* **Shortcut noted**: Some local development test setups might still be relying on `HmacBackend` fallback or `redis.enabled: false` shortcuts. Needs review in Phase 1 when strict policy enforcement is required.

## 2. Open Questions for Phase 1

1. **Vault Transition**: Where will `PgSecretStore` migrations reside once implemented for Shield, since Shield currently lacks a database schema?
2. **Cortex Boundaries**: Should `Cortex` manifest compilation be separated from the Router core as a standalone package inside `packages/`, or stay deeply coupled in `services/router/src/contextunity/router/cortex/`?
3. **View Expansion**: How will Forge/Workshop additions map to `services/view` vs independent services?

## 3. Conclusion

The codebase matches the structural mapping expectations. We are cleared to proceed with the planned Phase 1 architectural and refactoring work (like CU-267 Router Tools Consolidation).
