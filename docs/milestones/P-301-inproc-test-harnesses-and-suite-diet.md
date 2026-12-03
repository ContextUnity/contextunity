---
id: P-301
title: Declarative in-process test harnesses and test-suite diet
doc_type: contract
status: planned
services:
  - router
  - brain
release: "0.6"
owners:
  - tests/integration_inproc/router/harness.py
  - tests/integration_inproc/brain/harness.py
  - docs/architecture/testing-standards.md
  - TESTS.md
invariants:
  - "INV-TEST-INPROC-HARNESS: In-process tests across Router and Brain utilize cohesive domain harnesses (RouterHarness, BrainHarness) encapsulating ephemeral gRPC servers, channels, and token minting, reducing procedural test boilerplate by > 70%."
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY: Domain test harnesses never swallow scenario assertions; test functions retain full ownership of observable contract validations and status code assertions."
  - "INV-TEST-CANONICAL-FIXTURES: Shared protobuf payloads, registration bundles, and traces are generated through typed builders and canonical fixtures rather than inlined dictionaries in test bodies."
  - "INV-TEST-DECOMPOSITION-DIET: Test files this milestone migrates or decomposes in tests/integration_inproc/ end under 350 lines each with single-responsibility tests under the 40-line per-test ceiling; remaining files over 350 lines are listed in TESTS.md as the follow-up diet list."
depends_on: []
---

# Declarative in-process test harnesses and test-suite diet

## Outcome and purpose

Establish cohesive, typed `<Domain>Harness` implementations for Router and Brain within `tests/integration_inproc/`, eradicating repetitive procedural plumbing, socket setup, and monolithic test file sprawl.

### Current Reality & Deficiencies

While ContextUnity correctly recognized the value of in-process testing (`tests/integration_inproc/` over ephemeral loopback `127.0.0.1:0`), the implementation suffers from severe architectural fragmentation:
1. **Ad-hoc Plumbing Duplication**: Instead of shared domain harnesses, individual test files declare their own server lifecycles (`_inproc_router_addr`), local stub closures (`_register_manifest`), and repetitive token minting (`_allow_execute_node_token`).
2. **Monolithic Test Sprawl**: Due to lack of high-level harnesses, files in `tests/integration_inproc/` have grown into unmaintainable monoliths:
   - `test_engram_consolidation_inproc.py`: 973 lines
   - `test_router_inproc_grpc.py`: 830 lines (first 270 lines are pure setup and mock declarations)
   - `brain/test_engram_operation_receipts_inproc.py`: 793 lines
   - `test_graph_first_retrieval_contract.py`: 700 lines
3. **Plumbing Leaks into Test Bodies**: Concrete test functions interleave low-level channel manipulation (`grpc.aio.insecure_channel`), Protobuf envelope packaging, and 20-line `TokenBuilder` invocations, obscuring the behavioral contract under test.

### Target Architecture

This milestone implements the **Production Seam Test** pattern governed by [`docs/architecture/testing-standards.md`](../architecture/testing-standards.md):
- **`RouterHarness`**: Owns `DispatcherService`, in-memory Redis, ephemeral gRPC port allocation, registration bundle builder, and preset client authentication (`harness.client(role="executor")`).
- **`BrainHarness`**: Owns `BrainService`, in-memory SQLite store, blackboard read/write wrappers, and tenant-isolated authentication tokens.
- **Decomposition**: Reduces every test file this milestone migrates or decomposes to < 350 lines and individual `def test_*` functions to < 40 lines. About twenty other files in `tests/integration_inproc/` exceed 350 lines; this milestone lists them in `TESTS.md` and does not claim to shrink them.

This milestone sits in the `P-30x` platform verification band; it changes tests and test documentation only.

---

## Tasks in this milestone

### task: router-inproc-harness-and-registration-builder

```yaml
task_ref: router-inproc-harness-and-registration-builder
target: Implement RouterHarness in tests/integration_inproc/router/harness.py encapsulating ephemeral gRPC server setup, in-memory Redis, registration bundle builder, and typed client authentication, migrating test_router_inproc_grpc.py
contract_revision: 1
depends_on: []
scope:
  - tests/integration_inproc/router/harness.py
  - tests/integration_inproc/test_router_inproc_grpc.py
  - tests/integration_inproc/test_router_platform_tools_inproc.py
  - tests/integration_inproc/test_router_registration_push.py
status: planned
subtasks:
  - subtask_ref: router-harness-core
    title: "Implement RouterHarness with ephemeral gRPC server lifecycle (127.0.0.1:0), RouterPermissionInterceptor, and in-memory Redis dictionary backend"
  - subtask_ref: registration-bundle-builder
    title: "Implement typed ManifestBundleBuilder providing valid default registration payloads with declarative mutators"
  - subtask_ref: router-client-auth-presets
    title: "Implement typed token minting presets on RouterHarness (role='executor', role='admin', role='read_only') eliminating repetitive TokenBuilder calls"
  - subtask_ref: migrate-router-inproc-grpc-tests
    title: "Refactor test_router_inproc_grpc.py to use RouterHarness, removing local mock classes and reducing file from 830 lines to < 250 lines"
```

