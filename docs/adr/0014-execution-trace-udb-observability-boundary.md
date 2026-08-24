# ADR-0014: Execution Trace, UniversalDebugBus, and Observability are Separate Authorities

## Status

Accepted; amended 2026-07-15 with runtime lifecycle, UDB concurrency/evidence
policy, local fault-spool and exporter-profile decisions.

## Context

Historical planning renamed the physical Brain `agent_traces` table to
`event_journal` and later inferred a universal Event Journal product from that
name. The inferred component accumulated incompatible responsibilities:
complete graph journeys, generic workflow events, faults and recovery, cost
accounting, conversation history, security audit, and governance evidence.

The running product has a narrower and useful contract: Router records bounded
graph runs through `LogTrace`, Brain persists and queries them through
`GetTraces` and admin trace RPCs, and Forge renders Graph Journey. Separately,
UniversalDebugBus was conceived as system negative-experience memory. External
telemetry export has different retention and availability semantics again.

## Decision

ContextUnity keeps four distinct authorities:

1. **Execution Trace** is the durable Brain-owned product record for a bounded
   graph/run. It records ordered steps, attempts, tools, normalized token/cost,
   timing, provenance/security flags and terminal success, failure or
   cancellation. `LogTrace`/`GetTraces`, Brain admin trace RPCs and Forge Graph
   Journey remain canonical product surfaces.
2. **UniversalDebugBus (UDB)** is an in-process/domain negative-experience
   subsystem, not a separately deployed service or generic event bus. Immutable
   `FaultOccurrence` facts deduplicate/correlate into `DebugCase` aggregates with
   recurrence, `q_error`, mitigation, resolution, recovery and reopen history.
   Occurrences may reference trace/run/node/step ids but do not copy the trace.
3. **OpenTelemetry** is optional vendor-neutral instrumentation, propagation and
   export. OTLP may send spans/metrics to a Collector or backend such as
   Langfuse, Logfire, Tempo or Jaeger. External telemetry is never ContextUnity
   product storage and exporter failure cannot invalidate Execution Trace or UDB.
4. **Domain evidence** remains with its owner: BrainSynapse for positive/neutral
   learning, Shield Security Audit for security decisions, and explicit
   workflow/review/governance/backup contracts for their state.

Mutable current-run evidence is not a fifth durable authority. The secured
Router entrypoint resolves one immutable `ExecutionIdentity` and creates one
Router-owned `RunRecorder`. Graph/model/tool/control adapters add bounded typed
evidence to it; RouterCensor consumes an immutable `ControlEvidenceSnapshot`.
Brain receives one `TerminalTraceSnapshot` at success, failure or cancellation.
The existing `LogTrace` wire surface is the initial adapter for the semantic
`FinalizeExecutionTrace` operation.

Finalization is idempotent by verified tenant plus graph-run identity and
canonical payload digest. An identical duplicate returns the original receipt;
a conflicting duplicate rejects without overwriting. Phase 4 exposes no partial
active Brain trace and does not mix this model with opportunistic incremental
writes. A future incremental lifecycle requires explicit `StartTrace`, ordered
`AppendSteps(sequence, expected_revision)`, `FinalizeTrace`, recovery and
compaction contracts.

Effectful tool attempts cross one Tool Gateway and produce a closed
`ToolEffectReceipt`: operation/idempotency identity, effect state
(`not_started|committed|unknown|compensated`), replay-safety and bounded
effect/result ref. An exception does not prove non-commit. Automatic retry is
allowed only for read-only work or a replay-safe `not_started` receipt;
`committed`/`unknown` terminates or routes to review.

Routine success does not enter UDB. Positive UDB input is limited to comparable
recovery evidence for an existing negative path. `q_error` cannot decay from
elapsed time alone.

UDB concurrency and evidence semantics are storage-enforced. Every occurrence
carries `fingerprint_version`, producer id and idempotency key. Storage enforces
unique `(tenant_id, producer_id, idempotency_key)`, unique case identity
`(tenant_id, fingerprint_version, fingerprint)`, and compare-and-set updates via
`case_revision`. Brain-internal callers use a local UDB application port rather
than self-gRPC; if that backend fails, they use the independent bounded local
fault spool or a final sanitized log without recursive reporting.

`ErrorEvidencePolicy/v1` compares exposures only when tenant,
fault/operation kind, bounded subject/effect ref, capability/provider class and
policy version match. For unique comparable exposures, with `F` faults and `S`
verified successful exposures:

```text
q_error = (F + 1) / (F + S + 2)
```

Mitigation alone does not increment `S`; time changes neither count. Formula or
comparability changes require a new policy version.

The current physical `event_journal` name is a legacy execution-trace storage
bridge. It does not authorize public `LogEvent`, `QueryEvents`, `/events/`, or
`AdminSearchJournalEvents` APIs. Phase 4 Execution Trace owns its mandatory
retirement through a reversible SQLite/Postgres/RLS/portable/Forge migration to
`execution_traces`; fresh schemas create only the canonical table.

## OTel backend rule

Instrument once. A logical span must not be exported to the same backend through
both a vendor callback and OTLP. Langfuse may be used directly through its
OTLP/HTTP ingestion or through a Collector after attribute, token/cost,
redaction, correlation and deep-trace parity is proven. Existing vendor callback
integration may remain only as a bounded compatibility adapter during that
migration.

