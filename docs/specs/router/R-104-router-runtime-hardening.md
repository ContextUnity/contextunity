---
id: R-104
title: 'Router Runtime Hardening: Registration Integrity, Fail-Closed Execution Admission, Service-Token Seams, Resource Bounds, and Dead-Code Removal'
doc_type: contract
status: planned
services:
- router
- core
release: '0.6'
depends_on:
- P-001
- P-003
- P-101
- P-102
- R-103
guidance:
  hitl: pro
owners:
- services/router/src/contextunity/router/service/mixins/registration.py
- services/router/src/contextunity/router/service/mixins/persistence.py
- services/router/src/contextunity/router/service/registration_auth.py
- services/router/src/contextunity/router/service/shield_client.py
- services/router/src/contextunity/router/service/stream_executors.py
- services/router/src/contextunity/router/cortex/secure_node_execution.py
- services/router/src/contextunity/router/modules/tools/
- services/router/src/contextunity/router/service/server.py
- services/router/tests/unit/test_registration_integrity.py
- services/router/src/contextunity/router/service/mixins/execution/dispatcher.py
- services/router/src/contextunity/router/service/mixins/execution/tool.py
- services/router/src/contextunity/router/service/mixins/execution/node.py
- services/router/src/contextunity/router/cortex/dispatcher.py
- services/router/src/contextunity/router/cortex/shadower/masking/store.py
- services/router/src/contextunity/router/modules/models/invocation_gateway.py
- services/router/tests/unit/test_execution_admission.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/shield.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py
- services/router/src/contextunity/router/core/memory.py
- services/router/src/contextunity/router/cortex/fault_spool.py
- services/router/src/contextunity/router/modules/models/runtime_gateway.py
- services/router/tests/unit/test_router_service_tokens.py
- services/router/src/contextunity/router/cortex/services/dispatcher.py
- services/router/src/contextunity/router/modules/providers/storage/gcs.py
- services/router/tests/unit/test_runtime_resource_bounds.py
- services/router/src/contextunity/router/
- services/router/pyproject.toml
- packages/core/protos/router.proto
- .acdd/lint/rules.yaml
- services/router/tests/unit/test_router_layering.py
- services/router/tests/unit/_factories/
- services/router/tests/unit/cortex/
- services/router/tests/unit/test_execute_tool.py
- services/router/tests/unit/test_stream_executors.py
- services/router/tests/unit/test_outbound_ssrf_and_async.py
invariants:
- 'INV-ROUTER-REGISTRATION-SSOT: Redis registration state is the single source of truth; idempotency compares the full manifest identity, a failed or replayed registration never deletes or partially publishes graphs, and the gRPC server accepts traffic only after registrations are restored.'
- 'INV-ROUTER-EXECUTION-FAIL-CLOSED: Every execution RPC resolves a project binding, runs Shield input checks, and enforces a run-level budget before execution; an unresolved project, absent check, or None tool allowlist never widens or silently narrows authority.'
- 'INV-ROUTER-SERVICE-TOKEN-SEAM: Router-originated service calls use the configured signing backend and tokens scoped to the callee''s documented permissions; Router never re-signs graph tokens with its own HMAC key or mutates the global signer.'
- 'INV-ROUTER-BOUNDED-RESOURCES: Stream slots, per-tenant spawn counters, and checkpoint savers are bounded and released on every exit path; fallback to an in-memory saver is explicit and observable.'
---

# Router Runtime Hardening

## Outcome and Purpose

Close the non-critical Router findings from the 2026-12-03 audit (`R1`–`R19`,
plus `X5` and `X6` on the Router side) in `0.6`, before Router-facing
milestones in `0.7`+ ([P-002](../platform/P-002-service-principal-trace-artifacts.md),
[S-001](../shield/S-001-shieldvault-pg-auth-parity-and-audit.md),
[R-201](R-201-router-dynamic-task-dag-and-durable-continuation.md)) build on the
same registration, execution, and Shield seams.

The GCS tool hotfix of 2026-12-03 (audit `C6`, `modules/tools/gcs_tools.py`)
lands in `modules/tools/`; re-verify that directory before the first claim.
`toon_evaluation.py` (listed dead in `R18`) is promoted or deleted by
[R-501](R-501-context-projection-toon-and-compression-analytics.md) and stays
out of this milestone.

Authority: [ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md),
[ADR-0021](../../adr/0021-manifest-v1alpha10-standalone-tools-and-direct-execution.md),
[ADR-0022](../../adr/0022-unified-model-pools-execution-strategies-and-gateway-decomposition.md),
[router architecture](../../architecture/router-architecture.md).

