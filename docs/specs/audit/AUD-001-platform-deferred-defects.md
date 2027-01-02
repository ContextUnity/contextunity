---
id: AUD-001
title: "Platform Deferred Defects Registry (Post P-302 / P-305 / P-306 / P-308)"
spec: audits
status: active
audit_date: "2026-12-31"
baseline_ref: "61b098e8"
target_release: "0.6"
audit_scope: "platform-deferred-defects"
---

# AUD-001: Platform Deferred Defects Registry

Consolidated structured audit of all open cross-domain findings migrated from
`docs/plans/deferred-backlog.md` (retired) plus the two non-blocking follow-ups
from `P-308` closure. (`DEF-001` is owned by `P-101` and `DEF-002` by `P-001`.)

## Findings

### finding: host-projects-stale-pins

```yaml
finding_id: DEF-006
category: platform
severity: medium
status: planned
discovered_at: "2026-12-03"
affected_paths:
  - docs/specs/backlog/core/extension-compatibility-contract.md
locations:
  - docs/specs/backlog/core/extension-compatibility-contract.md:1
summary: "Sibling host projects under external projects/ (library, ethicalstylist, nszu) pin stale platform packages or invalid manifest fields outside this repository."
remediation: "Each host project repository updates its pins and manifest against the lockstep release; platform-side compatibility contract is tracked in BKL-CORE-012."
lint_guard:
  kind: not_lintable
  detail: "External consumer repositories live outside the contextunity workspace; guarded by BKL-CORE-012 compatibility contract."
```

### finding: temporal-frontend-no-auth-or-tls

```yaml
finding_id: DEF-007
category: security
severity: critical
status: completed
discovered_at: "2026-12-03"
verified_in: "P-309 (24172771, c851537e): replaced temporal server start-dev with temporal-server + production.yaml.j2 enforcing CA-verified frontend/internode mTLS (requireClientAuth: true), bindOnIP internal binding, root-owned binaries, convergent archive extraction, non-root temporal schema setup, and mandatory Worker Temporal mTLS decoupled from grpc_tls_enabled; per-request Temporal JWT authorizer + Worker JWT client auth explicitly deferred per #286/#287."
owner_spec: P-309
owner_task: infra-temporal-mtls-and-pki-certs
affected_paths:
  - infrastructure/ansible/roles/temporal/templates/temporal.service.j2
  - infrastructure/ansible/roles/temporal/tasks/main.yml
  - infrastructure/ansible/roles/temporal/templates/temporal.env.j2
  - infrastructure/ansible/roles/cu_service/templates/worker.yml.j2
locations:
  - infrastructure/ansible/roles/temporal/templates/temporal.service.j2:12
summary: "Ansible role temporal runs temporal server start-dev on temporal_bind_ip:7233, accepting plaintext unauthenticated gRPC in violation of INV-INFRA-AUTHENTICATED-STORES."
remediation: "Replace start-dev with temporal-server configured with frontend mTLS and authorization YAML, and configure temporal_tls_* in roles/cu_service/templates/worker.yml.j2 for Worker."
lint_guard:
  kind: not_lintable
  detail: "Ansible role deployment posture and Temporal TLS YAML are verified by infrastructure/ansible/tests/test_security_deployment.py."
```

### finding: pki-missing-per-host-and-store-certs

