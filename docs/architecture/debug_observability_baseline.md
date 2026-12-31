---
title: "Debug and Observability Baseline"
doc_type: architecture
---

# Debug and Observability Baseline

Canonical decision: [ADR-0014](../adr/0014-execution-trace-udb-observability-boundary.md).

The runtime preserves four distinct evidence lanes.

## Execution Trace

> [!IMPORTANT]
> Invariant: Brain owns the canonical terminal Execution Trace and its
> idempotency; external telemetry does not replace or reconcile that record.

- A secured Router run resolves one immutable `ExecutionIdentity` and one
  `CorrelationContext`, including the active registration hash when registration
  persistence provides one. The gate-on runtime owns one mutable `RunRecorder`,
  exposes only bounded raw-content-free control snapshots, and closes one
  immutable terminal snapshot. Brain remains terminal persistence, never live
  control state.
- `ExecutionIdentity.principal_id` is the verified token's `user_id`, otherwise
  its `token_id`, copied verbatim. Newly issued root, session and service
  `token_id` values are canonical UUIDv4. Signed tokens without `token_kind` may
  keep a bounded legacy ID, starting with a letter or digit, while Core's
  code-owned compatibility window is open; other IDs fail verification. User IDs
  need not be UUIDs, and every principal must be a bounded canonical identifier.
- A userless run keeps `effective_user_id` empty, so its ordinary terminal trace
  has no user. Protected model-I/O capture requires a `user_id` and is denied
  before execution under both `required` and `best_effort` failure policies.
- The terminal path is the Router product default. An explicit rollback gate
  may use the legacy writer only with empty prompt/answer content, typed failure
  codes, no detailed step payloads, and no episode write.
- `RuntimeRunRecorder` keeps the existing `BrainAutoTracer` span tree only as a
  terminal presentation projection. Its enclosed typed recorder is the sole
  authority for control evidence and terminal status/reason; raw exception text
  is not copied into gate-on trace evidence. Durable Brain finalization, not a
  process-local claim, owns idempotency.

### Finalization and retention
- Router writes one bounded graph/run record through the typed
  `FinalizeExecutionTrace` application port over `LogTrace`. Brain persists and
  queries it through `GetTraces` and admin trace RPCs; Forge renders Graph
  Journey.
- Router writes the canonical `contextunity.execution-trace/v1` terminal
  schema, and Brain accepts that schema at the live finalization boundary. The
  one-shot storage migration recognizes historic v1 through v8 inputs and
  normalizes them to canonical v1; those historic forms are not current write
  contracts.
- Dispatcher reflection and `router_reflect` may use their characterized writer
  only on the temporary gate-off path. An active `RunRecorder` suppresses those
  duplicate writers; the shared finalizer is then the sole trace authority.
- Brain identifies the record by Router `trace_id` and enforces uniqueness on
  `(tenant_id, graph_run_id)`: an identical digest returns the original receipt,
  while a conflicting digest is rejected without overwrite. A Brain outage may
  therefore be retried with the same terminal request.
- Tenant-scoped retention uses the typed `ApplyExecutionTraceRetention`
  ContextUnit RPC with an explicit age threshold and exact evidence hash. The
  caller needs both retention (`MEMORY_WRITE`) and trace (`TRACE_WRITE`)
  authority; SQLite and Postgres preserve recent and other-tenant records.

### Evidence and display
- Prompt evidence never contains raw prompt text. User evidence is a bounded
  redacted preview. Registered system prompt text is available only through the
  authorized exact tenant/project/ref/version Router owner lookup; denial,
  unavailability, or version mismatch leaves the preview and explicit status.
- Trace storage is required product behavior and cannot depend on an external
  exporter. Fresh schemas and runtime readers use `execution_traces`; no generic
  event-journal table or RPC is part of the current Brain contract.
- Forge reads list/detail data through Brain admin trace RPCs. For a closed
  `contextunity.execution-trace/v1` record, root `input_tokens`,
  `output_tokens`, and `cost_micros` are the sole accounting authority; display
  steps, pricing estimates, and Langfuse/OTel data never reconcile or replace
  them.

