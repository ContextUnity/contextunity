---
id: P-309
title: "Platform Deferred Defects Closure and Infrastructure mTLS/PKI Hardening"
spec: contract
doc_type: contract
status: planned
services:
  - core
  - cli
  - django
  - router
  - brain
  - worker
release: "0.6"
depends_on: []
guidance:
  hitl: pro
owners:
  - packages/core/src/contextunity/core/sdk/bootstrap/manifest.py
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/src/contextunity/core/manifest/router.py
  - packages/core/src/contextunity/core/py.typed
  - packages/core/src/contextunity/core/engrams.py
  - packages/core/tests/test_bootstrap_prompt_refs.py
  - packages/core/tests/test_ed25519.py
  - packages/core/tests/test_operator_auth.py
  - packages/core/tests/test_tokens.py
  - services/router/tests/unit/test_ner_transformer.py
  - tests/integration_inproc/brain/test_knowledge_handlers_search_inproc.py
  - tests/contracts/test_core_testing_distribution_contract.py
  - services/router/src/contextunity/router/service/mixins/stream.py
  - services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py
  - services/router/src/contextunity/router/service/mixins/execution/agent.py
  - tests/integration_inproc/test_router_stream_executors_inproc.py
  - tests/integration_inproc/test_router_stream_agent_inproc.py
  - packages/cli/src/contextunity/cli/commands/memory.py
  - packages/cli/src/contextunity/cli/feature_gates.py
  - packages/cli/src/contextunity/cli/commands/agent.py
  - tests/integration_inproc/test_tenant_agent_memory_commands.py
  - tests/integration_inproc/test_agent_run_admission_commands.py
  - services/router/tests/unit/cortex/test_brain_read_control_plane.py
  - services/router/tests/unit/cortex/test_node_executors_agent.py
  - services/router/tests/unit/tools/test_sql.py
  - services/shield/tests/firewall/test_shield.py
  - services/shield/tests/firewall/test_firewall_evasion.py
  - packages/core/tests/sdk/test_sync_bridge.py
  - docs/architecture/testing-standards.md
  - tests/integration_inproc/router_shield_client_grpc_support.py
  - tests/integration_inproc/test_braincell_canonical_surface_inproc.py
  - services/router/tests/unit/cortex/test_prompt_source.py
  - services/router/tests/unit/test_shield_check.py
  - services/router/tests/unit/test_introspection.py
  - scripts/test_gate.py
  - scripts/test_gate_live.py
  - tests/test_test_gate.py
  - tests/integration/router/test_register_manifest_foreign_project.py
  - tests/integration/router/test_registration_rollback.py
  - tests/integration_inproc/conftest.py
  - infrastructure/scripts/generate-certs.sh
  - infrastructure/ansible/inventory/group_vars/all/secrets.yml.example
  - infrastructure/ansible/roles/temporal/
  - infrastructure/ansible/roles/postgres/
  - infrastructure/ansible/roles/redis/
  - infrastructure/ansible/roles/cu_service/
  - infrastructure/ansible/tests/test_security_deployment.py
  - tests/test_infrastructure_operational_contracts.py
  - docs/specs/audit/AUD-001-platform-deferred-defects.md
invariants:
  - "INV-BOOTSTRAP-PROMPT-REF-PARITY: Manifests declaring prompt_ref and prompt_variants_ref validate cleanly against RouterGraphConfig, upload all prompts and variants to Shield when Shield is enabled while stripping prompt text from the Router registration bundle, and pass prompts directly when Shield is disabled."
  - "INV-CORE-TYPED-WHEEL: Built contextunity-core wheels ship packages/core/src/contextunity/core/py.typed matching PEP 561."
  - "INV-STREAM-LIFECYCLE-IDEMPOTENT: ToolExecutorStream checks auth before tracking a stream (or untracks on every exit via try/finally), and StreamAgent records each node start/end/error transition at most once under runtime_evidence_v1."
  - "INV-CLI-FEATURE-GATE-PARITY: Disabled Brain/service feature gates render exit code 1 with the enabling configuration key across all CLI command groups, and refusal messages name only real CLI flags."
  - "INV-TEST-HYGIENE-AND-GUARD-STRENGTH: Test suites enforce structural bounds without wall-clock flakes, fail when covered security guards are mutated, clean up global process state and live Redis keys, and run all owner in-process Router cases in the local gate."
  - "INV-INFRA-AUTHENTICATED-STORES: Temporal, Redis, and PostgreSQL deployment roles enforce authenticated TLS using CA-signed per-host client and store server certificates with sslmode=verify-full for PostgreSQL."
