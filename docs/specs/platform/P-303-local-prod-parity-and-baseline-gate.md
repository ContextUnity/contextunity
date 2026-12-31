---
id: P-303
title: Local/Prod Parity Matrix, C0 Feature-Flag Conformance, and Production Performance Baseline Gate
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
release: '0.14'
depends_on:
- R-501
- B-501
- B-502
- B-401
- F-202
- S-302
- S-102
guidance:
  hitl: pro
owners:
- tests/contracts/test_c0_feature_flag_defaults.py
- tests/integration/parity/
- tests/benchmarks/
- docs/architecture/local-prod-parity.md
- TESTS.md
invariants:
- 'INV-C0-FLAG-DEFAULTS: Runtime behavior is controlled exclusively by documented C0 service feature flags with conservative defaults; a conformance test enumerates every flag, asserts its documented default, and fails on any undocumented switch.'
- 'INV-LOCAL-PROD-PARITY-AND-NO-MOCKS: Local (PATH L / SQLite / Huey) and production (PATH T / PostgreSQL / Temporal / S3-MinIO) modes satisfy identical public SDK, CLI, manifest, and security contracts with at least one real cross-service execution per core pillar and zero plaintext-downgrade regressions.'
- 'INV-PERFORMANCE-BASELINE-RECORDED: Cross-service p95 latency, compression savings, and restore baselines are measured on fixed fixtures and recorded; a regression beyond the declared tolerance fails the gate.'
---

# Local/Prod Parity Matrix, C0 Feature-Flag Conformance, and Production Performance Baseline Gate

## Outcome and Purpose

Aggregate release gate in `0.14`. Each earlier milestone already proves its own
`PATH L`/`PATH T` parity for the seam it changes (for example
[W-001](../worker/W-001-worker-actors-registry-and-dual-runtime-parity.md),
[S-101](../shield/S-101-effect-authorization-and-encrypted-offload.md), and
[B-301](../brain/B-301-context-snapshot-backup-and-restore-proof.md)); this milestone
runs the combined no-mocks matrix across all five services, pins every C0
feature-flag default, and records production performance baselines.

The live codebase has no `--phase N` runtime scaffolding, so this milestone
removes none; the flag conformance test keeps phase-derived switches from
appearing. It sits in the `P-30x` band (platform verification, deployment
infrastructure, and release gates).

---

## Tasks in this milestone

### task: c0-feature-flag-default-conformance

```yaml
task_ref: c0-feature-flag-default-conformance
target: "Add a contract test that enumerates every C0 service feature flag, asserts its documented default, and rejects undocumented or phase-derived runtime switches"
contract_revision: 3
depends_on:
  - R-501
  - B-501
  - S-302
tags: [default]
scope:
  - tests/contracts/test_c0_feature_flag_defaults.py
  - docs/architecture/local-prod-parity.md
status: planned
invariants:
  - "INV-C0-FLAG-DEFAULTS"
acceptance_criteria:
  - "GIVEN the router.yml, brain.yml, shield.yml, worker.yml, and forge.yml C0 schemas WHEN the conformance test runs THEN every flag has a documented default matching the schema, and a new flag without documentation or a phase-derived switch fails the test."
```

### task: path-l-path-t-no-mocks-parity-matrix

```yaml
task_ref: path-l-path-t-no-mocks-parity-matrix
target: "Run and record the cross-service no-mocks PATH L / PATH T parity matrix over Forge, WorkerTestMan, Brain _doc, Execution Trace/UDB, ContextProjection, ContextSeed/Registry, ContextSnapshot restore, tenant retirement, and ADR-0015 ciphertext boundaries"
contract_revision: 3
depends_on:
  - c0-feature-flag-default-conformance
  - B-502
  - B-401
  - F-202
  - S-102
tags: [default]
scope:
  - tests/integration/parity/
  - TESTS.md
status: planned
invariants:
  - "INV-LOCAL-PROD-PARITY-AND-NO-MOCKS"
acceptance_criteria:
  - "GIVEN live PATH L (SQLite/Huey) and PATH T (PostgreSQL/Temporal/MinIO) environments WHEN the matrix runs Forge -> WorkerTestMan -> Brain _doc -> Trace/UDB, ContextProjection, ContextSeed/Registry, ContextSnapshot restore, tenant retirement, and Shield ADR-0015 paths THEN both modes return identical public contract results with zero plaintext external writes."
```

### task: production-performance-baselines

```yaml
task_ref: production-performance-baselines
target: "Measure and record cross-service p95 latency, compression savings, and restore baselines on fixed fixtures with a regression tolerance gate"
contract_revision: 1
depends_on:
  - path-l-path-t-no-mocks-parity-matrix
tags: [default]
scope:
  - tests/benchmarks/
  - docs/architecture/local-prod-parity.md
status: planned
invariants:
  - "INV-PERFORMANCE-BASELINE-RECORDED"
acceptance_criteria:
  - "GIVEN fixed CP-9/CP-10 fixtures WHEN baselines run on PATH T THEN p95 latency, TOON/EngramIndex savings, and ContextSnapshot restore time are recorded, and a later run beyond the declared tolerance fails the gate."
```