## Task-DAG and RouterChronos control projection

`task_dag_lifecycle_v1` is a default-off Router C0 enrichment gate resolved once
at secured execution ingress.  Gate-on retains the same sole `RunRecorder` and
adds no event store, scheduler, Blackboard controller or incremental Brain
writer.  RouterChronos is process-local to one graph run: it resolves the C0
wall-time, node-attempt and graph-cycle bounds once, denies new work after a
budget/deadline decision, and emits only closed, raw-content-free control
records.  It is not a durable wait/resume or cross-run scheduling authority.

```mermaid
flowchart LR
  ingress[secured execution ingress] --> chronos[RouterChronos bounds]
  chronos --> secured[secure graph node]
  secured --> contribution[PassByRef GraphContribution]
  contribution --> frame[CoordinationFrame fan-in]
  chronos --> recorder[sole RunRecorder]
  frame --> recorder
  recorder --> terminal[one TerminalTraceSnapshot]
  terminal --> brain[Brain LogTrace]
  brain --> forge[Forge Graph Journey]
```

The diagram is a bounded manifest/runtime topology projection: it exposes
stable graph/run, attempt, contribution, join, cycle and deadline identities,
never prompts, node results, tool arguments, exception text or Blackboard
payload bytes.  The compiler closes each fan-out binding/route before execution;
the runtime may select only a declared subset and gate-on branch state retains
only its coordination frame and source binding, not branch payload bytes.
RouterChronos derives each deterministic graph-cycle ID from a distinct
LangGraph superstep at the secured node boundary, so cycle identities are
distinct from node-attempt IDs; each retry records another attempt in the same
scheduler state. Nested model/tool callbacks inherit their secured node
attempt as their Trace parent. Federated final-result receipts are accepted only
when Router recomputes the canonical result digest and the adapter receipt's
operation and idempotency identities match the invocation. Terminal reasons are
closed: `verified_success`, `failed`, `blocked`,
`budget_exhausted`, `cancelled`, `human_review_required`, or
`replan_requested`.  Today static manifests normally have no plan correlation;
when an immutable plan/replan lineage is supplied by an admitted runtime it is
carried as typed IDs/revisions/refs in the same terminal Trace and durable trace
metadata, never used to mutate the executing topology.

## Agentic Ethos model guidance

Every Router-owned LLM call enters `ModelInvocationGateway` with a named,
code-owned `InvocationOrigin`. The gateway derives `InvocationPurpose` from the
complete signed release registry before provider I/O. Agentic planning,
reasoning and tool-sequencing calls receive the verified `core.agentic-ethos`
fragment exactly once; classification, extraction, verification and probe calls
prove `not_applicable` and preserve their request semantics. There is no
optional mode or project/caller override.

`CU_ROUTER_AGENTIC_GUIDANCE_RELEASE_ID` is a C0 operator selection between the
packaged current and signed last-known-good releases. Unknown, incomplete,
tampered or incorrectly signed releases fail Router configuration. A gateway
pins the resolved release for its logical invocation, retries and fallback
attempts; digest failure never selects LKG implicitly. Auto-extraction has its
own registered structured-extraction origin and therefore receives no guidance. Core owns the policy-v1
origin/purpose registry, policy digest, and current/LKG artifact descriptors
used by both Router resolution and Brain validation, so contradictory or
untrusted release evidence fails validation.

Execution Trace model steps and the safe telemetry record carry only origin,
derived purpose, applicability outcome, policy/artifact versions and digests.
Guidance evidence is valid only on logical model attempts; fallback children
reuse the logical decision. Portable v3 archives canonicalize those typed steps
before either storage backend may persist them.
The guidance text, prompt, response and tool messages never enter Trace, UDB,
OTel, logs or errors. Guidance is behavioral input only: it does not grant a
tool capability or authorize an external effect.

## External tracing transport and provider usage details