---

## Tasks in this milestone

### task: registration-lifecycle-integrity

```yaml
task_ref: registration-lifecycle-integrity
target: "Make manifest registration idempotency, replay, and publication atomic over the Redis SSOT and start gRPC only after registrations are restored"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/service/mixins/registration.py
  - services/router/src/contextunity/router/service/mixins/persistence.py
  - services/router/src/contextunity/router/service/registration_redis.py
  - services/router/src/contextunity/router/service/registration_auth.py
  - services/router/src/contextunity/router/service/server.py
  - services/router/tests/unit/test_registration_integrity.py
status: planned
invariants:
  - "INV-ROUTER-REGISTRATION-SSOT"
acceptance_criteria:
  - "R1 (service/mixins/registration.py:232 + persistence.py _check_manifest_hash): GIVEN a re-registration with the same Redis hash but a stale in-memory manifest WHEN processed THEN the in-memory graph set is refreshed and the current manifest is served."
  - "R2 (persistence.py ~225-264): GIVEN an exception while replaying a stored registration WHEN restore runs THEN the Redis registration is kept and the failure is reported, never deleted."
  - "R8 (registration.py:303-357): GIVEN a registration that fails midway WHEN processed THEN no graph from that bundle is published."
  - "R9 (service/server.py:179 vs 191): GIVEN Router startup WHEN restore_registrations has not completed THEN the gRPC server does not accept execution traffic."
  - "R10 (registration_auth.py; PLAUSIBLE, re-verify): GIVEN a registration bundle whose shield flag disagrees with the deployment auth posture WHEN registered THEN the posture comes from deployment config, not the bundle."
```

### task: execution-admission-fail-closed

```yaml
task_ref: execution-admission-fail-closed
target: "Fail closed when no project binding resolves, run Shield input checks on direct execution RPCs, enforce run-level budgets for graphs, keep None tool allowlists as derive, and enforce PII bypass rules"
contract_revision: 1
depends_on:
  - P-001:principal-token-identity-alignment
  - R-103:provider-cli-subscription-adapters
tags: [default]
scope:
  - services/router/src/contextunity/router/service/mixins/execution/dispatcher.py
  - services/router/src/contextunity/router/service/mixins/execution/tool.py
  - services/router/src/contextunity/router/service/mixins/execution/node.py
  - services/router/src/contextunity/router/cortex/dispatcher.py
  - services/router/src/contextunity/router/cortex/secure_node_execution.py
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py
  - services/router/src/contextunity/router/modules/models/invocation_gateway.py
  - services/router/tests/unit/test_execution_admission.py
status: planned
invariants:
  - "INV-ROUTER-EXECUTION-FAIL-CLOSED"
acceptance_criteria:
  - "R3 (service/mixins/execution/dispatcher.py:52-66): GIVEN an execution request whose project cannot be resolved WHEN dispatched THEN it is rejected with PERMISSION_DENIED and binding checks are never skipped."
  - "R4 (Shield check_user_input missing on ExecuteTool/ExecuteNode in tool.py, node.py): GIVEN Shield enabled WHEN ExecuteTool or ExecuteNode receives user input THEN check_user_input runs before execution and a block verdict stops it."
  - "R5 (invocation_gateway.py:180,675; tool.py:570): GIVEN a graph run without verdict.mid_exec_enabled WHEN it invokes models THEN a run-level BudgetManager bounds total spend exactly as for ExecuteTool."
  - "R6 (cortex/dispatcher.py:97,155): GIVEN allowed_tools=None (derive from manifest) WHEN the dispatcher builds the tool set THEN it derives the manifest allowlist; an explicit empty list still denies all."
  - "R19 (secure_node_execution.py:256-280; MappingStore plaintext fallback in cortex/shadower/masking/store.py): GIVEN a PII bypass attempt or an unavailable encrypted mapping store WHEN a node executes THEN execution fails closed instead of warning, and mappings are never stored in plaintext."
```

### task: service-token-and-shield-seam

