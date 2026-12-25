---
id: P-306
title: "In-Proc Legacy Test Migration and Cross-Layer Ratchet Burn-Down"
doc_type: contract
status: planned
services:
  - core
  - router
  - brain
  - shield
  - worker
  - forge
release: "0.14"
owners:
  - tests/integration_inproc/
  - tests/integration/
  - tests/contracts/test_architecture_testing_boundaries.py
  - services/brain/tests/
  - services/router/tests/
  - services/forge/tests/
  - .acdd/lint/
  - docs/adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md
  - docs/architecture/testing-standards.md
  - TESTS.md
  - docs/plans/deferred-backlog.md
  - scripts/test_gate_live.py
  - tests/test_test_gate.py
depends_on: []
invariants:
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-UNIT-NO-INTEGRATION-IMPORT"
  - "INV-TEST-UNIT-NO-RAW-GRPC"
---

# In-Proc Legacy Test Migration and Cross-Layer Ratchet Burn-Down

## Outcome and Purpose

Every in-process test enters through a shared transport owner, service suites stop importing
root `tests/integration*` modules, and both ratchets reach zero:

- `LEGACY_UNMIGRATED_ALLOWLIST` (41 files) in
  [`tests/contracts/test_architecture_testing_boundaries.py`](../../tests/contracts/test_architecture_testing_boundaries.py);
- `exclude_paths` of the `INV-TEST-UNIT-*` rules in `.acdd/lint/rules.yaml` (18 cross-layer
  importers and 3 raw-gRPC unit files).

The milestone uses the harnesses where they live today, `tests/integration_inproc/{router,brain}/harness.py`.
It requires no installable package; [P-305](P-305-testing-sdk-and-acdd-lint-guards.md) packages the
settled harnesses afterwards.

## Boundaries

- Migration preserves behavior. Every observable assertion survives; each deleted or moved node id
  is recorded with its replacement in the task proof.
- Production code under `packages/*/src/` and `services/*/src/` stays unchanged. A defect exposed by
  a migrated test goes to [`docs/plans/deferred-backlog.md`](../plans/deferred-backlog.md).
- Harness extensions cover needs of two or more migrated files. Scenario-specific servicers and
  interceptors stay in the test module and are passed in.
- Synchronous `grpc.server` and `grpc.insecure_channel` fixtures are outside
  `INV-TEST-UNIT-NO-RAW-GRPC`.
- Tasks run sequentially. The allowlist ratchet is bidirectional, so each migration task removes
  its own entries from the same contract test, and the tasks share `TESTS.md`.

## Edge cases for every migration task

| Condition | Expected outcome |
| --- | --- |
| File migrated, allowlist entry kept | The contract test fails on a stale entry |
| Server start or test body raises | Server, channel, store, and signing backend are released; the next test starts clean |
| Test asserts denial by the permission interceptor | The real interceptor produces the status; the harness does not bypass it |
| Test needs a corrupted or custom store | The store is injected into the harness; no second server lifecycle appears |
| Migrated file or test is long | It is split only when it covers different topics; line count alone is never a reason to split or reject |
| Tests run in random order or under xdist | Results match a serial run |

---

## Tasks in this milestone

### task: migrate-brain-inproc-legacy-suite

```yaml
task_ref: migrate-brain-inproc-legacy-suite
target: "Move the 15 allowlisted tests/integration_inproc/brain/ files onto BrainHarness, splitting files above the diet ceiling, and add the shared loopback context that serves caller-supplied handlers and interceptors; test_engram_operation_receipts_inproc.py uses BrainHarness with a file-backed store and RouterHarness for its one Router case; test_brain_central_server_inproc.py keeps its production server"
contract_revision: 3
depends_on: []
tags: [default]
scope:
  - tests/integration_inproc/brain/
  - tests/integration_inproc/router/
  - tests/integration_inproc/loopback.py
  - tests/contracts/test_architecture_testing_boundaries.py
  - TESTS.md
status: planned
invariants:
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-DECOMPOSITION-DIET"
acceptance_criteria:
  - "GIVEN the 15 allowlisted Brain files WHEN the migrated suite and the boundary contract test run THEN both pass, no brain/ entry remains in the allowlist, and every pre-migration assertion maps to a passing node id."
  - "GIVEN the shared loopback context WHEN its module is added THEN HARNESS_OWNER_PATHS lists it as the only new owner."
  - "GIVEN a migrated or newly split Brain file WHEN its size is measured THEN the file stays under 350 lines and each test function under 40 lines."
```

### task: migrate-router-and-graph-first-inproc-suite

```yaml
task_ref: migrate-router-and-graph-first-inproc-suite
target: "Move 14 allowlisted Router and Brain composition files onto RouterHarness, BrainHarness, or the existing Shield fixtures: router/test_multi_graph_manifest_inproc.py and root test_auth_stage_b_e2e, test_blackboard_smoke_command, test_braincell_canonical_surface_inproc, test_execute_dispatcher_authorization_inproc, test_graph_first_{composite_boundaries,composite_performance,independent_proof,transport_reuse}, test_router_{interceptor_auth_grpc,trace_projection}, test_runtime_evidence_trace_roundtrip, test_stream_executor_inproc, test_tenant_agent_memory_commands; align the last file with the current CLI credential contract"
contract_revision: 3
depends_on:
  - migrate-brain-inproc-legacy-suite
tags: [default]
scope:
  - tests/integration_inproc/
  - tests/contracts/test_architecture_testing_boundaries.py
  - TESTS.md
  - docs/plans/deferred-backlog.md
status: planned
invariants:
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-DECOMPOSITION-DIET"
acceptance_criteria:
  - "GIVEN the 14 listed files WHEN the migrated suite and the boundary contract test run THEN both pass, their allowlist entries are gone, and every pre-migration assertion maps to a passing node id."
  - "GIVEN a suite that composes Router with Brain or Shield WHEN either service fails to start THEN all started servers stop and the original error reaches the test."
  - "GIVEN the 15 cases of test_tenant_agent_memory_commands that fail before migration WHEN their setup follows the current CLI credential contract THEN 13 pass, and the query and record rows of the default-off gate test keep their assertions as strict xfail linked to a deferred-backlog entry for the missing feature-gate handling in the synapses command group."
```

