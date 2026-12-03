---
title: "Canonical Vocabulary"
doc_type: guide
---

# Canonical Vocabulary

This glossary defines the names used across ContextUnity code, documentation,
and milestones. Each term carries a status:

- **implemented** — a runtime type, module, or RPC exists; the entry names the source path.
- **planned (`<milestone>`, `<release>`)** — the term is defined by an admitted
  milestone in [`docs/milestones/`](../milestones/) and has no runtime code yet.
- **label** — a descriptive name with no runtime type of its own.

Rejected and legacy names are listed in [Rejected and Legacy Terms](rejected_terms.md).

## Services

| Service | Responsibility | Status |
|---|---|---|
| ContextRouter | Registers projects, compiles manifest graphs, and runs authorized agent graphs with model and tool adapters. | implemented (`services/router/`) |
| ContextBrain | Owns tenant-scoped knowledge, conversations, execution traces, CellEdges, UDB records, and their storage contracts. | implemented (`services/brain/`) |
| ContextWorker | Runs registered jobs and workflows through the configured local (Huey) or Temporal engine. | implemented (`services/worker/`) |
| ContextShield | Owns project key operations, secret access checks, firewall scans, and execution trace artifact protection. | implemented (`services/shield/`) |
| ContextForge | Provides the operator dashboard (Starlette + GridViewSpec) and CLI views over service-owned records. | implemented (`services/forge/`) |
| Citadel | Roadmap label for the Shield security track (effects, tenancy, Constitution). Not a runtime type. | label |

## Extensions and sibling repositories

Extensions live outside this repository and consume platform contracts. They
expect a sibling `../contextunity` checkout.

| Repository | Scope |
|---|---|
| `contextunity-ext-commerce` | Commerce catalogue, supplier, product information, and operations integrations (`EC-*` milestones). |
| `contextunity-ext-kb` | Knowledge Base extension: retrieval and indexing integrations over Brain-owned knowledge (`BS-*` milestones). |
| `contextunity-acdd` | ACDD engine used to validate specs, lint architecture, and coordinate tasks. |
| `projects/` | Consumer applications that register manifests with the platform. |

## Protocol, identity, and configuration

| Term | Definition | Status |
|---|---|---|
| `ContextUnit` | Canonical context envelope shared by all services and SDKs. | implemented (`packages/core/protos/contextunit.proto`, `packages/core/src/contextunity/core/sdk/contextunit.py`) |
| `ContextToken` | Signed capability token carrying tenant, project binding, and permissions; attenuated per graph node. | implemented (`packages/core/src/contextunity/core/tokens.py`) |
| Project manifest | `contextunity.project.yaml`, validated by `ContextUnityProject`; accepts `apiVersion` `contextunity/v1alpha10` (current) and `contextunity/v1alpha8`. | implemented (`packages/core/src/contextunity/core/manifest/models.py`) |
| C0–C3 | Configuration authority layers: C0 deployment/operator, C1 project, C2 graph, C3 node ([ADR-0002](../adr/0002-manifest-first-architecture.md)). | implemented (`packages/core/src/contextunity/core/manifest/`, `services/router/src/contextunity/router/conductor/resolve.py`) |
| `router.graph` | Graph map in the project manifest; `router.tools` declares standalone tools ([ADR-0021](../adr/0021-manifest-v1alpha10-standalone-tools-and-direct-execution.md)). | implemented |
| `@federated_tool` | Decorator for project-side tool handlers executed inside the project perimeter over the Router BiDi stream. | implemented (`packages/core/src/contextunity/core/sdk/tools.py`) |
| PATH L | Local execution path: SQLite storage and the Huey engine on one host. | implemented (`services/worker/src/contextunity/worker/engines/huey_engine.py`) |
| PATH T | Production execution path: PostgreSQL storage and the Temporal engine. | implemented (`services/worker/src/contextunity/worker/engines/temporal_engine.py`) |

## Router

| Term | Definition | Status |
|---|---|---|
| RouterConductor | Cost-aware model selection that resolves C0 `router.yml` policy with the C1 manifest model policy. | implemented (`services/router/src/contextunity/router/conductor/`) |
| Shadower (PII masking) | Router PII masking and anonymization applied to node inputs when `pii_masking` is enabled. There is no `RouterShadower` type. | implemented (`services/router/src/contextunity/router/cortex/shadower/`) |
| `ExecutionIdentity` | Binds a secured run to tenant, principal, project, graph, run, and trace identity. | implemented (`services/router/src/contextunity/router/modules/observability/run_evidence.py`) |
| `FinalVerdict` | Closed terminal verdict a Router run may attach to its Execution Trace. | implemented (`packages/core/src/contextunity/core/sdk/types.py`) |
| `FaultSpool` | Router-instance-local bounded SQLite store for typed UDB evidence when Brain delivery is unavailable. Not a trace store. | implemented (`services/router/src/contextunity/router/cortex/fault_spool_store.py`) |
| RouterArchitect | Goal-to-Task-DAG planner with immune memory recall and a replan loop. | planned (`R-301`, 0.9) |
| NeuroPath | Content-addressed checkpoint chain for autonomous candidates. | planned (`R-301`, 0.9) |
| Task DAG | Dynamic inline or durable task graphs with parallel batch nodes. | planned (`R-201`, 0.9) |
| TOON / ContextProjection | Token-efficient structured encoding for context projection with lossless JSON fallback. Only a test-only feasibility evaluator exists (`services/router/src/contextunity/router/toon_evaluation.py`). | planned (`R-501`, 0.14) |

## Brain