```yaml
task_ref: service-token-and-shield-seam
target: "Align Router Shield scan parsing with the Shield response contract, stop graph-token re-signing, configure the signing backend for service-originated calls, and fix tenant/project confusion in Worker platform tools"
contract_revision: 1
depends_on:
  - P-003:token-verification-and-session-caching
  - P-101:exception-hygiene-and-lint
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/tools/security_tools.py
  - services/router/src/contextunity/router/modules/tools/__init__.py
  - services/router/src/contextunity/router/service/shield_client.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/shield.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py
  - services/router/src/contextunity/router/core/memory.py
  - services/router/src/contextunity/router/cortex/fault_spool.py
  - services/router/src/contextunity/router/modules/models/runtime_gateway.py
  - services/router/tests/unit/test_router_service_tokens.py
status: planned
invariants:
  - "INV-ROUTER-SERVICE-TOKEN-SEAM"
acceptance_criteria:
  - "R15 (security_tools.py:27-29; shield_client.py:80-92; platform_tools/shield.py:33-42): GIVEN a Shield scan that returns reason without risk_score WHEN shield_scan parses it THEN a clean verdict passes; graph tokens are forwarded as issued, never re-signed with the Router HMAC kid; the Shield platform tool uses a token carrying shield:check and no nonexistent shield:scan scope."
  - "R16 (core/memory.py:39, cortex/fault_spool.py:254, runtime_gateway.py:83, modules/tools/__init__.py:151, platform_tools/worker.py:74; runtime PLAUSIBLE): GIVEN a Shield or Ed25519 deployment WHEN Router makes a service-originated call THEN it signs through the configured signing backend and the callee verifies it."
  - "R17 (platform_tools/worker.py:137; tools/__init__.py:143-160): GIVEN register_schedules from a platform tool WHEN called THEN project_id is the project, not the tenant; the always-failing worker_execute_code tool is removed until W-102 ships ExecuteCode; no '__global__' tenant token is minted."
```

### task: runtime-resource-bounds

```yaml
task_ref: runtime-resource-bounds
target: "Release stream slots on oversized messages, evict per-tenant spawn counters, and bound or surface the MemorySaver checkpoint fallback"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/service/stream_executors.py
  - services/router/src/contextunity/router/modules/tools/subagent_tools.py
  - services/router/src/contextunity/router/cortex/services/dispatcher.py
  - services/router/src/contextunity/router/modules/providers/storage/gcs.py
  - services/router/tests/unit/test_runtime_resource_bounds.py
status: planned
invariants:
  - "INV-ROUTER-BOUNDED-RESOURCES"
acceptance_criteria:
  - "R7 (service/stream_executors.py:214-215): GIVEN an oversized stream message WHEN rejected THEN the pending slot is released and the slot count returns to its prior value."
  - "R11 (modules/tools/subagent_tools.py:24,172): GIVEN many tenants spawning sub-runs over time WHEN counters age past their window THEN _spawn_counts entries are evicted and memory stays bounded."
  - "R12 (cortex/services/dispatcher.py:166-186): GIVEN the durable checkpointer unavailable WHEN a graph compiles THEN the in-memory fallback is bounded, logged, and visible in health output, or startup fails closed in production posture."
  - "Coordinator item 2026-12-03 (modules/providers/storage/gcs.py GCSProvider.read/write make blocking GCS calls inside async methods): GIVEN concurrent GCS reads and writes WHEN served THEN the blocking client calls run in asyncio.to_thread and other requests keep progressing."
```

### task: router-dead-code-layering-and-perf

```yaml
task_ref: router-dead-code-layering-and-perf
target: "Delete verified dead Router modules and RPC paths, drop unused dependencies, add a layering lint that forbids cortex/modules/core importing service/, split ExecuteTool, and cache compiled dispatcher graphs and tool discovery"
contract_revision: 1
depends_on:
  - registration-lifecycle-integrity
  - execution-admission-fail-closed
  - service-token-and-shield-seam
  - runtime-resource-bounds
  - router-outbound-ssrf-fault-spool-and-async-hardening
  - P-102:cli-isolation-lint
tags: [default]
scope:
  - services/router/src/contextunity/router/
  - services/router/pyproject.toml
  - packages/core/protos/router.proto
  - .acdd/lint/rules.yaml
  - services/router/tests/unit/test_router_layering.py
status: planned
invariants:
  - "INV-ROUTER-EXECUTION-FAIL-CLOSED"
acceptance_criteria:
  - "R13 (modules/tools/sql.py max_rows bypass and multi-statement; no production caller): GIVEN code_map_impact proving zero production callers WHEN cleanup runs THEN modules/tools/sql.py and its registration import in modules/tools/__init__.py:357 are deleted."
  - "R18 (dead connectors api/web stubs, PII session no-op cleanup at cortex/compiler/node_executors/agent_support.py:31-38 and node.py:315, resolve_graph_for_dispatcher, nullcontext blocks; dispatcher graph recompiled per request; discover_all_tools per node): GIVEN the cleanup WHEN complete THEN those symbols are gone, compiled dispatcher graphs are cached per manifest hash, and tool discovery runs once per compile."
  - "R14 (20 files in cortex/modules/core import service/; 590-line ExecuteTool method; legacy facade helpers preparation.py, helpers.py): GIVEN acdd lint --categories arch WHEN run THEN no module under cortex/, modules/, or core/ imports service/, ExecuteTool is split below the code-quality method ceiling, and the legacy facade helpers are removed or folded into their owners."
  - "X5 (ExecuteDispatcher/StreamDispatcher/ExecuteNode without callers) and X6 (unused psycopg dependencies in services/router/pyproject.toml): GIVEN impact proofs across the platform WHEN an RPC has zero callers THEN it is removed from router.proto and the service; psycopg dependencies without imports are dropped."
```

