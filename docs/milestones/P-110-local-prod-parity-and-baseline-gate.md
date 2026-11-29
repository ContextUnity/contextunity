---
id: P-110
title: "Local/Prod Parity, Phase-Scaffold Cleanup, and Production Performance Baseline Gate"
doc_type: contract
status: planned
services:
  - core
  - cli
  - router
  - brain
  - shield
  - worker
  - forge
release: "0.14"
owners:
  - packages/core/src/contextunity/core/
  - packages/cli/src/contextunity/cli/
  - services/
depends_on:
  - R-501
  - B-501
  - B-502
  - B-402
  - F-202
  - S-302
  - S-102
invariants:
  - "INV-NO-PHASE-FLAGS: Runtime behavior is controlled exclusively by documented C0 service feature flags (all conservative/default-false where required); all temporary --phase N CLI/runtime development scaffolding is removed."
  - "INV-LOCAL-PROD-PARITY-AND-NO-MOCKS: Local (PATH L / SQLite) and production (PATH T / PostgreSQL / S3-MinIO) modes satisfy identical public SDK, CLI, manifest, security, and p95 baseline contracts with at least one real cross-service E2E execution across every core pillar and zero plaintext-downgrade regressions."
---

# Local/Prod Parity, Phase-Scaffold Cleanup, and Production Performance Baseline Gate

## Outcome and Purpose

Platform stabilization and production parity verification gate in `0.14` (`CP-10B` M09/M10): remove all temporary `--phase N` development scaffolding from CLI/runtime while preserving stable C0 service feature flags, verify cross-service `p95` latency and compression/restore baselines (`CP-9`/`CP-10`), execute the no-mocks cross-service E2E matrix (`Forge -> MCP/CLI -> WorkerTestMan -> Brain _doc -> Execution Trace + UDB` and `ContextProjection` / `ContextSeed` / `Registry` / `ContextSnapshot` / `ADR-0015` ciphertext boundaries), and prove `PATH L` / `PATH T` parity across all five services.

---

## Tasks in this milestone

### task: remove-phase-scaffolding-and-prove-prod-parity

```yaml
task_ref: remove-phase-scaffolding-and-prove-prod-parity
target: "Remove --phase N development scaffolding, assert exact C0 feature-flag defaults, record production p95 performance baselines, and prove end-to-end PATH L / PATH T no-mocks parity"
contract_revision: 2
depends_on:
  - R-501
  - B-501
  - B-502
  - B-402
  - F-202
  - S-302
  - S-102
tags: [default]
scope:
  - packages/core/src/contextunity/core/
  - packages/cli/src/contextunity/cli/
  - services/router/src/contextunity/router/
  - services/brain/src/contextunity/brain/
  - services/worker/src/contextunity/worker/
  - services/shield/src/contextunity/shield/
  - services/forge/src/contextunity/forge/
  - tests/
status: planned
invariants:
  - "INV-NO-PHASE-FLAGS"
  - "INV-LOCAL-PROD-PARITY-AND-NO-MOCKS"
acceptance_criteria:
  - "GIVEN the platform codebase WHEN searched for --phase N runtime branches THEN zero phase-derived switches remain and every capability resolves its documented default-safe C0 service config key."
  - "GIVEN end-to-end PATH L (SQLite/Huey) and PATH T (PostgreSQL/Temporal/MinIO) no-mocks suites WHEN executed across Forge->WorkerTestMan->Brain _doc->Trace/UDB, ContextProjection, ContextSeed/Registry, ContextSnapshot restore, Tenant Retirement, and Shield ADR-0015 boundaries THEN all gates and p95 latency/savings baselines pass with zero plaintext-downgrade regressions."
subtasks:
  - subtask_ref: strip-phase-scaffolding-and-flag-audit
    title: "Remove legacy --phase N CLI/runtime flags and add conformance assertions over all C0 service feature-flag defaults"
  - subtask_ref: cross-service-1-0-parity-and-baselines-proof
    title: "Execute and record the live no-mocks PATH L / PATH T parity matrix and production p95 performance baselines"
```