#### Acceptance

1. `RouterHarness` boots `DispatcherService` with full permission interceptors on dynamic port `127.0.0.1:0` in < 20ms and cleanly tears down on fixture exit.
2. `ManifestBundleBuilder` produces valid ContextUnit payloads with automatic registration bundle hashing.
3. `tests/integration_inproc/test_router_inproc_grpc.py` line count drops from 830 lines to < 250 lines with 100% assertion parity.
4. Zero raw `grpc.aio.insecure_channel` or manual `TokenBuilder.mint_root` invocations remain in migrated test files.

---

### task: brain-inproc-harness-and-blackboard-unification

```yaml
task_ref: brain-inproc-harness-and-blackboard-unification
target: Implement BrainHarness in tests/integration_inproc/brain/harness.py encapsulating in-process Brain gRPC server, in-memory SQLite store, tenant token presets, and canonical trace factories
contract_revision: 1
depends_on: []
scope:
  - tests/integration_inproc/brain/harness.py
  - tests/integration_inproc/test_brain_blackboard_inproc_grpc.py
  - tests/integration_inproc/test_brain_synapses_inproc_grpc.py
  - tests/integration_inproc/test_brain_read_bulkhead_inproc.py
status: planned
subtasks:
  - subtask_ref: brain-harness-core
    title: "Implement BrainHarness with ephemeral gRPC server lifecycle (127.0.0.1:0), in-memory SQLite backend, and BrainPermissionInterceptor"
  - subtask_ref: brain-token-and-tenant-presets
    title: "Provide multi-tenant token factories (tenant='tenant-a', tenant='tenant-b') and permission presets (role='writer', role='reader')"
  - subtask_ref: migrate-brain-blackboard-synapse-tests
    title: "Refactor test_brain_blackboard_inproc_grpc.py and test_brain_synapses_inproc_grpc.py to drive operations through BrainHarness"
```

#### Acceptance

1. `BrainHarness` supports multi-tenant isolation testing with deterministic tenant tokens without manual HMAC key management.
2. In-process Brain operations execute without disk SQLite writes using in-memory connections.
3. Migrated Brain test files contain zero repetitive server spawning context managers.

---

### task: engram-and-retrieval-test-decomposition

```yaml
task_ref: engram-and-retrieval-test-decomposition
target: Decompose monolithic 973-line test_engram_consolidation_inproc.py and 700-line test_graph_first_retrieval_contract.py into domain modules under 350 lines each
contract_revision: 1
depends_on:
  - router-inproc-harness-and-registration-builder
  - brain-inproc-harness-and-blackboard-unification
scope:
  - tests/integration_inproc/router/test_engram_consolidation_inproc.py
  - tests/integration_inproc/test_graph_first_retrieval_contract.py
  - tests/integration_inproc/router/engram/
  - tests/integration_inproc/retrieval/
status: planned
subtasks:
  - subtask_ref: decompose-engram-consolidation
    title: "Split 973-line test_engram_consolidation_inproc.py into focused domain modules: pipeline_steps.py, persistence.py, and error_recovery.py"
  - subtask_ref: decompose-retrieval-contract
    title: "Split 700-line test_graph_first_retrieval_contract.py into scoping.py, traversal.py, and ranking.py"
  - subtask_ref: unify-shared-engram-fixtures
    title: "Replace duplicate trace and cell injection heredocs with shared canonical fixtures from trace_terminal_harness.py"
```

#### Acceptance

1. Every file produced from `router/test_engram_consolidation_inproc.py` and `test_graph_first_retrieval_contract.py` stays under 350 lines.
2. Every individual `def test_*` function is under 40 lines and verifies a single contract invariant.
3. Full test coverage and exact assertion behavior are preserved with zero skipped tests.

---

### task: test-architecture-guard-and-documentation-reconciliation

```yaml
task_ref: test-architecture-guard-and-documentation-reconciliation
target: Add static architecture conformance test in tests/contracts/ enforcing harness boundaries and update TESTS.md and docs
contract_revision: 1
depends_on:
  - engram-and-retrieval-test-decomposition
scope:
  - tests/contracts/test_architecture_testing_boundaries.py
  - docs/architecture/testing-standards.md
  - TESTS.md
status: planned
subtasks:
  - subtask_ref: architecture-boundary-guard
    title: "Author static AST scanner in tests/contracts/ asserting that test files in tests/integration_inproc/ do not instantiate raw grpc.aio.server or call grpc.aio.insecure_channel directly"
  - subtask_ref: docs-reconciliation
    title: "Update docs/architecture/testing-standards.md and TESTS.md catalog with production coordinates of RouterHarness and BrainHarness"
```

#### Acceptance

1. `test_architecture_testing_boundaries.py` fails closed if any test in `tests/integration_inproc/` bypasses domain harnesses to spawn raw gRPC servers or channels.
2. Documentation in `TESTS.md` and `docs/architecture/testing-standards.md` accurately reflects all available domain harnesses and authoring standards, and `TESTS.md` lists the remaining `tests/integration_inproc/` files over 350 lines.