### task: router-outbound-ssrf-fault-spool-and-async-hardening

```yaml
task_ref: router-outbound-ssrf-fault-spool-and-async-hardening
target: "Eliminate router_file_download DNS-rebinding SSRF and blocking http.client/time.sleep (Router side of cross-package AUD-002 U2-013; active U2-035), migrate sync Shield gRPC calls off the event loop (U2-036), enforce tenant scope on FaultSpoolMixin (U2-010), lock MappingStore SQLite access (U2-041), and guard optional otlp_profile imports (U2-102)"
contract_revision: 1
max_net_loc: 420
depends_on:
  - execution-admission-fail-closed
  - service-token-and-shield-seam
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py
  - services/router/src/contextunity/router/modules/tools/security_tools.py
  - services/router/src/contextunity/router/service/shield_client.py
  - services/router/src/contextunity/router/service/shield_check.py
  - services/router/src/contextunity/router/service/mixins/introspection.py
  - services/router/src/contextunity/router/cortex/prompt_source.py
  - services/router/src/contextunity/router/service/mixins/fault_spool.py
  - services/router/src/contextunity/router/service/interceptors.py
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py
  - services/router/src/contextunity/router/modules/observability/external_telemetry_runtime.py
  - services/router/pyproject.toml
  - services/router/tests/unit/test_outbound_ssrf_and_async.py
status: planned
invariants:
  - "INV-ROUTER-EXECUTION-FAIL-CLOSED"
  - "INV-ROUTER-SERVICE-TOKEN-SEAM"
acceptance_criteria:
  - "GIVEN router_file_download, security_tools.py, FaultSpoolMixin, MappingStore, and otlp_profile WHEN exercised THEN outbound downloads use pinned async fetch (0 hits on ARCH-NET-NO-RAW-HTTP-CONNECTION and ARCH-ASYNC-NO-BLOCKING-SLEEP), Shield RPCs use grpc.aio (0 hits on AUDIT-CONC-NO-SYNC-GRPC-CHANNEL-IN-ASYNC-SERVICES), FaultSpool enforces tenant isolation, MappingStore serializes SQLite writes, and otlp_profile imports cleanly without [observability] extras."
```

### task: router-cortex-and-tools-unit-matrices

```yaml
task_ref: router-cortex-and-tools-unit-matrices
target: "Consolidate Router cortex and tool/stream unit suites (test_classify.py < 1,500 LOC, test_brain_executors.py, test_secure_node_lifecycle.py, test_node_executors_agent.py, test_execute_tool.py, test_stream_executors.py) onto shared _factories/ and @pytest.mark.parametrize matrices, and fix the stale docstring at test_memory_injection_retrieval_formatting.py:231 (folded P-307 Router cortex/tools slice)"
contract_revision: 1
max_net_loc: 350
depends_on:
  - router-dead-code-layering-and-perf
tags: [default]
scope:
  - services/router/tests/unit/_factories/
  - services/router/tests/unit/cortex/
  - services/router/tests/unit/test_execute_tool.py
  - services/router/tests/unit/test_stream_executors.py
status: planned
invariants:
  - "INV-ROUTER-EXECUTION-FAIL-CLOSED"
acceptance_criteria:
  - "GIVEN the consolidated Router cortex and tools unit suites WHEN pytest runs THEN all behavioral edge cases pass using shared typed _factories/ and parametrized matrices, test_classify.py drops below 1,500 lines, and acdd docs check passes cleanly."
subtasks:
  - subtask_ref: router-cortex-unit-matrices
    title: "Consolidate test_classify.py (< 1,500 LOC), test_brain_executors.py, test_secure_node_lifecycle.py, test_node_executors_agent.py, and fix test_memory_injection_retrieval_formatting.py:231"
  - subtask_ref: router-tools-and-stream-unit-matrices
    title: "Consolidate test_execute_tool.py and test_stream_executors.py onto shared _factories/ and parametrized matrices"
```