| Term | Definition | Status |
|---|---|---|
| BrainCell | Durable Brain knowledge record with tenant, source, `scope_path`, and visibility policy. | implemented (`services/brain/src/contextunity/brain/service/handlers/cell_write.py`) |
| CellEdge | Brain-owned semantic relation between Cells; writes use `CreateCellEdges` / `ReviseCellEdges`, bounded traversal uses `TraverseCellGraph`. | implemented (`packages/core/src/contextunity/core/_cell_edge_models.py`, `services/brain/src/contextunity/brain/service/handlers/cell_edges.py`) |
| BrainSynapse | Brain-owned attributable action/outcome learning evidence with Q-values. | implemented (`services/brain/src/contextunity/brain/service/handlers/synapses.py`) |
| BrainEngram (Engram) | Governed, compiled Brain knowledge artifact with a `governance_state`; Engram View is its bounded read projection. | implemented (`services/brain/src/contextunity/brain/engrams/`, `packages/core/src/contextunity/core/engrams.py`) |
| Blackboard | Tenant-scoped, expiring scratch data written with `WriteBlackboard` and read by record reference. | implemented (`services/brain/src/contextunity/brain/service/handlers/blackboard.py`) |
| UniversalDebugBus (UDB) | Brain-owned negative-experience records: immutable `FaultOccurrence` input aggregated into `DebugCase`. Not a generic event bus. | implemented (`packages/core/src/contextunity/core/udb.py`, `services/brain/src/contextunity/brain/service/handlers/udb.py`) |
| Conversation History | Brain-owned `ConversationRecord` data with separate query and retention contracts. Not Execution Trace or UDB. | implemented (`services/brain/src/contextunity/brain/service/handlers/memory.py`) |
| Execution Trace | Brain-owned terminal graph/run record stored through `LogTrace` and read through `GetTraces`. | implemented (`services/brain/src/contextunity/brain/service/handlers/traces.py`) |
| Execution trace artifact | Separately stored protected artifact referenced by `ExecutionTraceArtifactRef`. | implemented (`services/brain/src/contextunity/brain/service/handlers/trace_artifact_lifecycle.py`) |
| `OutcomeObservation` | Typed outcome feedback recorded against a run. | implemented (`services/brain/src/contextunity/brain/service/handlers/outcomes.py`) |
| Read Bulkhead | Bounded concurrency guard for Brain reads. | implemented (`services/brain/src/contextunity/brain/service/read_bulkhead.py`) |
| ContextRank | Derived ranking over Brain memory with procedure auto-recall. | planned (`B-202`, 0.13) |
| ContextSnapshot | Encrypted `ContextSnapshot/v1` backup and restore format. | planned (`B-301`, 0.13) |
| ContextSeed | Signed universal memory package and local-first Ecosystem Registry. | planned (`B-501`, 0.14) |

> [!IMPORTANT]
> Invariant: A trace, conversation record, UDB case, Blackboard value, or telemetry signal does not become durable knowledge automatically.

> [!IMPORTANT]
> Invariant: Each record remains under its owning service's tenant checks, authorization, retention, and storage lifecycle.

## Shield

| Term | Definition | Status |
|---|---|---|
| Shield firewall | Prompt and payload scan for injection and policy violations. | implemented (`services/shield/`) |
| Trace artifact protection | `ShieldService.Encrypt` / `Decrypt` protect typed execution trace artifacts with tenant and exact project-bound token checks. | implemented (`services/shield/`) |
| Secret backends | `ShieldConfig.shield_secret_backend` selects the store; the `postgres` and `vault` selectors raise `NotImplementedError` in `services/shield/src/contextunity/shield/secrets/factory.py`. | implemented (env, sqlite) |
| ShieldVault PG | PostgreSQL-backed secret vault with live secret auth and audit. | planned (`S-001`, 0.7) |
| Constitution | Shield classification gate over autonomous candidate artifacts with a non-configurable harmless floor. | planned (`S-202`, 0.10) |

## Worker

| Term | Definition | Status |
|---|---|---|
| Huey engine | PATH L workflow engine. | implemented (`services/worker/src/contextunity/worker/engines/huey_engine.py`) |
| Temporal engine | PATH T workflow engine. | implemented (`services/worker/src/contextunity/worker/engines/temporal_engine.py`) |
| Memory Synthesis | Worker-owned maintenance over admitted Conversation History. | implemented (`services/worker/src/contextunity/worker/jobs/memory_synthesis.py`) |
| WorkerStrongman | Heavy-job execution with budgets. | planned (`W-101`, 0.10) |
| WorkerSandman | Ephemeral Linux sandbox for code execution. | planned (`W-102`, 0.11) |
| WorkerTestMan / WorkerAuditor | Candidate test and audit runs. | planned (`W-201`, 0.11) |

## Forge and tooling

| Term | Definition | Status |
|---|---|---|
| GridViewSpec | Declarative grid/table view protocol (`grid-view-spec` package) used by the Forge dashboard. | implemented (`services/forge/src/contextunity/forge/dashboard/`) |
| ForgeLibrarian | Continuous documentation sync and drift detection. | planned (`F-101`, 0.8) |
| Review Queues | Forge human review of candidates emitting Brain outcome feedback. | planned (`F-201`, 0.12) |
| Lab Mode | Supervised Forge lab with adapters and CLI. | planned (`F-202`, 0.13) |
| ACDD | Architecture- and contract-driven development engine (`contextunity-acdd`) that validates milestone specs, lints architecture and docs, and coordinates task gates. | implemented (external tool; configured by `acdd.yaml`) |

## Decision scope

[ADR-0015](../adr/0015-encrypted-external-object-offload.md) records the
design scope for general-purpose external object protection. Worker's
`S3TraceArtifactArchive` archives protected execution trace artifacts through
their typed lifecycle.

[ADR-0016](../adr/0016-bounded-graph-run-and-durable-goal-workflow.md)
defines the boundary between bounded graph execution and durable multi-run
goal workflow design.