Multi-tenant deployment config owns named `ExporterProfile`s: endpoint,
credential ref, protocol/egress policy, queue/batch/flush limits and circuit
breaker. A project manifest selects only an allowlisted `profile_id` and may
narrow sampling; it cannot supply endpoint, headers or credential refs. Router
uses one stable instrumentation/record path and dispatches to isolated
per-profile processor/exporter workers. It never reconfigures a process-global
provider by request, and one profile's queue/circuit cannot block or receive
another profile's records.

Direct endpoint/credential delivery is allowed only in explicit
`single_project_oss_direct` posture bound to exactly one configured project. The
closed credential is ephemeral and stripped before persisted metadata; SSRF and
egress bounds still apply. It rejects startup/use when multiple projects are
registered and never acts as fallback for an unknown/denied operator profile.

A config key is not accepted until a real resolver, initialization path,
production caller, failure isolation and integration test exist. Exported
attributes exclude raw prompts/responses, secrets, tool payloads, exception text
and unbounded user content. In the single-project direct exception, supplied
endpoints remain subject to fail-closed SSRF/egress policy; multi-project
manifests cannot supply endpoints at all.

Shield has three distinct outputs. `SecurityAuditRecord` is its durable,
metadata-only security authority. Shield technical OTel spans are optional
operational telemetry. A direct Shield audit exporter is an optional projection
of committed records through a Shield-owned outbox and audit signal such as
OTLP Logs; it is not Router tracing and external delivery never replaces local
audit durability.

## Consequences

- Forge exposes separate Execution Trace, UDB DebugCase and Security Audit views
  and may federate them by typed evidence references.
- DLQ-0 replay targets idempotent UDB occurrence ingestion, not a catch-all
  journal. Its Phase 4 fallback is a per-instance SQLite/WAL operational spool
  with database uniqueness, transactional state transitions and one writer;
  central/multi-instance HA queue behavior remains deferred.
- DAG lifecycle, model usage and terminal verdict are recorded in the bounded
  Execution Trace; faulting/degraded/unsafe paths additionally report UDB.
- Router model usage crosses one `ModelInvocationGateway` covering base,
  tool-bound, fallback and background invocations; safe telemetry export is an
  adapter of the same normalized records. A protected `ExecutionTraceArtifact`
  may preserve admitted per-attempt model I/O as a Brain-owned Trace child, but
  [ADR-0018](0018-execution-evidence-and-memory-formation.md) forbids treating
  Trace/artifact capture as automatic Conversation History, BrainCell, Engram or
  training-data formation.
- `FinalVerdict` is immutable terminal trace evidence. A delayed
  `OutcomeObservation` is a separate Brain-owned durable record; Brain policy,
  not a Router recommendation, decides eligible BrainSynapse updates.
- The Phase 4 Brain-owned Conversation History implementation slice migrates and removes
  the legacy Episode surface under its own retention/reconciliation/deletion
  authority. Conversation content is never migrated into trace storage or UDB;
  those domains may retain only bounded typed refs/hashes.
- Security, workflow, governance and backup histories retain domain-specific
  contracts rather than projecting all operations into one ledger.
- Local and air-gapped deployments retain product traces and UDB without an
  external observability backend.
- Standard gRPC health and service-registry heartbeats remain liveness
  authority. A Phase 4B degradation projection may adapt bounded dependency and
  fault-spool status for operators, but it is not part of Trace/UDB/spool
  correctness.
- An optional project-local reverse stream may later mirror completed Brain
  traces or relay live OTLP batches for private-network, residency or edge
  deployments. It remains a non-gating
  [planner idea](../../../planner/plans/backlog/ideas/M-platform-project-local-execution-trace-and-otlp-reverse-stream.md),
  not the accepted Phase 4 default and not a second current trace authority.

## Alternatives considered

- **Universal Event Journal for all evidence.** Rejected: incompatible writers,
  schemas, retention, security and read models become one unbounded API.
- **UDB as only an ingestion label over Event Journal.** Rejected: removes the
  negative-experience case, recurrence and recovery semantics.
- **OTel/Langfuse as product trace storage.** Rejected: external availability and
  vendor retention cannot define local product history.
- **Brain traces only, without UDB.** Rejected: complete journeys do not provide
  fault deduplication, resolution/reopen history or negative-learning policy.
- **Two parallel Langfuse pipelines.** Rejected: duplicate spans and cost
  accounting produce inconsistent evidence.
- **Project-controlled OTLP endpoint in a multi-tenant Router.** Rejected:
  arbitrary egress, secret and queue ownership crosses project isolation.
- **Partial Brain traces as RouterCensor state.** Rejected: durable completed
  journey and mutable current control have different consistency/recovery needs.
- **Automatic Trace/node-to-BrainCell ingestion.** Rejected by ADR-0018: execution
  evidence and cognitive-memory governance have different trust, retention,
  provenance and consumer semantics.

## Non-goals

- Selecting every supported observability backend.
- Defining resumable Task DAG/session-state ownership.
- Defining future `ErrorEvidencePolicy` versions beyond accepted v1.
- Replacing domain audit, review, workflow or memory contracts.
