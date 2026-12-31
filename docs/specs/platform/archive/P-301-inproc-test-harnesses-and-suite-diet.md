---
id: P-301
title: Declarative in-process test harnesses and test-suite diet
doc_type: contract
status: completed
services:
- router
- brain
release: '0.6'
owners:
- tests/integration_inproc/router/harness.py
- tests/integration_inproc/brain/harness.py
- docs/architecture/testing-standards.md
- TESTS.md
invariants:
- 'INV-TEST-INPROC-HARNESS: In-process tests across Router and Brain utilize cohesive domain harnesses (RouterHarness, BrainHarness) encapsulating ephemeral gRPC servers, channels, and token minting, reducing procedural test boilerplate by > 70%.'
- 'INV-TEST-HARNESS-ASSERTION-INTEGRITY: Domain test harnesses never swallow scenario assertions; test functions retain full ownership of observable contract validations and status code assertions.'
- 'INV-TEST-CANONICAL-FIXTURES: Shared protobuf payloads, registration bundles, and traces are generated through typed builders and canonical fixtures rather than inlined dictionaries in test bodies.'
- 'INV-TEST-DECOMPOSITION-DIET: Test files this milestone migrates or decomposes in tests/integration_inproc/ end under 350 lines each with single-responsibility tests under the 40-line per-test ceiling; remaining files over 350 lines are listed in TESTS.md as the follow-up diet list.'
depends_on: []
closure:
  status: completed
  closed_at: 2026-12-19T15:08:10.209Z
  target_base: main
  target_base_commit: eae3845bb6f25df91d35b6fa4a5665578185e3a2
  task_receipts:
    brain-inproc-harness-and-blackboard-unification:
      run_id: P-301-20261215180231-3238244-1
      node_cursor: root:brain-inproc-harness-and-blackboard-unification.deliver
      gate_id: deliver
      worker_id: reviewer-brain-p301-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 5c12919efeb4a8f2f42e05a005473dced121ac42
      committed_oid: 68165d7c0239af4fcb212fa3b7e3d7bbbce9fdc2
      accepted_at: 2026-12-15T19:06:42.822Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
    engram-and-retrieval-test-decomposition:
      run_id: P-301-20261215180231-3238244-1
      node_cursor: root:engram-and-retrieval-test-decomposition.deliver
      gate_id: deliver
      worker_id: reviewer-decomp-p301-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: ed61955f9cd5de250d98b19b9e1a73d177dc2d0d
      committed_oid: 5907c5ef99596175b10f8dcb695bc0f879c8f222
      accepted_at: 2026-12-15T19:33:37.030Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
    router-inproc-harness-and-registration-builder:
      run_id: P-301-20261215180231-3238244-1
      node_cursor: root:router-inproc-harness-and-registration-builder.deliver
      gate_id: deliver
      worker_id: reviewer-router-p301-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 229f042e5a974eb49f5a2412ebc2533319ffd7d9
      committed_oid: 592b3318b94c8f1dac7370ccefb125259683a758
      accepted_at: 2026-12-15T19:15:23.957Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
    test-architecture-guard-and-documentation-reconciliation:
      run_id: P-301-20261215180231-3238244-1
      node_cursor: root:test-architecture-guard-and-documentation-reconciliation.deliver
      gate_id: deliver
      worker_id: reviewer-guard-p301-1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 43f0bbd9fdee944f43e5bdbe682f606f9d317515
      committed_oid: 97500ad9a64f3a908b9e7e5506cbef2d398a8df6
      accepted_at: 2026-12-15T19:48:10.739Z
      rollup:
        verified_invariants:
          applicable: []
          verified: []
  rollup:
    verified_invariants:
      applicable: []
      verified: []
    decisions:
    - |-
      P-301 Architectural Blueprint Decisions (architect-p301-1)

      1. Layered Reuse of Canonical Fixtures vs. In-Place Rewrite (INV-SINGLE-OWNER):
      - Option A (Chosen): Compose RouterHarness (tests/integration_inproc/router/harness.py) and BrainHarness (tests/integration_inproc/brain/harness.py) atop existing autouse inproc_auth_env, TokenBuilder, get_core_config, and trace_terminal_harness.py (terminal_trace / terminal_trace_with_artifact_user). Leave conftest.py, router_brain_fixtures.py, and router_registration_push_support.py untouched for ~28 unmigrated suites outside P-301 scope.
      - Option B (Rejected): Rewrite conftest.py and router_brain_fixtures.py in place. Rejected due to out-of-scope churn and breaking ~28 legacy suites.

      2. In-Memory SQLite Backend in BrainHarness Without Mutating Production Brain:
      - Finding: SqliteBrainStore.__init__ wraps db_path via Path(db_path).expanduser() and SqliteConnectionMixin._get_connection opens per-call _ClosingSqliteConnection without uri=True; raw ":memory:" drops all tables immediately after _init_schema() closes its connection.
      - Option A (Chosen): Define InMemorySqliteBrainStore(SqliteBrainStore) inside tests/integration_inproc/brain/harness.py using a unique shared-cache SQLite URI (file:brain_harness_<uuid>?mode=memory&cache=shared, uri=True) plus a dedicated keepalive anchor sqlite3.Connection closed deterministically in BrainHarness.__aexit__ (zero disk SQLite files, full schema/sqlite_vec/cu_utc/worker-thread parity, zero production changes).
      - Option B (Rejected): Modify production SqliteConnectionMixin or write SQLite files under tmp_path. Rejected because P-301 is tests/docs-only and Task 2 AC-2 requires zero disk SQLite writes.

      3. RouterHarness Redis Modes (FakeAsyncRedis vs. Live Redis Preservation):
      - Finding: test_router_inproc_grpc.py contains 5 @pytest.mark.inproc tests and 4 @pytest.mark.integration_live Redis SSOT tests (redis://127.0.0.1:6379/15); test_router_registration_push.py uses fakeredis.FakeAsyncRedis (already in root dev deps).
      - Option A (Chosen): Support explicit redis_mode: Literal["disabled", "memory", "live"] on RouterHarness (default "memory" wiring FakeAsyncRedis(decode_responses=True) via monkeypatch on redis.asyncio.from_url; "live" honoring caller redis_url for @pytest.mark.integration_live tests; "disabled" leaving Redis off). Preserves 100% assertion parity across both inproc and live-Redis lanes.
      - Option B (Rejected): Force live Redis tests onto FakeAsyncRedis or drop them. Rejected per TESTS.md parity rule and Task 1 AC-3.

      4. Task 3 Pytest Discovery & Clean Replacement:
      - Finding: pyproject.toml sets python_files = ["test_*.py", "*_test.py"]; bare pipeline_steps.py / scoping.py would collect zero tests.
      - Option A (Chosen): Decompose router/test_engram_consolidation_inproc.py into tests/integration_inproc/router/engram/{_support.py,test_pipeline_steps.py,test_persistence.py,test_error_recovery.py} and test_graph_first_retrieval_contract.py into tests/integration_inproc/retrieval/{_support.py,test_scoping.py,test_traversal.py,test_ranking.py}, deleting both monolithic files in the same diff. Every resulting file stays <350 lines and every def test_* stays <40 lines with zero skipped tests.
      - Option B (Rejected): Keep monolithic files or omit test_ prefix. Rejected due to duplicate collection or zero collection.

      5. Task 4 Static Guard Ratchet & Separate Allowlists (tests/contracts/test_architecture_testing_boundaries.py):
      - Finding: AST audit shows 51 grpc.aio.server and 53 grpc.aio.insecure_channel calls across ~36 files in tests/integration_inproc/, of which ~28 test files are outside P-301 scope.
      - Option A (Chosen): Reuse tests/contracts/_architecture_scan.py and implement Python AST alias-aware call scanning (handling grpc.aio.server, grpc.aio.insecure_channel, from grpc import aio, and import aliases) with two frozen allowlists: HARNESS_OWNER_PATHS (permanent harness/fixture infrastructure including router/harness.py, brain/harness.py, conftest.py, router_brain_fixtures.py, and existing *_support.py / tenant_transport_context.py) and LEGACY_UNMIGRATED_ALLOWLIST (exact frozen baseline of unmigrated legacy test files, strictly excluding all P-301 migrated paths and any new files). Enforce a bidirectional ratchet: fail closed on any unallowlisted raw gRPC usage AND fail closed on stale allowlist entries once legacy files are migrated.
      - Option B (Rejected): Zero-allowlist scan over all of tests/integration_inproc/. Rejected because it would fail on ~28 out-of-scope legacy test files.
    - 'Operator explicitly authorized keeping the 1-line ACDD 0.9.2 compatibility update in .acdd/workflows/default.yaml:97 (code.lint -> lint.lint) inside P-301 polish scope (.acdd/workflows/**) rather than splitting it to a separate main commit. This closes finding #140 item 2 by operator decision; reviewers must treat .acdd/workflows/default.yaml:97 as explicitly authorized.'
    deferred_findings:
    - |-
      P-301 Blueprint Review Deferred & Builder Notes:
      1. Out-of-scope stale docstring reference after Task 3 deletes tests/integration_inproc/test_graph_first_retrieval_contract.py: services/router/tests/unit/cortex/test_memory_injection_retrieval_formatting.py:231 cites that path in a Python docstring (does not break acdd docs check; update to tests/integration_inproc/retrieval/ in a follow-up or polish cleanup).
      2. Builder clarifications from independent census (non-blocking):
         - Task 1 AC-1 ('< 20ms'): live warm boot measured 0.62-2.81 ms; verify structurally (zero disk/network I/O in default memory mode) rather than encoding a flaky CI wall-clock assert.
         - Task 3: router/test_engram_consolidation_inproc.py has 17 def test_* functions (not 16 as mentioned in negative_boundaries prose; all 17 are enumerated in exported_interfaces: 4+4+9=17). Verify 17-for-17 parity.
         - Task 4: independent recursive AST census found 52 raw-gRPC files baseline = 6 existing HARNESS_OWNER_PATHS + 5 P-301 migrated/decomposed + 41 unmigrated legacy test files (not ~28). Handle 'import grpc.aio as a' in addition to 'import grpc as g', 'from grpc import aio as a', and 'from grpc.aio import server, insecure_channel'. Of the 25 remaining >350 LOC files in tests/integration_inproc/, 24 are test files and 1 is conftest.py (518 LOC).
  metrics_summary:
    decisions_count: 2
    deferred_findings_count: 1
    failed_traces: 6
    passed_traces: 12
    task_receipts_count: 4
    tasks_cancelled: 0
    tasks_completed: 4
    tasks_total: 4
    total_claims: 28
    total_review_cycles: 0
    total_traces: 19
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

This milestone implements the **Production Seam Test** pattern governed by [`docs/architecture/testing-standards.md`](../../../architecture/testing-standards.md):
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
scope:
- tests/integration_inproc/router/harness.py
- tests/integration_inproc/test_router_inproc_grpc.py
- tests/integration_inproc/test_router_platform_tools_inproc.py
- tests/integration_inproc/test_router_registration_push.py
tags:
- default
contract_revision: 1
status: completed
subtasks:
- subtask_ref: router-harness-core
  title: Implement RouterHarness with ephemeral gRPC server lifecycle (127.0.0.1:0), RouterPermissionInterceptor, and in-memory Redis dictionary backend
  status: completed
  evidence: 'Verified RouterHarness in tests/integration_inproc/router/harness.py: boots DispatcherService + RouterPermissionInterceptor on 127.0.0.1:0 in 2.45-3.41ms (<20ms), supports memory (FakeAsyncRedis default), disabled, and live Redis modes, exposes address/config/dispatcher/redis/client/register_manifest/introspect_registrations/invoke_engram_rpc/read_traces with zero swallowed assertions and full teardown restoration.'
- subtask_ref: registration-bundle-builder
  title: Implement typed ManifestBundleBuilder providing valid default registration payloads with declarative mutators
  status: completed
  evidence: Verified immutable ManifestBundleBuilder in tests/integration_inproc/router/harness.py with declarative mutators (with_project, with_tenants, with_default_graph, without_default_graph, with_graph, with_graphs, with_callbacks, with_federated_tools, with_services, with_extra_field), content_hash() delegating to compute_registration_bundle_hash, and to_context_unit().
- subtask_ref: router-client-auth-presets
  title: Implement typed token minting presets on RouterHarness (role='executor', role='admin', role='read_only') eliminating repetitive TokenBuilder calls
  status: completed
  evidence: Verified closed RouterRole Literal ('executor', 'admin', 'read_only', 'registrar', 'denied') with RouterHarness.mint_token() classmethod (used standalone in test_router_platform_tools_inproc.py), RouterHarness.token(), and RouterHarness.client() presets; zero manual TokenBuilder.mint_root calls remain in migrated tests.
- subtask_ref: migrate-router-inproc-grpc-tests
  title: Refactor test_router_inproc_grpc.py to use RouterHarness, removing local mock classes and reducing file from 830 lines to < 250 lines
  status: completed
  evidence: Verified migration of test_router_inproc_grpc.py (830 -> 247 LOC, <250), test_router_platform_tools_inproc.py (161 LOC), and test_router_registration_push.py (172 LOC) with 100% assertion parity across 5 inproc + 4 live-Redis (9 parametrized) tests, all def test_* <= 34 LOC, zero raw grpc.aio server/channel or TokenBuilder.mint_root calls, 17/17 non-live pytest passing in 0.55s, 9/9 live items collected, ruff/basedpyright/acdd lint/duplicates/dead_tails clean.
receipt:
  run_id: P-301-20261215180231-3238244-1
  node_cursor: root:router-inproc-harness-and-registration-builder.deliver
  gate_id: deliver
  worker_id: reviewer-router-p301-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 229f042e5a974eb49f5a2412ebc2533319ffd7d9
  committed_oid: 592b3318b94c8f1dac7370ccefb125259683a758
  accepted_at: 2026-12-15T19:15:23.957Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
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
scope:
- tests/integration_inproc/brain/harness.py
- tests/integration_inproc/test_brain_blackboard_inproc_grpc.py
- tests/integration_inproc/test_brain_synapses_inproc_grpc.py
- tests/integration_inproc/test_brain_read_bulkhead_inproc.py
tags:
- default
contract_revision: 1
status: completed
subtasks:
- subtask_ref: brain-harness-core
  title: Implement BrainHarness with ephemeral gRPC server lifecycle (127.0.0.1:0), in-memory SQLite backend, and BrainPermissionInterceptor
  status: completed
  evidence: Verified BrainHarness, InMemorySqliteBrainStore (shared-cache memory URI, zero disk writes, off-loop anchor close, fds_before=12==fds_after=12), BrainPermissionInterceptor, RecordingBoundaryInterceptor, and trace_terminal_harness delegation in tests/integration_inproc/brain/harness.py; ruff/basedpyright/acdd lint all 0 errors/0 warnings.
- subtask_ref: brain-token-and-tenant-presets
  title: Provide multi-tenant token factories (tenant='tenant-a', tenant='tenant-b') and permission presets (role='writer', role='reader')
  status: completed
  evidence: Verified BrainRole closed 9-role Literal (writer, reader, memory, admin, curator, materializer, trace_writer, router_reader, denied) and multi-tenant BrainHarness.token()/client() presets (tenant-a, tenant-b, None) composing atop autouse inproc_auth_env without manual HMAC key management.
- subtask_ref: migrate-brain-blackboard-synapse-tests
  title: Refactor test_brain_blackboard_inproc_grpc.py and test_brain_synapses_inproc_grpc.py to drive operations through BrainHarness
  status: completed
  evidence: Verified migration of test_brain_blackboard_inproc_grpc.py (90 LOC), test_brain_synapses_inproc_grpc.py (295 LOC), and test_brain_read_bulkhead_inproc.py (119 LOC) to BrainHarness with zero raw grpc/TokenBuilder calls, max 32 LOC/test, 100% assertion parity, and 19/19 pytest passing in 0.86s.
receipt:
  run_id: P-301-20261215180231-3238244-1
  node_cursor: root:brain-inproc-harness-and-blackboard-unification.deliver
  gate_id: deliver
  worker_id: reviewer-brain-p301-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 5c12919efeb4a8f2f42e05a005473dced121ac42
  committed_oid: 68165d7c0239af4fcb212fa3b7e3d7bbbce9fdc2
  accepted_at: 2026-12-15T19:06:42.822Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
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
scope:
- tests/integration_inproc/router/test_engram_consolidation_inproc.py
- tests/integration_inproc/test_graph_first_retrieval_contract.py
- tests/integration_inproc/router/engram/
- tests/integration_inproc/retrieval/
depends_on:
- router-inproc-harness-and-registration-builder
- brain-inproc-harness-and-blackboard-unification
tags:
- default
contract_revision: 1
status: completed
subtasks:
- subtask_ref: decompose-engram-consolidation
  title: 'Split 973-line test_engram_consolidation_inproc.py into focused domain modules: pipeline_steps.py, persistence.py, and error_recovery.py'
  status: completed
  evidence: Verified 17/17 def test_* (24 cases) decomposed into tests/integration_inproc/router/engram/{_support.py,test_pipeline_steps.py,test_persistence.py,test_error_recovery.py} (<350 LOC/file, <40 LOC/test) backed by RouterHarness and ManifestBundleBuilder with 100% assertion parity and monolith deleted.
- subtask_ref: decompose-retrieval-contract
  title: Split 700-line test_graph_first_retrieval_contract.py into scoping.py, traversal.py, and ranking.py
  status: completed
  evidence: Verified all 5 graph-first retrieval contracts decomposed into tests/integration_inproc/retrieval/{_support.py,test_scoping.py,test_traversal.py,test_ranking.py} (<350 LOC/file, <40 LOC/test) backed by BrainHarness and RecordingBoundaryInterceptor with 100% assertion parity and monolith deleted.
- subtask_ref: unify-shared-engram-fixtures
  title: Replace duplicate trace and cell injection heredocs with shared canonical fixtures from trace_terminal_harness.py
  status: completed
  evidence: Verified duplicate inline CellSourceCommand/EngramCommand/registration/graph-builder heredocs replaced with typed canonical builders in _support.py, RouterHarness/ManifestBundleBuilder, and BrainHarness (zero raw grpc.aio or TokenBuilder.mint_root; neither deleted monolith used terminal traces).
receipt:
  run_id: P-301-20261215180231-3238244-1
  node_cursor: root:engram-and-retrieval-test-decomposition.deliver
  gate_id: deliver
  worker_id: reviewer-decomp-p301-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: ed61955f9cd5de250d98b19b9e1a73d177dc2d0d
  committed_oid: 5907c5ef99596175b10f8dcb695bc0f879c8f222
  accepted_at: 2026-12-15T19:33:37.030Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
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
scope:
- tests/contracts/test_architecture_testing_boundaries.py
- docs/architecture/testing-standards.md
- TESTS.md
depends_on:
- engram-and-retrieval-test-decomposition
tags:
- default
contract_revision: 1
status: completed
subtasks:
- subtask_ref: architecture-boundary-guard
  title: Author static AST scanner in tests/contracts/ asserting that test files in tests/integration_inproc/ do not instantiate raw grpc.aio.server or call grpc.aio.insecure_channel directly
  status: completed
  evidence: 'Verified tests/contracts/test_architecture_testing_boundaries.py: reuses _architecture_scan.py, scope-aware AST visitor catches all grpc.aio.server/insecure_channel import/alias/rebinding forms, disjoint HARNESS_OWNER_PATHS (8) and bidirectional-ratchet LEGACY_UNMIGRATED_ALLOWLIST (41) with 0 stale/missing/overlapping/unallowlisted entries and 0 P-301 files allowlisted; ruff/basedpyright/acdd lint/duplicates/dead_tails clean; 27 pytest tests passed.'
- subtask_ref: docs-reconciliation
  title: Update docs/architecture/testing-standards.md and TESTS.md catalog with production coordinates of RouterHarness and BrainHarness
  status: completed
  evidence: Verified docs/architecture/testing-standards.md (Section 5 with INV-TEST-* invariants, harness coordinate table, authoring rules) and TESTS.md (RouterHarness/BrainHarness guidance + exact 24-file >350-LOC live census); acdd docs check 0 broken links, acdd lint --categories docs 0 errors/0 warnings.
receipt:
  run_id: P-301-20261215180231-3238244-1
  node_cursor: root:test-architecture-guard-and-documentation-reconciliation.deliver
  gate_id: deliver
  worker_id: reviewer-guard-p301-1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 43f0bbd9fdee944f43e5bdbe682f606f9d317515
  committed_oid: 97500ad9a64f3a908b9e7e5506cbef2d398a8df6
  accepted_at: 2026-12-15T19:48:10.739Z
  rollup:
    verified_invariants:
      applicable: []
      verified: []
```

#### Acceptance

1. `test_architecture_testing_boundaries.py` fails closed if any test in `tests/integration_inproc/` bypasses domain harnesses to spawn raw gRPC servers or channels.
2. Documentation in `TESTS.md` and `docs/architecture/testing-standards.md` accurately reflects all available domain harnesses and authoring standards, and `TESTS.md` lists the remaining `tests/integration_inproc/` files over 350 lines.