```yaml
finding_id: DEF-008
category: security
severity: high
status: completed
discovered_at: "2026-12-03"
verified_in: "P-309 (24172771, c851537e): extended generate-certs.sh for recursive nested-inventory per-host clientAuth certs, CA:TRUE, Redis/Postgres/Temporal SANs, and atomic SAN pre-validation; deployed Postgres CA/server SAN checks and sslmode=verify-full with store TLS decoupled from grpc_tls_enabled."
owner_spec: P-309
owner_task: infra-temporal-mtls-and-pki-certs
affected_paths:
  - infrastructure/scripts/generate-certs.sh
  - infrastructure/ansible/inventory/group_vars/all/secrets.yml.example
  - infrastructure/ansible/roles/postgres/tasks/main.yml
  - infrastructure/ansible/roles/redis/tasks/main.yml
  - infrastructure/ansible/roles/redis/templates/contextunity.conf.j2
  - infrastructure/ansible/roles/cu_service/tasks/tls.yml
locations:
  - infrastructure/scripts/generate-certs.sh:24
  - infrastructure/scripts/generate-certs.sh:152
  - infrastructure/ansible/inventory/group_vars/all/secrets.yml.example:13
  - infrastructure/ansible/roles/cu_service/tasks/tls.yml:27
summary: "infrastructure/scripts/generate-certs.sh issues only one shared client.crt and no Redis or PostgreSQL CA-signed server certificates, leaving Postgres clients at sslmode=require and requiring manual operator cert issuance."
remediation: "Extend infrastructure/scripts/generate-certs.sh to issue per-host client certificates, a Redis server certificate with cu_redis_host SANs, and a PostgreSQL server certificate from the platform CA, then move Postgres clients to sslmode=verify-full."
lint_guard:
  kind: not_lintable
  detail: "Shell certificate generation SANs and Ansible TLS templates are verified by certificate generation seam tests in infrastructure/ansible/tests/test_security_deployment.py."
```

### finding: cli-memory-synapses-missing-feature-gate

```yaml
finding_id: DEF-009
category: ux_parity
severity: medium
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (d8254bf2): wired memory synapses_app to FeatureGateGroup and removed both strict P-306 xfail marks in test_tenant_agent_memory_commands.py."
owner_spec: P-309
owner_task: cli-and-django-parity-fixes
affected_paths:
  - packages/cli/src/contextunity/cli/commands/memory.py
  - packages/cli/src/contextunity/cli/feature_gates.py
  - tests/integration_inproc/test_tenant_agent_memory_commands.py
locations:
  - packages/cli/src/contextunity/cli/commands/memory.py:27
  - packages/cli/src/contextunity/cli/commands/memory.py:37
  - packages/cli/src/contextunity/cli/feature_gates.py:23
summary: "With Brain disabled, contextunity memory synapses record and query propagate PlatformServiceError instead of rendering exit code 1 and the config key remedy via FeatureGateGroup."
remediation: "Register synapses_app with FeatureGateGroup and remove the strict xfail marks placed by P-306 on the record and query rows of test_default_off_brain_feature_exits_with_config_remedy."
lint_guard:
  kind: not_lintable
  detail: "CLI Typer subgroup FeatureGateGroup wiring is verified directly by the un-xfailed rows of test_default_off_brain_feature_exits_with_config_remedy."
```

### finding: cli-agent-run-wrong-token-flag-hint

```yaml
finding_id: DEF-010
category: ux_parity
severity: low
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (d8254bf2, ea86bf53): updated agent.py refusal copy/docstring and docs (operator-auth.md, packages/cli/README.md, quickstart.md.in) to name --token-file and asserted absence of obsolete --token flag in test_agent_run_admission_commands.py."
owner_spec: P-309
owner_task: cli-and-django-parity-fixes
affected_paths:
  - packages/cli/src/contextunity/cli/commands/agent.py
  - tests/integration_inproc/test_agent_run_admission_commands.py
locations:
  - packages/cli/src/contextunity/cli/commands/agent.py:91
  - packages/cli/src/contextunity/cli/commands/agent.py:122
  - tests/integration_inproc/test_agent_run_admission_commands.py:107
summary: "agent run refusal message and _local_execution_client docstring instruct operators to pass --token or CU_TOKEN, whereas the command actually accepts --token-file."
remediation: "Name --token-file in both texts and update the corresponding assertion in tests/integration_inproc/test_agent_run_admission_commands.py."
lint_guard:
  kind: not_lintable
  detail: "CLI refusal message copy is guarded directly by test_agent_run_admission_commands.py asserting --token-file."
```

### finding: router-tool-executor-stream-tracks-before-auth