Brain Execution Trace remains mandatory and authoritative regardless of external
telemetry. Project manifests select only `disabled`, `exporter_profile`, or the
explicit single-project `oss_direct` posture; the product default is `disabled`.
Python vendor callbacks and SDK clients are absent. C0
`observability_export.profiles` owns every OTLP endpoint, credential environment
reference, non-empty project allowlist, HTTPS/private-network policy, queue,
retry, flush, timeout and circuit bound. Public DNS destinations are resolved
off-loop within the profile timeout; every answer must be global, and the checked
IP is pinned while TLS/SNI and `Host` retain the approved hostname. Redirects are
denied, closing rebinding and redirect-based private-network egress. A project
supplies only `profile_id` and may narrow
`sample_ratio`; unknown or cross-project profiles reject before execution.

### Export delivery

Each OTLP profile has an immutable SDK provider, bounded asynchronous queue,
retry/circuit state and client. A failed or full profile cannot block Brain
persistence or receive another project's records. Router queues external export
only after Brain returns a matching durable receipt, and shutdown drains each
profile within its configured budget. One run has at most one external OTLP
transport, preventing duplicate delivery. The OSS-direct exception requires a C0 one-project identity plus endpoint-host
allowlist and an authenticated connection envelope; its credential is removed
from execution metadata before Trace persistence and discarded with its isolated
pipeline.

### Provider usage and protected model I/O

`ProviderUsageDetails/v1` carries at most 32 non-negative unsigned 64-bit
counters admitted by a versioned OpenAI, Anthropic or Google adapter schema.
Stable input/output totals and cost stay first-class. Cache-read,
cache-creation, reasoning, audio and prediction subsets remain absent when a
provider did not report them; they are never fabricated as zero. Brain validates
schema/key/namespace/subset relations and portable archives preserve the closed
per-model-attempt dictionary. OTLP flattens only admitted counters beneath
`contextunity.gen_ai.usage.provider.*`. Exact provider-bound request parts and
visible response/tool-call envelopes may be stored only in a Shield-protected,
Brain-owned per-attempt artifact. The terminal Trace carries a bounded,
URI-free `ExecutionTraceArtifactRef`.

### Trace-artifact archive and projection

Worker can cold-offload ciphertext to a C0 S3-compatible profile using
identity-bound archive/restore CAS; Forge reads content only through Brain with
both `trace:read` and `trace:artifacts:read`. Optional OTLP model content requires
both project `external_projection: redacted` and a C0 profile ceiling of
`redacted`; deterministic redaction is held only in the request-scoped buffer.
Raw prompts, hidden reasoning, credentials, unrestricted provider/tool payloads,
object locations and exception text never enter Trace or external telemetry.

> [!IMPORTANT]
> Invariant: Worker archives only opaque Shield-protected artifact envelopes;
> the archive receipt carries no object URI or credential, and artifact reads
> return through Brain's authorization checks.

## UniversalDebugBus

> [!IMPORTANT]
> Invariant: UDB keeps bounded typed fault and recovery evidence under Brain's
> tenant-scoped contracts; it does not replace Execution Trace or store raw
> prompt, response, or exception text.

- UDB is negative-experience memory implemented through typed domain contracts,
  not another deployed service and not an alias for Execution Trace.
- Typed faults use the shared taxonomy: `agent_fault`, `infra_fault`,
  `upstream_fault`, `policy_fault`, or `reference_fault`.
- Immutable occurrences correlate into `DebugCase` records with recurrence,
  mitigation, recovery, resolution/reopen history and `q_error`.
- Routine success is excluded. A successful retry or probe is accepted only as
  comparable recovery evidence for an existing negative path.
- Brain owns eight named ContextUnit RPCs for occurrence, mitigation, recovery,
  resolve/reopen, single-case and bounded case/recurrence queries. All use
  `trace:write` or `trace:read`, verified token tenancy, and the default-off
  `CU_BRAIN_UDB_ENABLED` C0 gate; `CU_BRAIN_UDB_MAX_QUERY_LIMIT` caps reads.