acceptance_criteria:
  - "AC-1 (DEF-016, DEF-018): GIVEN a manifest with prompt_ref and prompt_variants_ref WHEN register_and_start runs on the packaged example with Shield enabled and disabled THEN validation succeeds without extra-field errors, all prompts and variants copy to Shield and are stripped from the Router bundle when Shield is enabled, and built contextunity-core wheels contain contextunity/core/py.typed."
  - "AC-2 (DEF-011, DEF-017, AUD-002 U2-059): GIVEN a compiled Router graph with runtime_evidence_v1 enabled and disabled WHEN StreamAgent executes THEN each node transitions once without INVALID_ARGUMENT; GIVEN an unauthenticated ToolExecutorStream call or a post-auth reader AbortError (e.g. duplicate executor_ready) THEN unconditional cleanup unregisters the executor and untracks the stream with zero leaks into drain_all."
  - "AC-3 (DEF-009, DEF-010): GIVEN Brain disabled WHEN contextunity memory synapses record|query run THEN exit code 1 and config remedy render cleanly (un-xfailing P-306 rows); agent run refusal names --token-file."
  - "AC-4 (DEF-012..DEF-015, AUD-002 U2-062): GIVEN local test gate, in-proc suites, and live Router tests WHEN executed under load or with guards mutated THEN all wall-clock upper-bound flakes are replaced by structural bounds (0 hits on ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND), all 4 security tests fail when their guard is removed, local Router lane runs the 11 in-proc Router cases, test_gate_live.py passes Compose env to ps/port, live tests clean up Redis db 15 keys, RouterHarness/conftest clears graph_registry and _brain_clients, and docs/architecture/testing-standards.md aligns with TESTS.md."
  - "AC-5 (DEF-007, DEF-008): GIVEN infrastructure/scripts/generate-certs.sh, inventory postgres_dsn, and Ansible roles (temporal, postgres, redis, cu_service) WHEN certificates are generated and deployment templates rendered THEN per-host client certs, Redis SAN cert, and PostgreSQL CA cert are issued, inventory postgres_dsn enforces sslmode=verify-full, Temporal runs temporal-server with CA-verified frontend/internode mTLS (requireClientAuth) rather than start-dev (per-request JWT authorizer + Worker JWT auth deferred to follow-up), tests/test_infrastructure_operational_contracts.py verifies bindOnIP, and worker.yml.j2 sets temporal_tls_enabled and CA/client cert paths."
required_skills:
  - acdd
  - contract-planning
  - test-suite-rules
  - code-quality
---

# P-309: Platform Deferred Defects Closure and Infrastructure mTLS/PKI Hardening

## Outcome and Purpose

Close 12 open workspace findings in [AUD-001](../audit/AUD-001-platform-deferred-defects.md)
(`DEF-007` through `DEF-018`) in one dependency-free `0.6` slice with strictly
disjoint task scopes so Wave 0 specs (`P-001`, `R-103`, `P-309`, `P-310`, `F-003`) run in parallel
without file collisions. (`DEF-006` belongs to external consumer repositories; `DEF-019` lives in `P-310` alongside Django MCP hardening.)

## Quantified Baseline and Target