```yaml
finding_id: DEF-011
category: concurrency
severity: medium
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (d4114185): StreamMixin.ToolExecutorStream checks auth before track_stream, unregisters before await in finally, and untracks unconditionally; per-test manager workaround removed from test_router_stream_executors_inproc.py."
owner_spec: P-309
owner_task: router-stream-auth-and-evidence-replay
affected_paths:
  - services/router/src/contextunity/router/service/mixins/stream.py
  - tests/integration_inproc/test_router_stream_executors_inproc.py
locations:
  - services/router/src/contextunity/router/service/mixins/stream.py:56
  - services/router/src/contextunity/router/service/mixins/stream.py:64
  - services/router/src/contextunity/router/service/mixins/stream.py:96
summary: "StreamMixin.ToolExecutorStream calls track_stream before its auth check and aborts outside try/finally untrack_stream; production rejects unauthenticated calls earlier in RouterPermissionInterceptor, but servers without that interceptor (such as test harnesses) leak a tracked stream entry and delay drain_all by 1.5s."
remediation: "Check auth context before track_stream (or move it inside try/finally) and remove the per-test manager workaround from test_router_stream_executors_inproc.py."
lint_guard:
  kind: not_lintable
  detail: "Ordering of auth check relative to track_stream/untrack_stream try-finally is verified by in-process stream rejection teardown tests."
```

### finding: tests-flaky-wall-clock-assertions

```yaml
finding_id: DEF-012
category: reliability
severity: medium
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (cee0efcc): replaced p95 wall-clock assertion in test_brain_read_control_plane.py and brittle 1s deadline in ShieldGrpcHarness.start with structural bounds and deterministic readiness/shutdown signaling (0 hits on ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND)."
owner_spec: P-309
owner_task: test-hygiene-security-coverage-and-gate-lanes
affected_paths:
  - services/router/tests/unit/cortex/test_brain_read_control_plane.py
  - tests/integration_inproc/router_shield_client_grpc_support.py
locations:
  - services/router/tests/unit/cortex/test_brain_read_control_plane.py:491
  - tests/integration_inproc/router_shield_client_grpc_support.py:199
summary: "test_fifty_reads_preserve_tenant_results_and_limits asserts a 50ms p95 wall-clock limit (measured 221ms under load) and ShieldGrpcHarness.start relies on a tight 1s startup deadline, causing load-induced test flakes."
remediation: "Replace the wall-clock p95 assertion with a structural bound (or move latency measurement to a benchmark) and replace ShieldGrpcHarness.start's brittle 1s deadline with deterministic readiness signaling."
lint_guard:
  kind: not_lintable
  detail: "Structural non-wall-clock test discipline is enforced by repo.tests guidance and impl_review checks."
```

### finding: security-tests-pass-without-guards

```yaml
finding_id: DEF-013
category: security
severity: high
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (cee0efcc): hardened all 4 security tests (test_braincell_canonical_surface_inproc.py, test_introspection.py, test_prompt_source.py, test_shield_check.py) and confirmed all 4 kill mutations of their underlying production guards."
owner_spec: P-309
owner_task: test-hygiene-security-coverage-and-gate-lanes
affected_paths:
  - tests/integration_inproc/test_braincell_canonical_surface_inproc.py
  - services/router/src/contextunity/router/service/mixins/introspection.py
  - services/router/src/contextunity/router/cortex/prompt_source.py
  - services/router/src/contextunity/router/service/shield_check.py
locations:
  - tests/integration_inproc/test_braincell_canonical_surface_inproc.py:229
  - services/router/src/contextunity/router/service/mixins/introspection.py:139
  - services/router/src/contextunity/router/cortex/prompt_source.py:50
  - services/router/src/contextunity/router/service/shield_check.py:100
summary: "Four security tests still pass when the underlying guard is removed: Brain tenant spoofing readback filters out the written kind/source, and three Router checks (IntrospectRegistrations prompt-lookup tenant check, resolve_node_prompt empty Shield fallback, get_shield_check_channel URL change invalidation) lack mutation-killing assertions."
remediation: "Read tenant-a cells back without kind/source filters and add mutation-killing contract tests for all three Router security checks."
lint_guard:
  kind: not_lintable
  detail: "Test mutation-killing strength against specific security branches is verified directly via mutation checks during impl_review."
```

### finding: test-gate-lanes-and-live-hygiene-gaps