### Router fault production and delivery
- Router's real Brain-search path is enabled only by `CU_ROUTER_UDB_ENABLED`.
  `CU_ROUTER_UDB_COMPARABLE_RETRY_ENABLED` permits exactly one comparable
  infra/upstream retry after durable fault acknowledgement. Forge exposes the
  authorized `debug-case` CLI consumer; Brain-internal code uses
  `UdbApplication` directly.
- A secured Router `ModelInvocationGateway` reports only failed provider
  attempts. The occurrence takes tenant, trace, graph-run and step IDs solely
  from the ingress-resolved `ExecutionIdentity`; its provider/model comparison
  discriminator is hashed, and it carries no prompt, response, tool input or
  exception text. Completed and cancelled invocations do not enter UDB.
  Gate-off or absent service authority creates no external effect; unavailable
  delivery uses the existing typed Router FaultSpool.

## Router FaultSpool and legacy DLQ-0

- `FaultSpool` is Router's local SQLite/WAL operational outbox for failed
  **typed UDB** delivery. Every Router instance owns its root, writer lease,
  and replay runner.
- Normal direct UDB acknowledgement writes no row. A direct delivery failure
  appends only the closed `FaultOccurrence | RecoveryEvidence` union. Replay
  calls the matching typed Brain RPC: recovery is never converted into a fault.
  An acknowledged `DebugCase` receipt is required before a record becomes
  `replayed`; unavailable or unauthorized tenant authority stays pending or is
  safely poisoned without persisting the remote exception.
- The product default is disabled. Operators enable both
  `CU_ROUTER_UDB_ENABLED` and `CU_ROUTER_UDB_FAULT_SPOOL_ENABLED`, supply a
  private durable local root, and must not place it on shared, network, or
  Router/Worker-mounted storage. `CU_ROUTER_UDB_FAULT_SPOOL_LEGACY_IMPORT_PATH`
  is an explicit one-time C0 source only; it accepts an absolute operator path
  or a `.contextunity/`-local path, rejects traversal, symlinked/non-regular or
  group/world-writable sources, and is bounded by the configured import
  byte/line budgets.
- Generic historical Worker DLQ JSONL is not UDB input. The importer recognizes
  only the exact legacy Router typed-UDB fallback envelope, deduplicates by
  source-line digest, and quarantines every other line without retaining raw
  content. Legacy JSONL remains read-only until an operator independently
  reconciles it.
- `contextunity fault-spool status|list` and Forge's `fault-spool-status` /
  `fault-spool-records` expose only bounded sanitized projections. Router
  `replay`, `discard`, and `purge-terminal` require `admin:write`; status/list
  require `admin:read`. Forge remains read-only and has no replay, discard, or
  purge operation.
- `replayed` and policy-discarded records remain inspectable for the C0 terminal
  retention period. An authorized `purge-terminal` action records its immutable
  actor/time/batch receipt, then removes at most one configured batch of only
  those aged terminal rows. Pending and poison rows are never removed by
  retention; an operator must first make an explicit,
  evidenced disposition. Capacity limits fail closed before a new record is
  written. Raw prompts, responses, secrets, exception text, and unbounded
  payloads are forbidden in both spool and operator projections.

## OpenTelemetry and external backends

- OTel supplies optional instrumentation, context propagation and OTLP export to
  Langfuse, Logfire, Tempo, Jaeger or another configured backend.
- Router's closed model-telemetry handoff carries `registration_hash` only when
  it was resolved by the secured runtime identity. It is a validated bounded
  digest copied to each invocation attempt/record, never caller metadata,
  recomputed exporter state, or the registration bundle.
- External export is neither product trace storage nor UDB/audit authority.
- A logical span is sent to a backend once; callback and OTLP paths cannot
  duplicate it.
- Exporter failure must not fail a successful graph run or erase local product
  evidence.

## Domain evidence

- Positive/neutral learning stays in BrainSynapse or its explicit domain owner.
- Security decisions stay in Shield Security Audit; unexpected/recurrent
  failures may additionally report UDB occurrences.
- Workflow, review, continuity, backup and training state stays with typed domain
  records and links to traces/cases through closed evidence references.