- Open workspace findings in `AUD-001` (`DEF-007..DEF-018`): **`12` active -> `0` active** (flipped to `completed` at `handoff`).
- `contextunity-core` wheel `py.typed` marker (`DEF-018`): **`0` -> `1` (`contextunity/core/py.typed`)**, verified in `test_core_testing_distribution_contract.py`.
- `StreamAgent` compiled-graph in-process tests with `runtime_evidence_v1` on/off (`DEF-017`): **`0` -> `>= 2` passing cases**.
- Strict `xfail` rows in `test_default_off_brain_feature_exits_with_config_remedy` (`DEF-009`): **`2` xfails -> `0` xfails**.
- Mutation-surviving security tests (`DEF-013`): **`4` -> `0`** (all 4 kill mutations of their target guards).
- In-process leaked `graph_registry` entries (`11` tests) and `_brain_clients` caches (`4` tests) (`DEF-015`): **`15` leaks -> `0` leaks**.
- Unauthenticated `temporal server start-dev` & shared `client.crt` PKI gaps (`DEF-007`, `DEF-008`): **replaced by `temporal-server` mTLS/auth YAML + per-host/Redis/Postgres CA certs (`sslmode=verify-full`)**.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Disjoint from `P-001` and `R-103` | Every task lists exact files (never broad `tests/integration_inproc/`, `router/modules/observability/`, or `router/service/mixins/execution/` directories), keeping zero scope overlap with `P-001` and `R-103`. |
| `DEF-016` prompt-ref transport | Keep resolved prompt text (`<node>_prompt`, `<node>_sub_prompts`) outside `RouterGraphConfig` (`extra="forbid"`) until bundle serialization (or in an explicit typed field), upload both main and variant prompts to Shield when enabled, and freeze the `graceful_fallback` failure contract during `blueprint_synthesis`. Must close before `BS-006`. |
| No wall-clock assertions (`DEF-012`) | Replace wall-clock p95/startup deadlines with structural bounds and deterministic readiness signaling per `repo.tests`. |
| Infra consolidation (`DEF-007`, `DEF-008`) | Keep PKI certificate generation and Temporal mTLS/auth in one two-subtask infrastructure task so `P-309` stays within the 5-task cap and shares CA/TLS verification in `infrastructure/ansible/tests/test_security_deployment.py`. |

---

## Tasks in this specification

### task: core-bootstrap-prompt-refs-and-py-typed

```yaml
task_ref: core-bootstrap-prompt-refs-and-py-typed
target: "Fix prompt_ref and prompt_variants_ref Core bootstrap validation/Shield upload (DEF-016) and ship contextunity/core/py.typed in built wheels (DEF-018)"
contract_revision: 1
max_net_loc: 350
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/bootstrap/manifest.py
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/src/contextunity/core/manifest/router.py
  - packages/core/src/contextunity/core/py.typed
  - packages/core/src/contextunity/core/engrams.py
  - packages/core/tests/test_bootstrap_prompt_refs.py
  - packages/core/tests/test_ed25519.py
  - packages/core/tests/test_operator_auth.py
  - packages/core/tests/test_tokens.py
  - services/router/tests/unit/test_ner_transformer.py
  - tests/integration_inproc/brain/test_knowledge_handlers_search_inproc.py
  - tests/contracts/test_core_testing_distribution_contract.py
status: planned
invariants:
  - "INV-BOOTSTRAP-PROMPT-REF-PARITY"
  - "INV-CORE-TYPED-WHEEL"
acceptance_criteria:
  - "GIVEN a manifest with prompt_ref and prompt_variants_ref WHEN register_and_start executes with Shield enabled THEN validation passes, both main and variant prompts are uploaded to Shield, and the Router registration bundle carries only references and versions."
  - "GIVEN the same manifest WHEN register_and_start executes with Shield disabled THEN Router receives resolved <node>_prompt and <node>_sub_prompts in the bundle config."
  - "GIVEN a built contextunity-core wheel WHEN inspected by test_contextunity_core_wheel_ships_isolated_testing_sdk THEN contextunity/core/py.typed is packaged and verified."
```

Close `DEF-016` (before `BS-006`) and `DEF-018`. During `blueprint_synthesis`, decide
explicitly whether a failed `register_and_start` bootstrap under `graceful_fallback=True`
remains a logged `None` or surfaces a typed error, and document extension type-check
follow-up once `py.typed` ships.

### task: router-stream-auth-and-evidence-replay