```yaml
finding_id: DEF-014
category: reliability
severity: medium
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (cee0efcc): added runtime-discovered 128-test Router in-proc pass to local Router lane in scripts/test_gate.py, forwarded docker_environment to compose ps/port in scripts/test_gate_live.py, and cleaned up Redis db 15 registration keys in live Router tests (verified 0 leftover keys)."
owner_spec: P-309
owner_task: test-hygiene-security-coverage-and-gate-lanes
affected_paths:
  - scripts/test_gate.py
  - scripts/test_gate_live.py
  - tests/integration/router/test_register_manifest_foreign_project.py
  - tests/integration/router/test_registration_rollback.py
locations:
  - scripts/test_gate.py:1
  - scripts/test_gate_live.py:55
  - tests/integration/router/test_register_manifest_foreign_project.py:1
  - tests/integration/router/test_registration_rollback.py:1
summary: "Local Router test lane skips 11 Router in-proc suites; test_gate_live.py postgres_context calls compose ps/port without CU_ISOLATED_POSTGRES_PASSWORD env; two live Router tests leak 6 Redis db 15 registration keys per run."
remediation: "Add in-process Router cases to the local Router lane in scripts/test_gate.py, pass Compose environment to ps/port in postgres_context, and delete leaked registration keys in both live tests."
lint_guard:
  kind: not_lintable
  detail: "Test-gate lane routing and live teardown cleanup are verified by tests/test_test_gate.py and live teardown assertions."
```

### finding: inproc-tests-leak-router-process-state

```yaml
finding_id: DEF-015
category: hygiene
severity: medium
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (cee0efcc): added autouse teardown in tests/integration_inproc/conftest.py clearing graph_registry and brain_trace_tools._brain_clients/_brain_client_token_ids (leaked state reduced from 633 to 0)."
owner_spec: P-309
owner_task: test-hygiene-security-coverage-and-gate-lanes
affected_paths:
  - tests/integration_inproc/conftest.py
  - services/router/src/contextunity/router/core/registry.py
  - services/router/src/contextunity/router/modules/tools/brain_trace_tools.py
locations:
  - services/router/src/contextunity/router/core/registry.py:137
  - services/router/src/contextunity/router/modules/tools/brain_trace_tools.py:30
summary: "11 in-process tests leave graphs in global graph_registry and 4 leave cached BrainClient entries in _brain_clients pointing at stopped servers."
remediation: "Clear both graph_registry and _brain_clients in RouterHarness teardown or an autouse fixture in tests/integration_inproc/conftest.py."
lint_guard:
  kind: not_lintable
  detail: "Process-wide fixture state hygiene is verified by before/after registry/cache cleanliness assertions in tests/integration_inproc/."
```

### finding: core-bootstrap-prompt-ref-validation-failure

```yaml
finding_id: DEF-016
category: correctness
severity: critical
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (665074dc): carried resolved main + variant prompts out-of-band in immutable NodePrompts/ResolvedPrompts while keeping RouterGraphConfig extra='forbid', uploaded main + variant prompts to Shield and stripped both from Router bundle when Shield is enabled, attached both when disabled, and verified quoted Shield 'true' and graph named 'nodes'."
owner_spec: P-309
owner_task: core-bootstrap-prompt-refs-and-py-typed
affected_paths:
  - packages/core/src/contextunity/core/sdk/bootstrap/manifest.py
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/src/contextunity/core/manifest/router.py
locations:
  - packages/core/src/contextunity/core/sdk/bootstrap/manifest.py:86
  - packages/core/src/contextunity/core/sdk/bootstrap/manifest.py:445
  - packages/core/src/contextunity/core/sdk/bootstrap/manifest.py:492
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:151
  - packages/core/src/contextunity/core/manifest/router.py:689
summary: "resolve_prompt_refs writes <node>_prompt and <node>_sub_prompts into graph config before RouterGraphConfig validation (extra='forbid'), causing register_and_start to fail and return None under graceful_fallback=True before prompts or variant prompts are copied to Shield; extract_node_prompts and sanitize_router_registration_bundle omit prompt_variants_ref. Must close before BS-006."
remediation: "Carry resolved prompts and variant prompts outside typed graph config until bundle generation (or via an explicit typed field), copy all prompts including variants to Shield when enabled, strip them from the Router bundle when Shield is enabled, decide whether failed bootstrap remains a log-only graceful fallback, and prove register_and_start with Shield on and off on the packaged example for both prompt_ref and prompt_variants_ref."
lint_guard:
  kind: not_lintable
  detail: "Multi-step bootstrap prompt extraction, Shield upload, and bundle sanitization behavior is verified by register_and_start contract tests with Shield enabled and disabled."
```

