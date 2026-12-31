---
id: P-002
title: Service Principal Execution Trace Artifact Identity and Authorization
doc_type: contract
status: planned
services:
- core
- brain
- router
- shield
- worker
release: '0.7'
depends_on:
- R-102
- P-001
- S-003
- B-002
- R-104
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/execution_trace_artifacts.py
- packages/core/src/contextunity/core/sdk/execution_trace.py
- packages/core/src/contextunity/core/sdk/types.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_auth.py
- services/brain/src/contextunity/brain/payloads/terminal_trace_identity.py
- services/router/src/contextunity/router/modules/models/model_io_capture.py
- services/shield/src/contextunity/shield/trace_artifact_protector.py
- services/worker/src/contextunity/worker/trace_artifact_archive.py
- packages/core/tests/test_execution_trace_artifacts.py
- services/brain/src/contextunity/brain/service/helpers.py
- services/brain/src/contextunity/brain/service/handlers/traces.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_hot.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_lifecycle.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_support.py
- services/brain/src/contextunity/brain/storage/trace_artifact_user_binding.py
- services/brain/src/contextunity/brain/storage/sqlite/trace_artifacts.py
- services/brain/src/contextunity/brain/storage/sqlite/_trace_artifact_hot.py
- services/brain/src/contextunity/brain/storage/sqlite/_trace_artifact_offload.py
- services/brain/src/contextunity/brain/storage/sqlite/_trace_artifact_purge.py
- services/brain/src/contextunity/brain/storage/postgres/store/trace_artifacts.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_rows.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_hot.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_offload.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_purge.py
- services/shield/src/contextunity/shield/service/trace_artifact_authorization.py
- services/shield/tests/test_trace_artifact_protector.py
- tests/integration_inproc/brain/test_trace_artifact_handlers_inproc.py
- tests/integration_inproc/test_shield_trace_artifacts_inproc.py
- tests/integration/brain/postgres/test_trace_artifact_postgres_live.py
- services/brain/tests/test_terminal_trace_v1.py
- services/brain/tests/test_trace_artifact_storage.py
- services/router/src/contextunity/router/service/mixins/execution/execution_trace_finalization.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py
- services/router/src/contextunity/router/service/mixins/execution/tool.py
- services/router/src/contextunity/router/modules/observability/run_evidence.py
- services/router/tests/unit/test_execute_tool_traces.py
- services/router/tests/models/test_model_io_capture.py
- services/router/tests/unit/test_runtime_evidence_identity.py
- tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py
- services/worker/tests/test_trace_artifact_archive.py
- services/worker/tests/trace_artifact_archive_support.py
- tests/integration_inproc/worker/test_trace_artifact_archive_inproc.py
invariants:
- 'INV-ARTIFACT-SERVICE-PRINCIPAL: ExecutionTraceArtifactIdentity supports verified service principal identities without synthetic user fabrication. user_id is nullable when token.token_id is present and cryptographically verified.'
- 'INV-BRAIN-SERVICE-TRACE-AUTH: Brain LogTrace and artifact reservation endpoints authorize service tokens with verified project binding and trace:write permissions, validating artifact bindings against the trace principal.'
- 'INV-FAIL-CLOSED-PRINCIPAL-ISOLATION: Service principal artifacts are isolated strictly within tenant and project boundaries under ADR-0017. Missing principal or mismatched tenant/project fails closed.'
---

# Service Principal Execution Trace Artifact Identity and Authorization

## Outcome and Purpose

Align the protected model I/O execution trace artifact contracts ([ADR-0018](../../adr/0018-execution-evidence-and-memory-formation.md)) with the signed project and service token authorization model ([ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md)).

R-102 preserves `token.user_id = None` for ordinary service traces. Router
rejects both required and best-effort protected capture for a userless service
token before provider execution. Core artifact identity and Brain artifact
authorization currently require a non-empty user identity. This milestone
replaces that capture restriction only after the complete service-principal
path is verified.

The source proposal is [service principal artifact identity](../../plans/archive/service-principal-trace-artifact-identity.md).
[P-001](archive/P-001-token-identity-unification.md) owns token issuance, UUID transition
and accepted principal identifier syntax, including DEF-002. P-002 consumes that
contract; it does not change token generation or grant permissions by token shape.

## Governing contract

- ADR-0017: resolve authority from the verified token, enforce tenant permissions
  and signed project binding at infrastructure boundaries. Payload identity never
  grants access. Preserve the existing caller-token propagation contract.
- Resolve `principal_id` from verified `token.user_id` when present, otherwise
  verified `token.token_id`, using the shared P-001 contract. Preserve nullable
  `user_id`; never fabricate a user. Carry an explicit user/service discriminator
  with principal identity so equal strings cannot alias the two principal kinds.
- Bind the same typed principal through Router execution identity, terminal trace,
  artifact identity, Shield protection, Brain persistence and artifact readback.
  Two absent user IDs do not establish ownership. Require matching principal kind
  and ID plus tenant, project, trace, run and provider-attempt bindings.