### task: migrate-shared-transport-inproc-suite

```yaml
task_ref: migrate-shared-transport-inproc-suite
target: "Move the remaining 12 allowlisted files (5 core/, 2 forge/, 1 worker/, and root test_shield_inproc_grpc, test_shield_trace_artifacts_inproc, test_local_supervisor_brain_smoke, test_service_health_projection) onto BrainHarness, existing Shield and Worker fixtures, or the shared loopback context; test_local_supervisor_brain_smoke keeps its production server"
contract_revision: 3
depends_on:
  - migrate-router-and-graph-first-inproc-suite
tags: [default]
scope:
  - tests/integration_inproc/
  - tests/contracts/test_architecture_testing_boundaries.py
  - TESTS.md
status: planned
invariants:
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-DECOMPOSITION-DIET"
acceptance_criteria:
  - "GIVEN the 12 listed files WHEN the migrated suite and the boundary contract test run THEN both pass, the allowlist is empty, and every pre-migration assertion maps to a passing node id."
  - "GIVEN the migrated suites WHEN transport owners are listed THEN the shared loopback context is the only owner added by this milestone and no Shield, Worker, or Forge harness class exists."
```

### task: eliminate-cross-layer-test-imports

```yaml
task_ref: eliminate-cross-layer-test-imports
target: "Give each cross-layer helper one owner on the correct layer: transport-free Engram builders move from tests/integration/brain/engram_test_support.py to services/brain/tests/ while its server and client helpers stay in the integration layer; Postgres cases and backend_contract_source_lifecycle_support.py move to tests/integration/brain/postgres/; Router and Forge transport tests and their gRPC support move to tests/integration_inproc/"
contract_revision: 2
depends_on:
  - migrate-shared-transport-inproc-suite
tags: [default]
scope:
  - services/brain/tests/
  - services/router/tests/
  - services/forge/tests/
  - tests/integration/
  - tests/integration_inproc/
  - .acdd/lint/
  - TESTS.md
status: planned
invariants:
  - "INV-TEST-UNIT-NO-INTEGRATION-IMPORT"
  - "INV-TEST-UNIT-NO-RAW-GRPC"
acceptance_criteria:
  - "GIVEN the INV-TEST-UNIT-NO-INTEGRATION-IMPORT rule without exclude_paths WHEN acdd lint --categories arch --severity error runs THEN it reports no violation."
  - "GIVEN both raw-gRPC rules widened from the tests_unit zone to every service and package suite, without exclude_paths, WHEN the same lint runs THEN it reports no violation, including for services/router/tests/manifest/ and services/forge/tests/support/."
  - "GIVEN a service test that adds a tests.integration import or a grpc.aio.server call WHEN the lint runs THEN it fails with the matching invariant."
  - "GIVEN a mixed SQLite and Postgres module (test_braincell_hash_preflight.py, test_synapse_row_contract.py) WHEN it is split by backend THEN SQLite cases stay in services/brain/tests/, Postgres cases carry the integration_live marker, and no assertion is lost."
```

### task: zero-ratchet-enforcement

```yaml
task_ref: zero-ratchet-enforcement
target: "Remove the empty LEGACY_UNMIGRATED_ALLOWLIST and its legacy-only checks, keep the alias-aware contract test as the single owner of the in-process rule, and reconcile TESTS.md, testing-standards.md, and ADR-0025 with the zero-exclusion state"
contract_revision: 4
depends_on:
  - eliminate-cross-layer-test-imports
tags: [default]
scope:
  - tests/contracts/test_architecture_testing_boundaries.py
  - docs/adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md
  - docs/architecture/testing-standards.md
  - TESTS.md
  - tests/integration/cli/
  - tests/integration/brain/
  - tests/integration/test_router_registration_push_live.py
  - tests/integration_inproc/router/harness.py
  - scripts/test_gate_live.py
  - tests/test_test_gate.py
status: planned
invariants:
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-UNIT-NO-INTEGRATION-IMPORT"
  - "INV-TEST-UNIT-NO-RAW-GRPC"
acceptance_criteria:
  - "GIVEN no legacy allowlist WHEN an in-process test outside HARNESS_OWNER_PATHS calls grpc.aio.server or grpc.aio.insecure_channel directly or through an alias THEN the boundary contract test fails and names the file and line."
  - "GIVEN the reconciled documents WHEN acdd docs check and acdd lint --categories arch,docs --severity error run THEN both pass and no document references the removed allowlist or its test."
  - "GIVEN the live Router gate WHEN it runs THEN it supplies database 15 of the local-dev Redis, the tests use the configured URL unchanged, and database 0 keeps its keys."
  - "GIVEN the live CLI and Redis tests that fail on stale setup WHEN their setup follows the current credential and Redis contracts THEN they pass with their assertions unchanged."
```