```yaml
task_ref: router-stream-auth-and-evidence-replay
target: "Check auth before track_stream in ToolExecutorStream (DEF-011), guarantee unconditional unregister/untrack on post-auth reader AbortError (AUD-002 U2-059), and deduplicate end/error events in StreamAgent tracer replay under runtime_evidence_v1 (DEF-017)"
contract_revision: 1
max_net_loc: 280
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/service/mixins/stream.py
  - services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py
  - services/router/src/contextunity/router/service/mixins/execution/agent.py
  - tests/integration_inproc/test_router_stream_executors_inproc.py
  - tests/integration_inproc/test_router_stream_agent_inproc.py
status: planned
invariants:
  - "INV-STREAM-LIFECYCLE-IDEMPOTENT"
acceptance_criteria:
  - "GIVEN an unauthenticated ToolExecutorStream call reaching the handler without RouterPermissionInterceptor WHEN it aborts THEN no entry remains in the process-wide stream manager and the per-test manager workaround in test_router_stream_executors_inproc.py is removed."
  - "GIVEN an authenticated, registered ToolExecutorStream where the reader aborts (e.g. duplicate executor_ready raising grpc.aio.AbortError) WHEN the stream exits THEN unconditional cleanup unregisters the executor and untracks the stream so no disconnected executor remains registered (AUD-002 U2-059)."
  - "GIVEN a compiled Router graph executed via StreamAgent with runtime_evidence_v1 enabled and disabled WHEN streamed in-process THEN each node start/end/error transitions once and StreamAgent completes cleanly without INVALID_ARGUMENT."
```

Close `DEF-011` and `DEF-017`. Keep `scope:` strictly on `stream.py`, `astream_tracer_replay.py`,
and `agent.py` so `P-001` (`runtime_evidence_identity.py`, `evidence_validation.py`, `run_evidence.py`)
has zero overlap.

### task: cli-and-django-parity-fixes

```yaml
task_ref: cli-and-django-parity-fixes
target: "Register memory synapses with FeatureGateGroup (DEF-009) and fix agent run --token-file refusal text (DEF-010)"
contract_revision: 1
max_net_loc: 150
depends_on: []
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/commands/memory.py
  - packages/cli/src/contextunity/cli/feature_gates.py
  - packages/cli/src/contextunity/cli/commands/agent.py
  - tests/integration_inproc/test_tenant_agent_memory_commands.py
  - tests/integration_inproc/test_agent_run_admission_commands.py
status: planned
invariants:
  - "INV-CLI-FEATURE-GATE-PARITY"
acceptance_criteria:
  - "GIVEN Brain disabled WHEN contextunity memory synapses record and query execute THEN FeatureGateGroup exits with code 1 and names the enabling config key, with both P-306 strict xfail marks removed."
  - "GIVEN an operator platform-bound refusal in agent run WHEN rendered THEN both the refusal message and _local_execution_client docstring name --token-file and test_agent_run_admission_commands.py asserts it."
```