- ADR-0018: retain the deterministic artifact key
  `(tenant, project, graph_run, provider_attempt, artifact_kind)`. Principal binding
  is immutable authorization metadata. Same key and digest is idempotent; changed
  owner or digest conflicts. Preserve encrypted identity/AAD integrity, archive
  receipts and purge tombstones. Do not change retention or memory promotion.
- Preserve dedicated permissions for write, read and lifecycle operations. A
  service writer receives no automatic artifact-read or lifecycle capability.
  Same-principal access still requires the operation's capability. Existing
  privileged access is admitted only by the existing explicit authorization policy.
- Missing or mismatched principal, tenant or project fails closed using native
  ContextUnity exceptions and centralized gRPC mapping. Authentication/authorization
  failure causes no provider call, reservation or plaintext disclosure.
- Preserve existing user-owned artifacts: absent new principal metadata may resolve
  only to the stored non-empty user under an explicit user-only compatibility rule.
  Never infer a service owner from null user IDs or the requesting service token.

## Production path and proof obligations

`ExecuteTool / ExecuteAgent -> verified runtime identity -> model I/O capture ->
Brain reserve -> Shield protection -> Brain finalize / LogTrace -> authorized
artifact read -> Shield unprotect`.

Extend existing test suites with user/service positive cases and wrong principal,
same-ID/different-kind, wrong tenant/project, missing capability and forged-payload
negative cases. Cover SQLite and PostgreSQL storage, hot and archived identities,
purge tombstones, user-only compatibility, idempotent retries and conflicting
ownership. Hermetic RPC evidence and live PostgreSQL evidence are separate gates;
live proof requires its configured database and cleanup fixture. Preserve current
payload bounds, encryption, cancellation and retention policy.

Before Build, inspect every scoped owner and its callers, freeze the additive
wire representation and compatibility handling, and record exact commands from
TESTS.md in the task Contract. Missing ownership or migration authority is an
explicit admission gap, never permission to weaken a principal check.

---

## Tasks in this milestone

### task: artifact-identity-service-principal

```yaml
task_ref: artifact-identity-service-principal
depends_on:
  - R-102
  - P-001
target: Support nullable user_id and verified service principal identity in ExecutionTraceArtifactIdentity and wire serialization
contract_revision: 2
scope:
- packages/core/src/contextunity/core/sdk/execution_trace_artifacts.py
- packages/core/src/contextunity/core/sdk/types.py
- packages/core/src/contextunity/core/sdk/execution_trace.py
- packages/core/tests/test_execution_trace_artifacts.py
tags: [default]
status: planned
invariants:
- INV-ARTIFACT-SERVICE-PRINCIPAL
acceptance_criteria:
- "GIVEN a verified service principal WHEN ExecutionTraceArtifactIdentity is built and serialized THEN user_id stays None, the typed principal kind and id round-trip, and owner/digest conflicts on the ADR-0018 key are rejected."
```

#### Contract and Acceptance Criteria
- `ExecutionTraceArtifactIdentity` in `packages/core/src/contextunity/core/sdk/execution_trace_artifacts.py` allows `user_id: str | None = None`.
- Artifact and terminal wire contracts carry the same typed principal kind and ID, resolved from verified authority. Nullable user ID alone never identifies an owner.
- Preserve the ADR-0018 deterministic key and reject owner/digest conflicts, including across serialization and persisted user-only compatibility.
- Wire serialization and projection models in `packages/core/src/contextunity/core/sdk/types.py` preserve nullable `user_id` across gRPC ContextUnit boundaries.
- Seam test verifies schema instantiation, serialization roundtrip, and immutable hashing with and without `user_id`.

---

### task: brain-trace-artifact-service-auth

```yaml
task_ref: brain-trace-artifact-service-auth
target: Authorize service tokens in Brain LogTrace and artifact reservation, validating artifact bindings by verified principal
contract_revision: 2
depends_on:
- artifact-identity-service-principal
- S-003:master-key-purpose-separation
- B-002:brain-handler-authorization-closure
scope:
- services/brain/src/contextunity/brain/service/helpers.py
- services/brain/src/contextunity/brain/service/handlers/traces.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_auth.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_hot.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_lifecycle.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_support.py
- services/brain/src/contextunity/brain/storage/trace_artifact_user_binding.py
- services/brain/src/contextunity/brain/storage/sqlite/trace_artifacts.py
- services/brain/src/contextunity/brain/storage/sqlite/_trace_artifact_hot.py
- services/brain/src/contextunity/brain/storage/sqlite/_trace_artifact_offload.py
- services/brain/src/contextunity/brain/storage/sqlite/_trace_artifact_purge.py
- services/brain/src/contextunity/brain/storage/postgres/store/trace_artifacts.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_rows.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_hot.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_offload.py
- services/brain/src/contextunity/brain/storage/postgres/store/_trace_artifact_purge.py
- services/shield/src/contextunity/shield/service/trace_artifact_authorization.py
- services/shield/src/contextunity/shield/trace_artifact_protector.py
- services/shield/tests/test_trace_artifact_protector.py
- tests/integration_inproc/brain/test_trace_artifact_handlers_inproc.py
- tests/integration_inproc/test_shield_trace_artifacts_inproc.py
- tests/integration/brain/postgres/test_trace_artifact_postgres_live.py
- services/brain/src/contextunity/brain/payloads/terminal_trace_identity.py
- services/brain/tests/test_terminal_trace_v1.py
- services/brain/tests/test_trace_artifact_storage.py
tags: [default]
status: planned
invariants:
- INV-BRAIN-SERVICE-TRACE-AUTH
- INV-FAIL-CLOSED-PRINCIPAL-ISOLATION
acceptance_criteria:
- "GIVEN a verified service token with trace:write in its bound project WHEN it reserves and finalizes an artifact THEN Brain stores the typed principal binding; a wrong principal kind, tenant, project, or missing capability fails closed on SQLite and PostgreSQL."
```