### finding: router-stream-agent-double-end-event

```yaml
finding_id: DEF-017
category: correctness
severity: critical
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (d4114185): deduplicated astream_tracer_replay end/error events via per-stream replay_owned run tracking and verified compiled-graph StreamAgent execution with runtime_evidence_v1 on and off in test_router_stream_agent_inproc.py."
owner_spec: P-309
owner_task: router-stream-auth-and-evidence-replay
affected_paths:
  - services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py
  - services/router/src/contextunity/router/service/mixins/execution/agent.py
locations:
  - services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py:79
  - services/router/src/contextunity/router/service/mixins/execution/agent.py:181
summary: "With runtime_evidence_v1 enabled, StreamAgent replays node end events already recorded by LangGraph callbacks, raising 'attempt was not started or is already terminal' and failing the stream with INVALID_ARGUMENT."
remediation: "Deduplicate start, end, and error events fed to the recorder so each run id transitions once, and add an in-process StreamAgent test on a compiled graph with runtime_evidence_v1 on and off."
lint_guard:
  kind: not_lintable
  detail: "Event-stream deduplication across LangGraph callbacks and replay is verified by compiled-graph StreamAgent in-process tests."
```

### finding: core-wheel-missing-py-typed-marker

```yaml
finding_id: DEF-018
category: typing
severity: high
status: completed
discovered_at: "2026-12-25"
verified_in: "P-309 (665074dc): shipped packages/core/src/contextunity/core/py.typed verified in built wheel by test_core_testing_distribution_contract.py, exported engram_evidence_identity/requires_engram_owner_receipt in core/engrams.py:__all__, and passed full-workspace basedpyright --warnings with 0 errors."
owner_spec: P-309
owner_task: core-bootstrap-prompt-refs-and-py-typed
affected_paths:
  - packages/core/src/contextunity/core/py.typed
  - tests/contracts/test_core_testing_distribution_contract.py
locations:
  - packages/core/pyproject.toml:49
summary: "contextunity-core declares py.typed in package-data and Typing :: Typed, but the marker file does not exist in packages/core/src/contextunity/core/, so downstream type checkers treat Core and contextunity.core.testing as untyped."
remediation: "Add packages/core/src/contextunity/core/py.typed, assert its presence in the built wheel in test_core_testing_distribution_contract.py, and record follow-up extension type-check verification."
lint_guard:
  kind: not_lintable
  detail: "Wheel packaging contents are enforced directly by test_contextunity_core_wheel_ships_isolated_testing_sdk."
```

### finding: django-mcp-readme-health-and-test-ignore

```yaml
finding_id: DEF-019
category: typing
severity: low
status: completed
discovered_at: "2026-12-29"
verified_in: "P-310 (django-mcp-auth-and-jsonrpc-hardening): README states GET /health is unauthenticated while POST <mount_path> enforces auth, and test_tools_mcp_server.py types auth_verifier as a callable with no type: ignore (0 suppression comments in packages/django)."
owner_spec: P-310
owner_task: django-mcp-auth-and-jsonrpc-hardening
affected_paths:
  - packages/django/README.md
  - packages/django/tests/test_tools_mcp_server.py
locations:
  - packages/django/README.md:166
  - packages/django/tests/test_tools_mcp_server.py:63
summary: "packages/django/README.md implies GET /health enforces auth whereas only POST <mount_path> does, and test_tools_mcp_server.py types auth_verifier as object with '# type: ignore[arg-type]'."
remediation: "Clarify that GET /health is intentionally unauthenticated while POST <mount_path> enforces auth, and annotate auth_verifier as Callable[[str | None, str | None], bool] | None = None to remove the type: ignore."
lint_guard:
  kind: rule
  rules:
    - syntax.suppression_growth
  detail: "syntax.suppression_growth prevents new bare type: ignore suppressions in diff-scoped runs."
```
