---
id: P-306
title: In-Proc Legacy Test Migration and Cross-Layer Ratchet Burn-Down
doc_type: contract
status: completed
services:
- core
- router
- brain
- shield
- worker
- forge
release: '0.14'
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
- INV-TEST-INPROC-HARNESS
- INV-TEST-HARNESS-ASSERTION-INTEGRITY
- INV-TEST-UNIT-NO-INTEGRATION-IMPORT
- INV-TEST-UNIT-NO-RAW-GRPC
closure:
  status: completed
  closed_at: 2026-12-25T18:25:08.841Z
  target_base: main
  target_base_commit: 689de516963400974f5b681ad6235c98add565af
  task_receipts:
    eliminate-cross-layer-test-imports:
      run_id: P-306-20261225013447-2887198-1
      node_cursor: root:eliminate-cross-layer-test-imports.deliver
      gate_id: deliver
      worker_id: reviewer1-p306-layers
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 9ce1caa83484cf057d04eaec43c057690441b5cf
      committed_oid: 951573d51c5699a28b671ce6bdc3ed133040b957
      accepted_at: 2026-12-25T15:07:44.677Z
      need_proofs:
        eliminate-cross-layer-test-imports.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam: pure test/type/const scope covered by matching test target'
            diagnostics: []
            execution_digest_salt: index_generation=af9fcc0f9c756182c073822d6269b1ea3944eb647b2cd718d6f0896f740e706b;live_files_digest=ad06ffba414e0bb92d63376d626844d8c09f10bdaf19f80ab86f5fcf20345534
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (140 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_edge_evidence_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (17 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/brain/tests/engram_source_purge_support.py'' relates to ''tests/integration/brain/postgres/backend_contract_source_lifecycle_support.py'' (16 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_concurrency_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (16 shared commits/callees)'
            execution_digest_salt: index_generation=af9fcc0f9c756182c073822d6269b1ea3944eb647b2cd718d6f0896f740e706b;live_files_digest=96a51a3723091ef93a0e876d79fa4c7731466eb820cbcc29c68060138c94d09f
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-UNIT-NO-INTEGRATION-IMPORT
          - INV-TEST-UNIT-NO-RAW-GRPC
          verified: []
    migrate-brain-inproc-legacy-suite:
      run_id: P-306-20261225013447-2887198-1
      node_cursor: root:migrate-brain-inproc-legacy-suite.deliver
      gate_id: deliver
      worker_id: reviewer5-p306-brain
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 3d8953e3ad4fb01a0945f70815f73a1715c9827b
      committed_oid: b3ef51b7e625d0469f3a39b20e079f5a24e189e0
      accepted_at: 2026-12-25T11:41:16.345Z
      need_proofs:
        migrate-brain-inproc-legacy-suite.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam: pure test/type/const scope covered by matching test target'
            diagnostics: []
            execution_digest_salt: index_generation=37614bed6a0e21097315786f49ab3d020ca1902cf4fd4f6c6a35832b679ceed9;live_files_digest=af752bdbf5b8e9411a329a43c99e686a13b79cfa6bf44622e6804d25b6afc3b0
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (34 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_graph_first_independent_proof.py'' relates to ''tests/integration_inproc/brain/test_brain_central_server_inproc.py'' (15 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration/router/test_engram_consolidation_live.py'' relates to ''tests/integration_inproc/brain/engram_operation_support.py'' (14 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/brain/benchmarks/test_cell_edge_traversal_performance.py'' relates to ''tests/integration_inproc/brain/test_brain_central_server_inproc.py'' (13 shared commits/callees)'
            execution_digest_salt: index_generation=37614bed6a0e21097315786f49ab3d020ca1902cf4fd4f6c6a35832b679ceed9;live_files_digest=9cc75509cd37fa20444a1a902fb7f737a0568909e68c91fdb38dbb2a2d77e190
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-INPROC-HARNESS
          - INV-TEST-HARNESS-ASSERTION-INTEGRITY
          - INV-TEST-DECOMPOSITION-DIET
          verified: []
    migrate-router-and-graph-first-inproc-suite:
      run_id: P-306-20261225013447-2887198-1
      node_cursor: root:migrate-router-and-graph-first-inproc-suite.deliver
      gate_id: deliver
      worker_id: reviewer1-p306-router
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 63f28b533ad2ce6896b02ff05c4bbf77abc11397
      committed_oid: b1530cd1f882c411046cc86d1b7610653f8f28e5
      accepted_at: 2026-12-25T12:40:28.402Z
      need_proofs:
        migrate-router-and-graph-first-inproc-suite.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam: pure test/type/const scope covered by matching test target'
            diagnostics: []
            execution_digest_salt: index_generation=a1bb76f88eb60dd079d2d1575425472d0bd5440701d0365a690099f8e49c5a6a;live_files_digest=b98bb8aa398282fcebf5f40fb806a10d294c06966f125c4e60e7800717899f3b
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (39 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/router_registration_push_support.py'' relates to ''tests/integration_inproc/router/harness.py'' (17 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/tests/manifest/test_introspect_registrations.py'' relates to ''tests/integration_inproc/router/harness.py'' (15 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration/router/registration_support.py'' relates to ''tests/integration_inproc/router/harness.py'' (13 shared commits/callees)'
            execution_digest_salt: index_generation=a1bb76f88eb60dd079d2d1575425472d0bd5440701d0365a690099f8e49c5a6a;live_files_digest=a20a6d4658d81ce751a62e59401eb34bff2b1200c80ed60627b3da60678aecd3
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-INPROC-HARNESS
          - INV-TEST-HARNESS-ASSERTION-INTEGRITY
          - INV-TEST-DECOMPOSITION-DIET
          verified: []
    migrate-shared-transport-inproc-suite:
      run_id: P-306-20261225013447-2887198-1
      node_cursor: root:migrate-shared-transport-inproc-suite.deliver
      gate_id: deliver
      worker_id: reviewer1-p306-transport
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 45e57917472a0b16f8a11a47e236f838eceb6960
      committed_oid: 3e8a5d6e4140ae3651a78b176280904cbf31da7f
      accepted_at: 2026-12-25T13:51:48.725Z
      need_proofs:
        migrate-shared-transport-inproc-suite.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam: pure test/type/const scope covered by matching test target'
            diagnostics: []
            execution_digest_salt: index_generation=c2906c2c746b0709c8a61fa8ab9db3197fdbf76c885b023fbbbea8038457741e;live_files_digest=1f22e99c273d79aa28674cb67c8cd1fef1cd11f4cd2e65ef22b030d75a41af31
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (29 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/cli_platform_support.py'' relates to ''tests/integration_inproc/forge/test_debug_case_cli.py'' (12 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/router_brain_fixtures.py'' relates to ''tests/integration_inproc/forge/test_debug_case_cli.py'' (12 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''services/router/tests/manifest/test_introspect_registrations.py'' relates to ''tests/integration_inproc/forge/test_debug_case_cli.py'' (11 shared commits/callees)'
            execution_digest_salt: index_generation=c2906c2c746b0709c8a61fa8ab9db3197fdbf76c885b023fbbbea8038457741e;live_files_digest=8f1aec9d99eace06b0869cc553a6a57fc90004e51ec6753196e01ca22de25e61
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-INPROC-HARNESS
          - INV-TEST-HARNESS-ASSERTION-INTEGRITY
          - INV-TEST-DECOMPOSITION-DIET
          verified: []
    zero-ratchet-enforcement:
      run_id: P-306-20261225013447-2887198-1
      node_cursor: root:zero-ratchet-enforcement.deliver
      gate_id: deliver
      worker_id: reviewer3-p306-zero
      claim_revision: 1
      contract_revision: 2
      candidate_tree: 53500d04013378035651d515278cde0cacfe3a8e
      committed_oid: 0dbc57c963efae5c81b73cb439196becda5d5d3f
      accepted_at: 2026-12-25T16:20:33.501Z
      need_proofs:
        zero-ratchet-enforcement.build:
          check_results:
          - domain: code
            check: seam
            passed: true
            summary: 'code.seam: pure test/type/const scope covered by matching test target'
            diagnostics: []
            execution_digest_salt: index_generation=cdcaaa051a2a44894b5b859af4adeea9f9c7221ac8480312207d53e4e80bc0d1;live_files_digest=4114352256f643ea8259a47b6e146aaad8696074ac17b79fb427e62f79a4402c
          - domain: lint
            check: lint
            passed: true
            summary: lint.lint passed (20 warning(s), 100 rule(s) evaluated)
            diagnostics:
            - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_edge_evidence_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (17 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration_inproc/router_registration_push_support.py'' relates to ''tests/integration_inproc/router/harness.py'' (17 shared commits/callees)'
            - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_concurrency_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (16 shared commits/callees)'
            execution_digest_salt: index_generation=cdcaaa051a2a44894b5b859af4adeea9f9c7221ac8480312207d53e4e80bc0d1;live_files_digest=1d21c70d38fd81b16766022828271b5cc83237e9703cce38c3e0d0b43c4c49aa
      rollup:
        verified_invariants:
          applicable:
          - INV-TEST-INPROC-HARNESS
          - INV-TEST-UNIT-NO-INTEGRATION-IMPORT
          - INV-TEST-UNIT-NO-RAW-GRPC
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-INPROC-HARNESS
      - INV-TEST-HARNESS-ASSERTION-INTEGRITY
      - INV-TEST-DECOMPOSITION-DIET
      - INV-TEST-UNIT-NO-INTEGRATION-IMPORT
      - INV-TEST-UNIT-NO-RAW-GRPC
      verified: []
    decisions:
    - |-
      P-306 blueprint decisions (architect-p306).
      D1 BrainHarness gains (a) an optional caller-owned injected store (file-backed, corrupt or subclassed; the harness never closes it, so restart and post-exit reads work) and (b) a public raw channel/stub. Store construction moves inside the release path so a constructor failure restores global config. No shield_url parameter: only test_auth_stage_b_e2e needs it.
      D2 RouterHarness gains a public raw stub/channel; its teardown becomes fully nested so a failing redis close still undoes patches and signing.
      D3 One loopback module, tests/integration_inproc/loopback.py, serves caller-supplied servicers/handlers, interceptors, options and optional credentials on a loopback port, and opens client channels to any address. It is the only new HARNESS_OWNER_PATHS entry. It must arrive in TASK 1, because test_interceptors (task 1) and test_router_interceptor_auth_grpc (task 2) serve generic handlers. SPEC EDIT NEEDED before task 1 builds: add that path to the task 1 scope. The spec introduces it only in task 3 and task 1 scope excludes it.
      D4 One background-thread serving helper (task 2, no raw gRPC calls, not an owner) enters any async server context on its own loop for the three sync-CLI files (auth_stage_b, blackboard_smoke, tenant_agent_memory).
      D5 test_brain_central_server_inproc and test_local_supervisor_brain_smoke keep their production servers; only their client channels move.
      D6 test_engram_operation_receipts_inproc: all 6 tests serve Brain (BrainHarness + file-backed store); only 1 also serves Router.
      D7 tests/integration/brain/engram_test_support.py is split: transport-free builders used by service suites move to services/brain/tests; brain_server/brain_client stay in the integration layer. No re-export shim.
      D8 shield_check_test_support stays a unit double and obtains channels from production create_channel, captured before patching.
      D9 test_tenant_agent_memory_commands, 15 baseline failures, probed with a scratch plugin (no repo edits): 12 pass with setup only (stored local profile plus --token-file). 1 (non-loopback-router) is refused earlier by operator_policy: still exit 1 and no Router client, so only the expected text changes. 2 (default-off gates: query, record) are a PRODUCTION DEFECT: synapses_app in packages/cli commands/memory.py does not use FeatureGateGroup, although command_contract_registry_memory.py promises exit 1 with the config key. Assertions stay as written; DECISION NEEDED from coordinator/user on those two (strict xfail linked to the backlog, or a separate production fix), since the task 2 AC requires every assertion to map to a passing node id.
      D10 docs/plans/deferred-backlog.md is in no task scope although the spec routes defects there: builders post topic=deferred until the scope is amended.
    - 'User decision: the synapses feature-gate defect is backlog only, no production fix in P-306. It is recorded as DEF-009 in docs/plans/deferred-backlog.md on run/P-306. Task migrate-router-and-graph-first-inproc-suite marks the query and record rows of test_default_off_brain_feature_exits_with_config_remedy as strict xfail with DEF-009 in the reason, keeping their assertions unchanged.'
    - 'Reading of "every observable assertion survives" for split and merged tests, all P-306 migration tasks: each step of the old test must be followed, in at least one new test, by every state check that followed it in the old test, on an equivalent path. A new test whose steps are only a prefix of another new test that keeps the checks needs no copy. The measure is behavioral: a contract-breaking change the old test caught must be caught by the new suite.'
    - 'User decision: the test size limits (350 lines per file, 40 lines per test function) become a recommendation. Split a long test file or function only when it really covers different topics, never to reach a number. From now on, exceeding either number is not a rejection reason in any P-306 gate, and builders do not split for size. Files already split stay as they are. Losing a state check remains a rejection reason. The coordinator updates the P-306 spec, TESTS.md and docs/architecture/testing-standards.md on run/P-306 after task 3 is integrated.'
    deferred_findings:
    - 'DEF-010 (docs/plans/deferred-backlog.md, owner cli): `agent run` refusal text names a `--token` option; the command takes `--token-file`. Production unchanged. Also pre-existing test weakness, identical on HEAD and after migration: in test_ingest_document_rejects_payload_tenant_spoofing the `persisted == ()` search stays empty even when a mutation commits the command for tenant-a before the denial, so that readback does not prove non-mutation. Owner: brain test hardening.'
    - '{"summary":"Cause of the spoofing readback weakness noted in #159: the tenant-a write is stored as cell_kind=document, source_type=manual (cell_write.py _resolved_source_producer and tenant-derived kind), but the test reads back only documentation/documentation. Confirmed by storing the command before the denial: old and new tests both pass. Remedy for a later task: read tenant-a cells back without kind and source filters."}'
    - 'Non-blocking notes from the transport review (candidate passed). N1: tests/integration_inproc/worker/conftest.py:21-22 sets CU_PLATFORMSECRET and CU_PROJECTSECRET; HEAD had CU_PLATFORM_SECRET and CU_PROJECT_SECRET (search-and-replace slip). Inert today: the autouse inproc_auth_env fixture sets the real names to the same values, checked by reloading core config inside the test. Remedy: restore the two names. N2: tests/integration_inproc/test_service_health_projection.py now uses patch_discover (**kwargs) where the old fake had the exact discover_services signature. A reader calling it with a wrong keyword no longer fails this file; packages/cli/tests/test_service_health_status.py and tests/integration/cli/test_service_health_lifecycle.py still catch it. Remedy: give patch_discover in core/service_health_reader_support.py the real signature. N3: CI path filter ci.yml:84 names only test_shield_inproc_grpc.py; an edit to test_shield_public_rpc_inproc.py alone still triggers the root integration job (tests/**), but no longer the Router build and full-matrix triggers.'
    - 'Stale test setup (owner: CLI tests; no production defect shown): 5 cases in tests/integration/cli/test_engram_process.py (2, "No such option: --token") and test_memory_process.py (3, "Unknown operator profile ''local''") fail; same causes as category (c) of #145, outside the baseline lanes; this task changed only their imports. Also: .github ci.yml has no forge path entry for the moved tests/integration_inproc/forge/operator_client_grpc.py (not verified that any job needs one). docs/architecture/testing-standards.md:95 and ADR-0025:56 still describe exclude_paths; zero-ratchet-enforcement owns them and should also mention include_tests.'
    - 'Non-blocking notes from the cross-layer review (candidate passed). N1 test selection: 11 Router cases that carried only the inproc marker (1 compiler registration, 7 prompt source, 2 secure node, 1 stream executor) used to run in the test_gate.py Router owner lane (ordinary, staged, push). They now carry integration and live in tests/integration_inproc, which that lane excludes. They still run in CI, in both the root integration job and the Integration tests job, but no longer in the Router build job or the local hooks. The 4 introspect cases were already outside the ordinary lane. N2 lint limits: the import rule does not see importlib.import_module strings, pytest_plugins strings or unresolvable targets; the raw-gRPC rules match only the literal grpc.aio.server(...) and grpc.aio.insecure_channel(...), not aliases, bare imported names or a stored reference. An independent text search found none of these in service or package suites today; zero-ratchet-enforcement should state the limit. N3 INV-TEST-EXTENSION-SDK-BOUNDARY does fire on planted production imports from core and router, so it does not share the include_tests defect. N4 stale live test (owner CLI/Brain live tests): tests/integration/brain/postgres/test_engram_router_live.py::test_cli_curate_postgres_record_is_read_by_router_then_hidden_after_source_soft_delete fails with "No such option: --token", identically at HEAD; add it to the 5 CLI process cases in #169. N5 (owner scripts) scripts/test_gate_live.py postgres_context calls compose ps and port without the environment holding CU_ISOLATED_POSTGRES_PASSWORD, which the compose file requires. Here it stopped with "isolated PostgreSQL container is unavailable" until that variable was exported, so test_gate.py live brain probably fails the same way when BRAIN_TEST_DSN is unset. N6 existing test weaknesses, identical at HEAD: removing the tenant check in IntrospectRegistrations lookup, accepting the legacy tools list in RegisterManifest, falling back to the manifest prompt when Shield returns an empty one, and never replacing the cached Shield channel on a URL change alone all pass the old and the new tests.'
    - 'Live Router gate leaves registrations behind (owner: Router root integration tests; no production defect). tests/integration/router/test_register_manifest_foreign_project.py and test_registration_rollback.py persist router:registrations:manifest-auth-*/manifest-rollback-* (6 keys per run) and never remove them. The gate uses database 0 of the local-dev Redis volume, which outlives the container. Verified by SCAN on the worktree''s own compose Redis; a sentinel key survived, so nothing is over-deleted. Also: contextunity_test_* Postgres containers, volumes and networks from earlier runs are present on this machine (not created by this task, left alone).'
  metrics_summary:
    decisions_count: 4
    deferred_findings_count: 6
    failed_traces: 14
    passed_traces: 24
    task_receipts_count: 5
    tasks_cancelled: 0
    tasks_completed: 5
    tasks_total: 5
    total_claims: 36
    total_review_cycles: 3
    total_traces: 46
---

# In-Proc Legacy Test Migration and Cross-Layer Ratchet Burn-Down

## Outcome and Purpose

Every in-process test enters through a shared transport owner, service suites stop importing
root `tests/integration*` modules, and both ratchets reach zero:

- `LEGACY_UNMIGRATED_ALLOWLIST` (41 files) in
  [`tests/contracts/test_architecture_testing_boundaries.py`](../../../../tests/contracts/test_architecture_testing_boundaries.py);
- `exclude_paths` of the `INV-TEST-UNIT-*` rules in `.acdd/lint/rules.yaml` (18 cross-layer
  importers and 3 raw-gRPC unit files).

The milestone uses the harnesses where they live today, `tests/integration_inproc/{router,brain}/harness.py`.
It requires no installable package; [P-305](P-305-testing-sdk-and-acdd-lint-guards.md) packages the
settled harnesses afterwards.

## Boundaries

- Migration preserves behavior. Every observable assertion survives; each deleted or moved node id
  is recorded with its replacement in the task proof.
- Production code under `packages/*/src/` and `services/*/src/` stays unchanged. A defect exposed by
  a migrated test goes to [`docs/plans/deferred-backlog.md`](../../audit/AUD-001-platform-deferred-defects.md).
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
target: Move the 15 allowlisted tests/integration_inproc/brain/ files onto BrainHarness, splitting files above the diet ceiling, and add the shared loopback context that serves caller-supplied handlers and interceptors; test_engram_operation_receipts_inproc.py uses BrainHarness with a file-backed store and RouterHarness for its one Router case; test_brain_central_server_inproc.py keeps its production server
scope:
- tests/integration_inproc/brain/
- tests/integration_inproc/router/
- tests/integration_inproc/loopback.py
- tests/contracts/test_architecture_testing_boundaries.py
- TESTS.md
tags:
- default
invariants:
- INV-TEST-INPROC-HARNESS
- INV-TEST-HARNESS-ASSERTION-INTEGRITY
- INV-TEST-DECOMPOSITION-DIET
acceptance_criteria:
- GIVEN the 15 allowlisted Brain files WHEN the migrated suite and the boundary contract test run THEN both pass, no brain/ entry remains in the allowlist, and every pre-migration assertion maps to a passing node id.
- GIVEN the shared loopback context WHEN its module is added THEN HARNESS_OWNER_PATHS lists it as the only new owner.
- GIVEN a migrated or newly split Brain file WHEN its size is measured THEN the file stays under 350 lines and each test function under 40 lines.
contract_revision: 3
status: completed
receipt:
  run_id: P-306-20261225013447-2887198-1
  node_cursor: root:migrate-brain-inproc-legacy-suite.deliver
  gate_id: deliver
  worker_id: reviewer5-p306-brain
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 3d8953e3ad4fb01a0945f70815f73a1715c9827b
  committed_oid: b3ef51b7e625d0469f3a39b20e079f5a24e189e0
  accepted_at: 2026-12-25T11:41:16.345Z
  need_proofs:
    migrate-brain-inproc-legacy-suite.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam: pure test/type/const scope covered by matching test target'
        diagnostics: []
        execution_digest_salt: index_generation=37614bed6a0e21097315786f49ab3d020ca1902cf4fd4f6c6a35832b679ceed9;live_files_digest=af752bdbf5b8e9411a329a43c99e686a13b79cfa6bf44622e6804d25b6afc3b0
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (34 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/test_graph_first_independent_proof.py'' relates to ''tests/integration_inproc/brain/test_brain_central_server_inproc.py'' (15 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration/router/test_engram_consolidation_live.py'' relates to ''tests/integration_inproc/brain/engram_operation_support.py'' (14 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/brain/benchmarks/test_cell_edge_traversal_performance.py'' relates to ''tests/integration_inproc/brain/test_brain_central_server_inproc.py'' (13 shared commits/callees)'
        execution_digest_salt: index_generation=37614bed6a0e21097315786f49ab3d020ca1902cf4fd4f6c6a35832b679ceed9;live_files_digest=9cc75509cd37fa20444a1a902fb7f737a0568909e68c91fdb38dbb2a2d77e190
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-INPROC-HARNESS
      - INV-TEST-HARNESS-ASSERTION-INTEGRITY
      - INV-TEST-DECOMPOSITION-DIET
      verified: []
```

### task: migrate-router-and-graph-first-inproc-suite

```yaml
task_ref: migrate-router-and-graph-first-inproc-suite
target: 'Move 14 allowlisted Router and Brain composition files onto RouterHarness, BrainHarness, or the existing Shield fixtures: router/test_multi_graph_manifest_inproc.py and root test_auth_stage_b_e2e, test_blackboard_smoke_command, test_braincell_canonical_surface_inproc, test_execute_dispatcher_authorization_inproc, test_graph_first_{composite_boundaries,composite_performance,independent_proof,transport_reuse}, test_router_{interceptor_auth_grpc,trace_projection}, test_runtime_evidence_trace_roundtrip, test_stream_executor_inproc, test_tenant_agent_memory_commands; align the last file with the current CLI credential contract'
scope:
- tests/integration_inproc/
- tests/contracts/test_architecture_testing_boundaries.py
- TESTS.md
- docs/plans/deferred-backlog.md
depends_on:
- migrate-brain-inproc-legacy-suite
tags:
- default
invariants:
- INV-TEST-INPROC-HARNESS
- INV-TEST-HARNESS-ASSERTION-INTEGRITY
- INV-TEST-DECOMPOSITION-DIET
acceptance_criteria:
- GIVEN the 14 listed files WHEN the migrated suite and the boundary contract test run THEN both pass, their allowlist entries are gone, and every pre-migration assertion maps to a passing node id.
- GIVEN a suite that composes Router with Brain or Shield WHEN either service fails to start THEN all started servers stop and the original error reaches the test.
- GIVEN the 15 cases of test_tenant_agent_memory_commands that fail before migration WHEN their setup follows the current CLI credential contract THEN 13 pass, and the query and record rows of the default-off gate test keep their assertions as strict xfail linked to a deferred-backlog entry for the missing feature-gate handling in the synapses command group.
contract_revision: 3
status: completed
receipt:
  run_id: P-306-20261225013447-2887198-1
  node_cursor: root:migrate-router-and-graph-first-inproc-suite.deliver
  gate_id: deliver
  worker_id: reviewer1-p306-router
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 63f28b533ad2ce6896b02ff05c4bbf77abc11397
  committed_oid: b1530cd1f882c411046cc86d1b7610653f8f28e5
  accepted_at: 2026-12-25T12:40:28.402Z
  need_proofs:
    migrate-router-and-graph-first-inproc-suite.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam: pure test/type/const scope covered by matching test target'
        diagnostics: []
        execution_digest_salt: index_generation=a1bb76f88eb60dd079d2d1575425472d0bd5440701d0365a690099f8e49c5a6a;live_files_digest=b98bb8aa398282fcebf5f40fb806a10d294c06966f125c4e60e7800717899f3b
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (39 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/router_registration_push_support.py'' relates to ''tests/integration_inproc/router/harness.py'' (17 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/tests/manifest/test_introspect_registrations.py'' relates to ''tests/integration_inproc/router/harness.py'' (15 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration/router/registration_support.py'' relates to ''tests/integration_inproc/router/harness.py'' (13 shared commits/callees)'
        execution_digest_salt: index_generation=a1bb76f88eb60dd079d2d1575425472d0bd5440701d0365a690099f8e49c5a6a;live_files_digest=a20a6d4658d81ce751a62e59401eb34bff2b1200c80ed60627b3da60678aecd3
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-INPROC-HARNESS
      - INV-TEST-HARNESS-ASSERTION-INTEGRITY
      - INV-TEST-DECOMPOSITION-DIET
      verified: []
```

### task: migrate-shared-transport-inproc-suite

```yaml
task_ref: migrate-shared-transport-inproc-suite
target: Move the remaining 12 allowlisted files (5 core/, 2 forge/, 1 worker/, and root test_shield_inproc_grpc, test_shield_trace_artifacts_inproc, test_local_supervisor_brain_smoke, test_service_health_projection) onto BrainHarness, existing Shield and Worker fixtures, or the shared loopback context; test_local_supervisor_brain_smoke keeps its production server
scope:
- tests/integration_inproc/
- tests/contracts/test_architecture_testing_boundaries.py
- TESTS.md
depends_on:
- migrate-router-and-graph-first-inproc-suite
tags:
- default
invariants:
- INV-TEST-INPROC-HARNESS
- INV-TEST-HARNESS-ASSERTION-INTEGRITY
- INV-TEST-DECOMPOSITION-DIET
acceptance_criteria:
- GIVEN the 12 listed files WHEN the migrated suite and the boundary contract test run THEN both pass, the allowlist is empty, and every pre-migration assertion maps to a passing node id.
- GIVEN the migrated suites WHEN transport owners are listed THEN the shared loopback context is the only owner added by this milestone and no Shield, Worker, or Forge harness class exists.
contract_revision: 3
status: completed
receipt:
  run_id: P-306-20261225013447-2887198-1
  node_cursor: root:migrate-shared-transport-inproc-suite.deliver
  gate_id: deliver
  worker_id: reviewer1-p306-transport
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 45e57917472a0b16f8a11a47e236f838eceb6960
  committed_oid: 3e8a5d6e4140ae3651a78b176280904cbf31da7f
  accepted_at: 2026-12-25T13:51:48.725Z
  need_proofs:
    migrate-shared-transport-inproc-suite.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam: pure test/type/const scope covered by matching test target'
        diagnostics: []
        execution_digest_salt: index_generation=c2906c2c746b0709c8a61fa8ab9db3197fdbf76c885b023fbbbea8038457741e;live_files_digest=1f22e99c273d79aa28674cb67c8cd1fef1cd11f4cd2e65ef22b030d75a41af31
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (29 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/cli_platform_support.py'' relates to ''tests/integration_inproc/forge/test_debug_case_cli.py'' (12 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/router_brain_fixtures.py'' relates to ''tests/integration_inproc/forge/test_debug_case_cli.py'' (12 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/router/tests/manifest/test_introspect_registrations.py'' relates to ''tests/integration_inproc/forge/test_debug_case_cli.py'' (11 shared commits/callees)'
        execution_digest_salt: index_generation=c2906c2c746b0709c8a61fa8ab9db3197fdbf76c885b023fbbbea8038457741e;live_files_digest=8f1aec9d99eace06b0869cc553a6a57fc90004e51ec6753196e01ca22de25e61
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-INPROC-HARNESS
      - INV-TEST-HARNESS-ASSERTION-INTEGRITY
      - INV-TEST-DECOMPOSITION-DIET
      verified: []
```

### task: eliminate-cross-layer-test-imports

```yaml
task_ref: eliminate-cross-layer-test-imports
target: 'Give each cross-layer helper one owner on the correct layer: transport-free Engram builders move from tests/integration/brain/engram_test_support.py to services/brain/tests/ while its server and client helpers stay in the integration layer; Postgres cases and backend_contract_source_lifecycle_support.py move to tests/integration/brain/postgres/; Router and Forge transport tests and their gRPC support move to tests/integration_inproc/'
scope:
- services/brain/tests/
- services/router/tests/
- services/forge/tests/
- tests/integration/
- tests/integration_inproc/
- .acdd/lint/
- TESTS.md
depends_on:
- migrate-shared-transport-inproc-suite
tags:
- default
invariants:
- INV-TEST-UNIT-NO-INTEGRATION-IMPORT
- INV-TEST-UNIT-NO-RAW-GRPC
acceptance_criteria:
- GIVEN the INV-TEST-UNIT-NO-INTEGRATION-IMPORT rule without exclude_paths WHEN acdd lint --categories arch --severity error runs THEN it reports no violation.
- GIVEN both raw-gRPC rules widened from the tests_unit zone to every service and package suite, without exclude_paths, WHEN the same lint runs THEN it reports no violation, including for services/router/tests/manifest/ and services/forge/tests/support/.
- GIVEN a service test that adds a tests.integration import or a grpc.aio.server call WHEN the lint runs THEN it fails with the matching invariant.
- GIVEN a mixed SQLite and Postgres module (test_braincell_hash_preflight.py, test_synapse_row_contract.py) WHEN it is split by backend THEN SQLite cases stay in services/brain/tests/, Postgres cases carry the integration_live marker, and no assertion is lost.
contract_revision: 2
status: completed
receipt:
  run_id: P-306-20261225013447-2887198-1
  node_cursor: root:eliminate-cross-layer-test-imports.deliver
  gate_id: deliver
  worker_id: reviewer1-p306-layers
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 9ce1caa83484cf057d04eaec43c057690441b5cf
  committed_oid: 951573d51c5699a28b671ce6bdc3ed133040b957
  accepted_at: 2026-12-25T15:07:44.677Z
  need_proofs:
    eliminate-cross-layer-test-imports.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam: pure test/type/const scope covered by matching test target'
        diagnostics: []
        execution_digest_salt: index_generation=af9fcc0f9c756182c073822d6269b1ea3944eb647b2cd718d6f0896f740e706b;live_files_digest=ad06ffba414e0bb92d63376d626844d8c09f10bdaf19f80ab86f5fcf20345534
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (140 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_edge_evidence_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (17 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''services/brain/tests/engram_source_purge_support.py'' relates to ''tests/integration/brain/postgres/backend_contract_source_lifecycle_support.py'' (16 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_concurrency_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (16 shared commits/callees)'
        execution_digest_salt: index_generation=af9fcc0f9c756182c073822d6269b1ea3944eb647b2cd718d6f0896f740e706b;live_files_digest=96a51a3723091ef93a0e876d79fa4c7731466eb820cbcc29c68060138c94d09f
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-UNIT-NO-INTEGRATION-IMPORT
      - INV-TEST-UNIT-NO-RAW-GRPC
      verified: []
```

### task: zero-ratchet-enforcement

```yaml
task_ref: zero-ratchet-enforcement
target: Remove the empty LEGACY_UNMIGRATED_ALLOWLIST and its legacy-only checks, keep the alias-aware contract test as the single owner of the in-process rule, and reconcile TESTS.md, testing-standards.md, and ADR-0025 with the zero-exclusion state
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
extended_scope:
- path: tests/integration/brain/engram_test_support.py
  reason: 'User request (relayed by the coordinator): fix the old failing tests. Stale CLI credential setup (--token, no stored local profile) in the Engram, memory and Postgres Engram CLI process tests, with their shared support module; live Redis tests that ignore CU_TEST_REDIS_URL and fail on the password-protected gate Redis. Test setup only.'
- path: tests/integration/cli/test_engram_process.py
  reason: 'User request (relayed by the coordinator): fix the old failing tests. Stale CLI credential setup (--token, no stored local profile) in the Engram, memory and Postgres Engram CLI process tests, with their shared support module; live Redis tests that ignore CU_TEST_REDIS_URL and fail on the password-protected gate Redis. Test setup only.'
- path: tests/integration/cli/test_memory_process.py
  reason: 'User request (relayed by the coordinator): fix the old failing tests. Stale CLI credential setup (--token, no stored local profile) in the Engram, memory and Postgres Engram CLI process tests, with their shared support module; live Redis tests that ignore CU_TEST_REDIS_URL and fail on the password-protected gate Redis. Test setup only.'
- path: tests/integration/brain/postgres/test_engram_router_live.py
  reason: 'User request (relayed by the coordinator): fix the old failing tests. Stale CLI credential setup (--token, no stored local profile) in the Engram, memory and Postgres Engram CLI process tests, with their shared support module; live Redis tests that ignore CU_TEST_REDIS_URL and fail on the password-protected gate Redis. Test setup only.'
- path: tests/integration_inproc/router/harness.py
  reason: 'User request (relayed by the coordinator): fix the old failing tests. Stale CLI credential setup (--token, no stored local profile) in the Engram, memory and Postgres Engram CLI process tests, with their shared support module; live Redis tests that ignore CU_TEST_REDIS_URL and fail on the password-protected gate Redis. Test setup only.'
- path: tests/integration/test_router_registration_push_live.py
  reason: 'User request (relayed by the coordinator): fix the old failing tests. Stale CLI credential setup (--token, no stored local profile) in the Engram, memory and Postgres Engram CLI process tests, with their shared support module; live Redis tests that ignore CU_TEST_REDIS_URL and fail on the password-protected gate Redis. Test setup only.'
depends_on:
- eliminate-cross-layer-test-imports
tags:
- default
invariants:
- INV-TEST-INPROC-HARNESS
- INV-TEST-UNIT-NO-INTEGRATION-IMPORT
- INV-TEST-UNIT-NO-RAW-GRPC
acceptance_criteria:
- GIVEN no legacy allowlist WHEN an in-process test outside HARNESS_OWNER_PATHS calls grpc.aio.server or grpc.aio.insecure_channel directly or through an alias THEN the boundary contract test fails and names the file and line.
- GIVEN the reconciled documents WHEN acdd docs check and acdd lint --categories arch,docs --severity error run THEN both pass and no document references the removed allowlist or its test.
- GIVEN the live Router gate WHEN it runs THEN it supplies database 15 of the local-dev Redis, the tests use the configured URL unchanged, and database 0 keeps its keys.
- GIVEN the live CLI and Redis tests that fail on stale setup WHEN their setup follows the current credential and Redis contracts THEN they pass with their assertions unchanged.
contract_revision: 4
status: completed
receipt:
  run_id: P-306-20261225013447-2887198-1
  node_cursor: root:zero-ratchet-enforcement.deliver
  gate_id: deliver
  worker_id: reviewer3-p306-zero
  claim_revision: 1
  contract_revision: 2
  candidate_tree: 53500d04013378035651d515278cde0cacfe3a8e
  committed_oid: 0dbc57c963efae5c81b73cb439196becda5d5d3f
  accepted_at: 2026-12-25T16:20:33.501Z
  need_proofs:
    zero-ratchet-enforcement.build:
      check_results:
      - domain: code
        check: seam
        passed: true
        summary: 'code.seam: pure test/type/const scope covered by matching test target'
        diagnostics: []
        execution_digest_salt: index_generation=cdcaaa051a2a44894b5b859af4adeea9f9c7221ac8480312207d53e4e80bc0d1;live_files_digest=4114352256f643ea8259a47b6e146aaad8696074ac17b79fb427e62f79a4402c
      - domain: lint
        check: lint
        passed: true
        summary: lint.lint passed (20 warning(s), 100 rule(s) evaluated)
        diagnostics:
        - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_edge_evidence_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (17 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration_inproc/router_registration_push_support.py'' relates to ''tests/integration_inproc/router/harness.py'' (17 shared commits/callees)'
        - '[xray.cochange] untouched sibling ''tests/integration/brain/postgres/test_engram_concurrency_live.py'' relates to ''tests/integration/brain/postgres/test_engram_router_live.py'' (16 shared commits/callees)'
        execution_digest_salt: index_generation=cdcaaa051a2a44894b5b859af4adeea9f9c7221ac8480312207d53e4e80bc0d1;live_files_digest=1d21c70d38fd81b16766022828271b5cc83237e9703cce38c3e0d0b43c4c49aa
  rollup:
    verified_invariants:
      applicable:
      - INV-TEST-INPROC-HARNESS
      - INV-TEST-UNIT-NO-INTEGRATION-IMPORT
      - INV-TEST-UNIT-NO-RAW-GRPC
      verified: []
```