Close `DEF-009` and `DEF-010`. (`DEF-019` moved to `P-310` so Django MCP tests and README evolve atomically with `P-310`'s auth hardening.)

### task: test-hygiene-security-coverage-and-gate-lanes

```yaml
task_ref: test-hygiene-security-coverage-and-gate-lanes
target: "Eliminate all wall-clock test flakes (DEF-012, AUD-002 U2-062), harden 4 mutation-surviving security tests (DEF-013), fix test_gate lanes/Postgres env/Redis live cleanup (DEF-014), clear leaked Router process state in in-proc teardown (DEF-015), and reconcile docs/architecture/testing-standards.md"
contract_revision: 1
max_net_loc: 420
depends_on: []
tags: [default]
scope:
  - services/router/tests/unit/cortex/test_brain_read_control_plane.py
  - services/router/tests/unit/cortex/test_node_executors_agent.py
  - services/router/tests/unit/tools/test_sql.py
  - services/shield/tests/firewall/test_shield.py
  - services/shield/tests/firewall/test_firewall_evasion.py
  - packages/core/tests/sdk/test_sync_bridge.py
  - docs/architecture/testing-standards.md
  - tests/integration_inproc/router_shield_client_grpc_support.py
  - tests/integration_inproc/test_braincell_canonical_surface_inproc.py
  - services/router/tests/unit/cortex/test_prompt_source.py
  - services/router/tests/unit/test_shield_check.py
  - services/router/tests/unit/test_introspection.py
  - scripts/test_gate.py
  - scripts/test_gate_live.py
  - tests/test_test_gate.py
  - tests/integration/router/test_register_manifest_foreign_project.py
  - tests/integration/router/test_registration_rollback.py
  - tests/integration_inproc/conftest.py
status: planned
invariants:
  - "INV-TEST-HYGIENE-AND-GUARD-STRENGTH"
acceptance_criteria:
  - "GIVEN test_fifty_reads_preserve_tenant_results_and_limits and ShieldGrpcHarness.start WHEN run under load THEN no wall-clock latency or brittle 1s deadline flake remains."
  - "GIVEN removal of each of the 4 security checks in DEF-013 (Brain tenant spoofing readback, IntrospectRegistrations tenant check, resolve_node_prompt empty Shield fallback, get_shield_check_channel URL change) WHEN the covering test runs THEN each test fails."
  - "GIVEN scripts/test_gate.py and scripts/test_gate_live.py WHEN Router owner lane or live Postgres/Redis suites run THEN the 11 in-proc Router cases execute locally, compose ps/port receive the Compose env, and the 2 live Router tests leave zero leaked Redis db 15 registration keys."
  - "GIVEN the in-process test suite WHEN each test finishes THEN graph_registry and _brain_clients contain zero leaked entries from previous tests."
```

Close `DEF-012`, `DEF-013`, `DEF-014`, and `DEF-015`.

### task: infra-temporal-mtls-and-pki-certs

```yaml
task_ref: infra-temporal-mtls-and-pki-certs
target: "Extend platform PKI to issue per-host client, Redis SAN, and PostgreSQL CA server certs with sslmode=verify-full (DEF-008) and replace Temporal start-dev with mTLS-authenticated temporal-server (DEF-007)"
contract_revision: 2
max_net_loc: 450
depends_on: []
tags: [default]
scope:
  - infrastructure/scripts/generate-certs.sh
  - infrastructure/ansible/inventory/group_vars/all/secrets.yml.example
  - infrastructure/ansible/roles/temporal/
  - infrastructure/ansible/roles/postgres/
  - infrastructure/ansible/roles/redis/
  - infrastructure/ansible/roles/cu_service/
  - infrastructure/ansible/tests/test_security_deployment.py
  - tests/test_infrastructure_operational_contracts.py
status: planned
invariants:
  - "INV-INFRA-AUTHENTICATED-STORES"
acceptance_criteria:
  - "GIVEN infrastructure/scripts/generate-certs.sh WHEN executed for an inventory of hosts THEN it issues per-host clients/<host>.{crt,key}, a Redis server cert carrying cu_redis_host SANs, and a CA-signed PostgreSQL server cert, and the inventory postgres_dsn enforces sslmode=verify-full."
  - "GIVEN infrastructure/ansible/roles/temporal/ and roles/cu_service/templates/worker.yml.j2 WHEN deployed THEN temporal-server runs with CA-verified frontend/internode mTLS (requireClientAuth, zero start-dev usage; per-request JWT authorizer + Worker JWT auth deferred to follow-up), tests/test_infrastructure_operational_contracts.py asserts bindOnIP, and worker.yml.j2 sets temporal_tls_enabled and CA/client cert paths."
subtasks:
  - subtask_ref: platform-pki-per-host-and-store-certs
    title: "Extend generate-certs.sh, inventory postgres_dsn, and postgres/redis/cu_service roles for per-host client, Redis SAN, and Postgres CA certs with sslmode=verify-full"
  - subtask_ref: temporal-frontend-mtls-and-auth
    title: "Replace temporal server start-dev with temporal-server frontend/internode mTLS YAML config, update test_infrastructure_operational_contracts.py bindOnIP check, and set temporal_tls_enabled + CA/client cert paths in worker.yml.j2"
```

Close `DEF-007` and `DEF-008` in one cohesive infrastructure security task with
two sequential subtasks verified by `infrastructure/ansible/tests/test_security_deployment.py`.