#### Contract and Acceptance Criteria
- Brain authorizes service writes from verified principal identity, operation permissions, tenant scope and signed project binding. Null user equality never grants access; keep generic user-only authorization semantics intact for unrelated callers.
- `validate_terminal_artifact_binding` compares typed principal ownership and all existing trace bindings, including userless traces. Hot reads, archived reads and lifecycle operations validate stored ownership independently of payload assertions.
- Shield protection/unprotection preserves the complete immutable identity and existing crypto authorization. SQLite and PostgreSQL retain owner bindings in envelopes, archive receipts and tombstones.
- `trace_artifact_auth.py` authorizes `ReserveExecutionTraceArtifact` for verified service tokens possessing `trace:write` capability within the bound project.
- Tests verify Brain stores, binds, and retrieves protected artifacts submitted under authenticated service tokens.

---

### task: router-model-io-service-capture

```yaml
task_ref: router-model-io-service-capture
target: Update Router model I/O capture and execution trace finalization to emit clean service principal artifact identities
contract_revision: 2
depends_on:
- brain-trace-artifact-service-auth
- R-104:router-dead-code-layering-and-perf
scope:
- services/router/src/contextunity/router/modules/models/model_io_capture.py
- services/router/src/contextunity/router/service/mixins/execution/execution_trace_finalization.py
- services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py
- services/router/src/contextunity/router/service/mixins/execution/tool.py
- services/router/src/contextunity/router/modules/observability/run_evidence.py
- services/router/tests/unit/test_execute_tool_traces.py
- services/router/tests/models/test_model_io_capture.py
- services/router/tests/unit/test_runtime_evidence_identity.py
tags: [default]
status: planned
invariants:
- INV-ARTIFACT-SERVICE-PRINCIPAL
acceptance_criteria:
- "GIVEN a userless service token WHEN Router captures model I/O THEN the artifact identity carries user_id=None and the service principal, and authorization denial still happens before provider execution in both capture modes."
```

#### Contract and Acceptance Criteria
- `model_io_capture.py` constructs `ExecutionTraceArtifactIdentity` with `user_id = token.user_id` (leaving it `None` for service tokens) instead of forcing `principal_id` into `user_id`.
- `terminal_trace_wire` in `execution_trace_finalization.py` projects nullable `user_id` into the wire model without fabricating `service:<token_id>` strings.
- `runtime_evidence_identity.py` preserves `token_id` in `principal_id` for execution auditing while isolating user authorization semantics.
- Enable both required and best-effort service protected capture only after principal authorization and reservation readiness checks. Authorization denial remains before provider execution in both modes. Preserve existing best-effort handling of operational storage failures and required-capture failure semantics.
- Extend existing unit tests for ordinary userless traces, successful service capture, unavailable capture and denied principal/capability paths.

---

### task: service-trace-artifact-roundtrip

```yaml
task_ref: service-trace-artifact-roundtrip
target: Prove end-to-end protected model I/O capture and Brain readback for userless service tokens under the in-process roundtrip harness
contract_revision: 2
depends_on:
- router-model-io-service-capture
scope:
- tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py
- services/router/tests/unit/test_execute_tool_traces.py
- services/worker/src/contextunity/worker/trace_artifact_archive.py
- services/worker/tests/test_trace_artifact_archive.py
- services/worker/tests/trace_artifact_archive_support.py
- tests/integration_inproc/worker/test_trace_artifact_archive_inproc.py
tags: [default]
status: planned
invariants:
- INV-ARTIFACT-SERVICE-PRINCIPAL
- INV-FAIL-CLOSED-PRINCIPAL-ISOLATION
acceptance_criteria:
- "GIVEN ExecuteTool and ExecuteAgent under an authenticated userless service token WHEN the in-process roundtrip runs THEN capture, Brain readback, Worker archive/restore, and purge evidence preserve the service owner binding."
```

#### Contract and Acceptance Criteria
- Preserve service owner binding across Worker archive/restore and purge evidence, using the existing explicit lifecycle authority rather than impersonating the original caller.
- Integration test in `tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py` executes `ExecuteTool` and `ExecuteAgent` with an authenticated service token (`user_id = None`, valid `token_id`, project binding).
- Verifies protected model I/O capture reservation succeeds with Brain, records valid artifact ref, and persists terminal trace without errors.
- Verifies reading back the trace and its protected artifact payload via Brain client returns full model request/response contents.
