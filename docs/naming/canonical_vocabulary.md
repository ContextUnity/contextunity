---
title: "Canonical Vocabulary"
doc_type: guide
---

# Canonical Vocabulary

This glossary uses code formatting for identifiers that exist in the current source tree. Design-only concepts are labeled and are not runtime types, APIs, or implementation evidence.

## Current services

| Service | Current responsibility |
|---|---|
| ContextRouter | Registers projects, resolves graph configuration, and runs authorized agent graphs with model and tool adapters. |
| ContextBrain | Owns tenant-scoped knowledge, conversations, execution traces, CellEdges, UDB records, and their storage contracts. |
| ContextWorker | Runs registered jobs through the configured local or Temporal execution path. |
| ContextShield | Owns project key operations, secret access checks, firewall scans, and typed execution trace artifact protection. |
| ContextForge | Provides operator dashboards and CLI views over service-owned records. |

## Extensions

Extensions live outside the five platform services and consume platform contracts.

| Package | Current scope |
|---|---|
| `extensions/commerce` | Commerce catalog, supplier, product information, and operations integrations. |
| `extensions/rag` | Retrieval and indexing integrations over Brain-owned knowledge. |
| `extensions/spatial` | Spatial extension package. Its presence does not make spatial capabilities part of Core service contracts. |

## Project manifest and configuration authority

`contextunity.project.yaml` is the project manifest. The active manifest schema uses `contextunity/v1alpha8`. Deployment configuration, project intent, graph configuration, and node configuration occupy C0 through C3 as defined by [ADR-0002](../adr/0002-manifest-first-architecture.md).

`router.graph` names the graph map in the project manifest. Runtime configuration must resolve from the owning deployment or project source; request payloads do not override deployment-owned security or resource ceilings.

## Brain-owned records

| Term | Current owner and meaning |
|---|---|
| BrainCell | A durable Brain knowledge record with tenant, source, and visibility policy. |
| CellEdges | Brain-owned semantic relations between Cells. Public writes use `CreateCellEdges` and `ReviseCellEdges`; bounded traversal uses `TraverseCellGraph`. |
| BrainSynapse | Brain-owned attributable action or outcome learning evidence. |
| BrainEngram | A governed, compiled Brain knowledge artifact. |
| Conversation History | Brain-owned `ConversationRecord` data with separate query and retention contracts. It is not Execution Trace or UDB. |
| Execution Trace | A Brain-owned terminal graph/run record. `TraceHandlersMixin.LogTrace` validates caller, tenant, project, and user authority before storage; `GetTraces` requires read and user scope. |
| Execution trace artifact | A separately stored protected artifact referenced by `ExecutionTraceArtifactRef`; its identity and lifecycle are independent of trace JSON. |
| Blackboard | Tenant-scoped, expiring scratch data. `WriteBlackboard` returns record references; `ReadBlackboard` accepts caller-supplied IDs; `PruneExpiredBlackboard` removes expired values. |
| UniversalDebugBus (UDB) | Brain-owned negative-experience records. `FaultOccurrence` is immutable input; `DebugCase` aggregates fault and recovery evidence. It is not a generic event bus. |

> [!IMPORTANT]
> Invariant: A trace, conversation record, UDB case, Blackboard value, or telemetry signal does not become durable knowledge automatically.

> [!IMPORTANT]
> Invariant: Each record remains under its owning service's tenant checks, authorization, retention, and storage lifecycle.

## Router execution evidence

`ExecutionIdentity` binds a secured run to tenant, principal, project, graph, run, and trace identity. The `RunRecorder` contract accepts bounded evidence from runtime adapters; it does not own durable Brain state. Brain stores terminal trace data through `LogTrace` and serves it through `GetTraces` and admin trace RPCs.

`FaultSpool` is a Router-owned bounded local delivery store for typed UDB evidence when direct Brain delivery is unavailable. It is not a product trace store or a generic event journal.

## Shield protection boundary

`ShieldService.Encrypt` and `ShieldService.Decrypt` protect typed execution trace artifacts using `ProtectExecutionTraceArtifactRequest` and `UnprotectExecutionTraceArtifactRequest`. `TraceArtifactProtector` uses Fernet and a keyed content digest; the service checks verified tenant and exact project-bound token identity before protection or unprotection.

Shield implements `env` and `sqlite` secret backends. `postgres` and `vault` appear in the configuration enum but their factories raise `NotImplementedError`.

## Current record names and decision scope

Use Conversation History and `ConversationRecord` for current conversation data.

Brain stores durable execution traces in `execution_traces`.

[ADR-0015](../adr/0015-encrypted-external-object-offload.md) records the
design scope for general-purpose external object protection. Worker's
`S3TraceArtifactArchive` archives protected execution trace artifacts through
their typed lifecycle.

[ADR-0016](../adr/0016-bounded-graph-run-and-durable-goal-workflow.md)
defines the boundary between bounded graph execution and durable multi-run
goal workflow design.
