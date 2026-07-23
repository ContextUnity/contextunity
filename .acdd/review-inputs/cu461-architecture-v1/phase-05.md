# Phase 5: Scope Paths, CellEdges, BrainEngram with Engram View, and Consolidation Cycle

**Version**: 18.9 CU-461 universal SearchScope recovery
**Status**: Engineering plan; CU-461 target contracts complete, G0 blocked pending renewed independent verification
**Complexity**: 🟠 Graph memory + consolidation + derived agent context
**Estimated duration**: living estimate; verify after CP-5 build gates
**Depends on**: Phase 4 Execution Trace and FinalVerdict refs, UDB fault
correlation, BrainSynapse outcome history, BrainCell creation,
ReadQueue/backpressure, and documentation BrainCells under `_doc`

---

## 1. Purpose

Phase 5 turns durable execution evidence into graph-first memory and compiled knowledge surfaces.

Phases 1–4 established Blackboard, PassByRef, BrainSynapse Q-values,
BrainCells, Task DAG/FinalVerdict domain records, durable Execution Traces, UDB
negative-experience cases, verdict loops, and runbook BrainCells. Phase 5 uses
closed owner-validated refs to those foundations to build the memory layer that
agents can navigate before falling back to vectors:

1. canonical **scope-path retrieval** over BrainCells;
2. canonical **CellEdges** / `cell_edges` over the Phase 1 canonical graph-edge table;
3. **Graph-First, Vector-Fallback** retrieval that expands bounded seed evidence
   through CellEdges, resolves related active BrainEngrams, and uses vector
   search only after compiled and raw structured gap filling;
4. **BrainEngram** / `engrams` as compiled, human-readable memory surfaces,
   with separate materialization and governance lifecycles before any compiled
   surface becomes Router-readable;
5. **Engram View** / `engram_view` v0 as the derived agent-facing projection inside the BrainEngram lifecycle, using EngramIndex where appropriate;
6. **TOON v0** as a lossless structured codec for Engram View evidence tables and Phase 5 benchmark fixtures;
7. **Consolidation Cycle** where BrainDreamer plans consolidation, Workers execute activities, and BrainCurator writes BrainEngram outputs;
8. trusted-local cold-export preparation and a typed external-offload candidate
   so Phase 6 can add encrypted S3/R2 offload without redesigning provenance;
9. a P5-X **Headless Lab memory kernel** with equivalent CLI/MCP read surfaces
   so ContextUnity can index its own blueprints and answer source-linked
   architecture questions before the full Forge workspace arrives;
10. a separate P5-X **RouterArchitect candidate** vertical slice for bounded
    plans/docs/scaffolds/patch proposals. It consumes the memory kernel but
    adds no apply, execution, approval or promotion authority.

At CP-5, ContextUnity can answer from graph memory and compiled surfaces, not only raw vector search.

![Phase 5 CellEdges, BrainEngram, Engram View, and Consolidation Cycle](assets/phase5_cell_edges_engrams_consolidation_cycle.svg)

![Phase 5 BrainDreamer-led Consolidation Cycle sequence](assets/phase5_consolidation_cycle_sequence.svg)

![Phase 5 graph-first retrieval cascade](assets/phase5_graph_first_retrieval_cascade.svg)

![Phase 5 Engram View lifecycle](assets/phase5_engram_view_lifecycle.svg)

---

## 2. Non-Negotiable Alignment Decisions

| Decision                                  | Phase 5 rule                                                                                                                                                                                                                                                                                                                                              |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Scope paths are core memory scoping       | `scope_path` means hierarchical memory scope. It is not geospatial product scope. Geospatial/maps/location products remain Spatial Extension concerns.                                                                                                                                                                                                    |
| Scope selection has one typed owner         | CU-461 defines one universal Core `SearchScope` record with `tenant | exact | descendants` modes. It is the sole public search-scope type across callers and retrieval APIs; invalid path/depth combinations reject structurally. Brain converts it with verified auth/config into one private `AuthorizedSearchScope`; one unversioned `SearchCells` replaces cells-only semantics with no compatibility surface. |
| CellEdges are first-class                 | CellEdges / `cell_edges` store semantic relations between BrainCells. They are not BrainSynapses. Phase 5 builds directly on the canonical table created by the Phase 1 preflight.                                                                                                                                                                        |
| Graph-First, Vector-Fallback              | Retrieval constrains scope, expands bounded seed evidence through CellEdges, reverse-resolves all related active BrainEngrams, and assembles a deduplicated multi-Engram context before raw gap fill and vector fallback. RRF is a ranker, not the architecture. |
| BrainEngram is canonical compiled memory  | BrainEngram / `engrams` is the compiled knowledge product written by BrainCurator. It is not raw BrainCell storage.                                                                                                                                                                                                                                       |
| Materialization is not governance          | `materialization_state` tracks `draft | active | superseded | archived | rejected`; `governance_state` independently tracks `provisional | review_required | durable | deprecated | blocked`. Router consumes one typed eligibility decision over the closed allowed-state matrix, never `status == active` alone. |
| Bootstrap confidence is conservative       | Every source records `submitted_confidence`, `effective_confidence`, `source_type`, and `cap_policy_version`. Unknown source types fail closed. Missing/tombstoned/scope-withdrawn sources make dependent Engrams ineligible before Phase 9 automation exists. |
| Engram View v0 uses EngramIndex           | Engram View / `engram_view` is a derived projection of a BrainEngram, not a peer memory object. EngramIndex v0 is an addressable index over BrainCell/CellEdges refs, not canonical knowledge. Markdown BrainEngram remains canonical and regenerates Engram View.                                                                                |
| TOON v0 is lossless structured codec only | Phase 5 may add a minimal TOON codec for structured Engram View sections. Production ContextProjection routing, CAS integration, and ContextSeed packaging remain Phase 10. Speculative halfvec/delta/custom-codec optimization is deferred outside core phases. |
| Prompt-cache readiness starts here        | Stable BrainEngram and Engram View outputs include source hashes and cache metadata so Router can safely use provider prompt caching later.                                                                                                                                                                                                               |
| No mocks-only success                     | CP-5 must prove an end-to-end path from closed owner-validated `EvidenceRef` inputs through ConsolidationRun, BrainEngram, derived Engram View, Router retrieval, and Execution Trace correlation. Unit-only or mocks-only success is insufficient. |
| Consolidation Cycle ownership                     | BrainDreamer initiates/plans; Workers execute activities; BrainCurator writes BrainEngram and its derived Engram View metadata.                                                                                                                                                                                                                           |
| Coordination reuse                       | Consolidation Worker activities reuse the Phase 4 closed `GraphContribution` envelope for bounded draft/result refs. The Brain-owned `ConsolidationRun` remains the durable lifecycle, Router/Worker coordination remains explicit, and Blackboard stores only transient PassByRef payloads; Phase 5 adds no board scan or controller. |
| Worker dual-runtime parity | Full contract in **Worker dual-runtime contract (Phase 5)** below. Consolidation Cycle + trusted-local cold-export preparation. DoD §8. |
| Evidence ownership boundary               | Follow [Execution Traces, UDB, and Observability](../../plans/active/H-platform-execution-traces-udb-observability.md). Phase 5 never introduces or consumes a generic Event Journal. Durable graph-run history stays in Execution Trace; negative experience stays in UDB; Brain aggregates and workflow records own their success/state. Reopened CU-451's protected `ExecutionTraceArtifact/v1` is sensitive observability evidence: Phase 5 may correlate its ref but must not ingest prompt/response content into BrainCells, Synapses, Engrams, consolidation or training merely because it was captured. |
| OTel is optional export                    | Phase 5 may add spans/correlation to the canonical OTel pipeline, including an OTLP/Langfuse backend selected by deployment. OTel is never the BrainEngram, ConsolidationRun, Execution Trace, or UDB store, and absence of an external backend cannot break product history. |
| Phase 4 handoff is a required prerequisite | Before CP-5 starts, the Phase 4 readiness handoff must prove the delivered owner refs and resolvers for FinalVerdict/Task DAG evidence, Execution Trace, UDB DebugCase, BrainSynapse, BrainCell, Conversation History, and the bounded Execution Trace artifact contract. It must separately record `cell_edges` primitives plus retained `GraphSearch` / `CreateKGRelation` as migration input, not as a delivered canonical CellEdge resolver. `WorkflowRunRecord` is not a Phase 4 output and remains a later Worker prerequisite. Phase 5 must not infer either future API from roadmap prose; unknown ids and copied payloads reject. |
| Documentation representation              | Phase 5 documentation, runbooks, retrieval diagrams, and Consolidation Cycle guides are BrainCells under `_doc` with documentation metadata and visibility rules.                                                                                                                                                                                                 |
| LoRA boundary                             | Phase 5 preserves Q-value, typed domain-record, trace-ref, and engram evidence useful for later distillation. LoRA implementation and adapter fidelity testing remain Phase 10. |
| Security boundary                         | Phase 5 can emit policy/security evidence. Sandbox/Constitution/generation hardening is Phase 7.                                                                                                                                                                                                                                                          |
| Extension boundary                        | Concrete network/media transports, desktop/voice surfaces, and geospatial products do not block CP-5.                                                                                                                                                                                                                                                     |
| Tenant proof                              | Scope paths, CellEdges, BrainEngrams and their derived Engram Views, Consolidation Cycle, cold export, `_doc`, `_test`, and `_system` paths re-prove tenant isolation.                                                                                                                                                                                            |
| Flat Memory completion                    | Phase 5 completes the five-module Flat Memory architecture: CellEdges (graph), BrainEngrams (compiled surfaces), and the Consolidation Cycle that consolidates across all modules. All five modules are now active: Blackboard, BrainCell, BrainSynapse, CellEdges, BrainEngram.                                                                                  |
| Federated execution in Consolidation Cycle        | Consolidation Cycle may observe federated tool outcomes when compiling BrainEngrams. Federated execution success/failure patterns should appear in topology engrams so future routing can account for federated tool reliability.                                                                                                                                 |
| Typed route-outcome evidence              | A real runtime owner may preserve typed role/model/tool outcomes when its task contract names the producer and consumer. Selected evaluated outcomes may become BrainSynapses and stable compiled findings may become BrainEngrams. This evidence does not imply a learned coordinator. Phase 5 records bounded phase-local suite/benchmark refs; Phase 7 later owns WorkerTestMan and `TestRunRecord`. |
| Loop evidence is not mutable memory state | A graph iteration remains a Phase 4 Execution Trace step plus typed artifact/domain refs. It does not create a BrainSynapse or BrainCell merely because it occurred. Only independently attributable action/outcome evidence may update BrainSynapse, and only later governed consolidation may produce a stable BrainEngram/procedure. Brain does not resume or schedule Router/Worker loops. |
| Vector memory and Graph-First             | Phase 5 makes Graph-First retrieval primary: scope-path → bounded exact/structured seed evidence → canonical `TraverseCellGraph` → batched evidence-ref→active-Engram lookup → verified multi-Engram context → raw structured/keyword gap fill → bounded vector fallback over canonical `cells`. CP-5 entry requires CP-4A to have migrated synthesis to Brain Conversation History and removed `episodic_events`, Episode RPCs/types and vector indexes; Phase 5 adds no compatibility dependency. |
| Headless Lab memory starts here           | P5-X introduces equivalent CLI/MCP read capability over graph memory and BrainEngrams: blueprint indexing and source-linked architecture Q&A only. It has no proposal or execution endpoint. |
| RouterArchitect candidates are separate   | A separate P5-X vertical slice consumes the Headless Lab read contract and may create bounded plan/doc/scaffold/patch candidates. Phase 6 classifies them, Phase 7 executes/tests accepted artifacts, and Phase 8 adds supervised review. Neither P5-X slice blocks CP-5B or Phase 6 foundation. |
| NeuroPath begins as candidate identity     | RouterArchitect emits the immutable `ArtifactCandidateRef` and initial generated checkpoint from the active [NeuroPath plan](../../plans/active/H-platform-governed-neurogenesis-neuropath-artifact-lifecycle.md). This is provenance only: Phase 5 adds no activation RPC or generated-artifact execution. |
| Candidate planning is not authority       | P5-X candidate output cannot approve itself, bypass Brain/Router/Worker/Shield APIs, execute untrusted code directly, or modify production state. Phase 6/7 add hard security and sandbox gates. |

### Manifest/config alignment

Phase 5 project-manifest scope is limited to target v1alpha8 extensions of already registered typed blocks: `router.config.conductor` for Engram/Dream-aware route evidence after RouterConductor owns it, and existing `router.config.memory` / `brain.config` intent fields only where Phase 5 tasks explicitly consume them through Core schema.

Retrieval, Consolidation Cycle, trusted-local cold export, Engram View, TOON v0, and Synapse aging rollout gates stay in `brain.yml`, `router.yml`, and `worker.yml`. Phase 5 does not introduce a standalone memory manifest, a new top-level manifest section, independent Engram View/EngramIndex durable config authority, or an external-object crypto switch. The allowed target v1alpha8 typed-block updates must update the [Manifest v1alpha8 plan and path inventory](../../plans/active/H-platform-manifest-v1alpha8-config-shape.md#manifest-path-inventory), schema, conformance test, and golden snippet.

### Execution gates and dependency order

Phase 5 is deliberately split to keep one runtime slice reviewable at a time:

1. **CP-5A — compiled graph-memory read plane**: verify the Phase 4 handoff;
   complete CU-461 recovery G0 using the universal Core `SearchScope` and verified caller mappings;
   replace cells-only `SearchCells` directly with one typed unversioned schema
   before CellEdges; land BrainEngram/Curator and Engram
   View/TOON; then switch Router graph-first.
2. **CP-5B — consolidation and offload-candidate proof**: run the BrainDreamer
   → shared Worker activity → BrainCurator cycle; export/read back trusted-local
   cold objects; emit the typed `ExternalOffloadCandidate`; validate the
   immediate encrypted-offload handoff and final Phase 6 readiness.
3. **P5-X — non-gating adoption/migration**: Q-aging rollout, analytical
   dataset-match/Commerce migration, Headless Lab memory access,
   RouterArchitect candidate planning, ACP read-only coding, MiniCPM
   evaluation, and broad operator UX may proceed as their input artifacts land.
   They do not delay the Phase 6 Shield foundation or the first authorized
   encrypted-offload slice.

`CP-5 = CP-5A + CP-5B` remains the Phase 5 release claim. Phase 6 Vault,
Signer, SecurityAudit, policy, and recovery foundation may start from the
verified CP-4 substrate; its external-object runtime additionally waits for the
CP-5B offload candidate. No later-phase handoff bypasses those artifact gates.

---


### Worker dual-runtime contract (Phase 5 — self-contained)

Consolidation Cycle and cold-export preparation may use Worker **activities**.
Those activities are dual-runtime. External S3/R2 upload is not enabled in
Phase 5; it is the Phase 6 ADR-0015 vertical slice.

| Job / activity family | Shared runtime | PATH L | PATH T |
|----------------------|----------------|--------|--------|
| Consolidation Cycle analysis/compilation | `run_*` activity bodies (fetch, group, draft engram, fidelity) | CLI or Huey `StartWorkflow` without Temporal; offline CP-5 must pass | Temporal workflow/activities |
| Cold-export preparation | `run_cold_export` (or equivalent) | Trusted local filesystem + local Worker | Temporal may prepare large batches into trusted staging; external S3/R2 upload remains disabled until Phase 6 |

**Rules**

1. BrainDreamer plans and BrainCurator writes stay Brain-owned on **both** paths.
2. Worker never decides durable Engram policy on either path.
3. CP-5 Consolidation Cycle gate must be provable **without** Temporal for the analysis activities (PATH L), plus Temporal proof when production schedules are claimed.
4. Phase 5 accepts only trusted-local staging. An external S3/R2 destination
   fails closed until Phase 6 supplies the encrypted-offload caller; trigger
   dual-runtime still applies to preparation work.

**Local recipe**

```text
# Brain + local Worker (huey); no temporal
# trigger Consolidation Cycle Worker steps via CLI or StartWorkflow → real run_*
```


## 3. Source Rescan Summary

Phase 5 source anchors:

| Source                                                      | What Phase 5 uses                                                                                                                                                                  |
| ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `website/docs/glossary.md`                                  | Canonical BrainCell, BrainSynapse, CellEdges, BrainEngram, Engram View, Graph-First posture, extension boundaries.                                                                 |
| `website/docs/phase4.md`                                    | Task DAG lifecycle/FinalVerdict records, Execution Trace/UDB boundary, BrainSynapse outcome resolution, ReadQueue/backpressure, runbook BrainCells. |
| `website/docs/phase6.md`, `phase7.md`, `phase8.md`          | Split roadmap: Phase 6 ContextShield, Phase 7 ContextWorker, Phase 8 ContextForge.                                                                                                 |
| `docs_synthesis/06_canonical_model.md`                      | CellEdges separate from BrainSynapse; Consolidation Cycle creates BrainEngram; Engram View is derived for agents.                                                                          |
| `docs_synthesis/07_sequential_plan.md`                      | Phase 5 graph/search/Dream intent and dependency into security phases.                                                                                                             |
| `docs_corrections/06_sequential_plan_corrections.md`        | Historical rationale for Cold Layer ordering; its generic journal wording is superseded by the canonical evidence-ownership boundary above. |
| `planner/roadmap/CURRENT_REALITY.md`                        | Current roadmap: Brain Flat Memory in progress; Router compiler complete; DuckDB analytics plan available; deferred autonomy/distillation.                                         |
| `planning/mess/18_plan_self_evolving_codebase.md`           | Self-evolving codebase plan: Phase 5 creates the Headless Lab Kernel and dogfooding/blueprint indexing substrate; Phase 8 adds full Forge Lab UI; Phase 10 adds LoRA/distillation. |
| `website/docs/self_evolving_platform.md`                    | Current cross-phase self-evolving platform blueprint and Headless Lab Kernel boundaries.                                                                                           |
| `planner/plans/complete/brain/M-brain-duckdb-analytical-engine-in-memory-olap-plan.md` | Historical DuckDB/Parquet evidence only; it is not an active Phase 5 execution authority. |
| Required Phase 4 handoff contract                            | The Phase 4 readiness handoff proves current `SearchCells`/BrainCell, Conversation History, Execution Trace, UDB, FinalVerdict/Task DAG, Synapse, Blackboard and the bounded `ExecutionTraceArtifact/v1` owner. It inventories the existing `cell_edges` storage primitives and retained `GraphSearch` / `CreateKGRelation` as explicit Phase 5 migration inputs. The first canonical `UpsertCellEdges` / `TraverseCellGraph` API, handler, SDK and real caller are Phase 5 milestone 02 outputs, not Phase 4 delivery. Episode and Brain-owned Commerce taxonomy surfaces remain removed. |
| Actual Worker code                                          | Temporal/Huey Worker substrate and `retention.py` maintenance bridge exist; no BrainDreamer-led Consolidation Cycle implementation yet.                                                    |

---

## 4. Current Codebase Alignment

### 4.1 Verified current input and required Phase 4 exit contract

The first column records the checkout baseline; the Phase 5 implementation
baseline is the completed Phase 4 handoff. A legacy RPC visible before Phase 4
is evidence for migration, never permission to preserve it in Phase 5.

| Area                      | Current state                                                                                                                                                   | Phase 5 action                                                                                                                                                                             |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| BrainCell substrate       | Canonical `cells` exists with tenant, content, `struct_data`, `content_hash`, `scope_path`, full-text indexes, and vector index.                                | Expose BrainCell / `cells` scope-path retrieval directly.                                                                                                                                  |
| Scope path storage        | Current Brain uses canonical `scope_path LTREE` on `cells`, `blackboard`, and `synapses`.                                                                       | Normalize all public retrieval APIs on `scope_path`.                                                                                                                                       |
| Search                    | `hybrid_search` already combines vector + text and supports `fusion="rrf"`; handler payload does not expose full scope/ranker controls yet.                     | Harden Graph-First retrieval; expose bounded scope/ranker options through payload/SDK/Router tools.                                                                                        |
| CellEdges substrate       | Canonical `cell_edges` storage/query primitives exist; retained `GraphSearch` and `CreateKGRelation` are migration inputs. Phase 4 delivered no verified `UpsertCellEdges` / `TraverseCellGraph` public slice. | Milestone 02 builds the first canonical payload/RPC/handler/storage/SDK/Router-caller slice, then removes the legacy RPC/DTO/caller surface after parity and zero-call proof; no compatibility bridge. |
| BrainSynapse substrate    | Canonical `synapses` exists with Q-values, generated `q_composite`, fault class, status, and `scope_path`.                                                      | Consolidation Cycle consumes canonical BrainSynapse API; no new Synapse storage path in Phase 5.                                                                                                   |
| Typed evidence refs       | Required CP-4 handoff: durable Execution Trace, UDB negative-experience records, domain-owned Task DAG/FinalVerdict records, and separate Brain-owned Conversation History refs. Phase 5 cannot start until these are code-proven; conversation content is never copied into Trace/UDB. | Consolidation Cycle resolves a closed `EvidenceRef` union through each owner and stores typed refs on BrainEngram without copying source payloads. |
| Worker substrate          | ContextWorker has Temporal/Huey/local execution posture and retention helpers.                                                                                  | Workers execute Consolidation Cycle activities per **Worker dual-runtime contract (Phase 5)** below; BrainDreamer plans; BrainCurator writes. |
| Documentation BrainCells  | Phase 3/4 target docs under `_doc` as BrainCells.                                                                                                               | Phase 5 docs, diagrams, retrieval runbooks, and Engram View test explanations use the same path.                                                                                           |
| BrainEngram / Engram View | No verified current implementation.                                                                                                                             | Introduce target contracts and storage/API with migration-safe feature flags.                                                                                                              |
| Analytical dataset match  | `MatchDuckDB` RPC/SDK/handler and a direct Commerce caller exist for Parquet matching, but expose the private DuckDB engine, Commerce fields, presigned URLs and caller tenant at the Brain boundary. | Phase 5 replaces it with a closed Brain dataset-match contract, private DuckDB adapter, Router `brain_dataset_match` platform tool and real Commerce matcher graph; old RPC/direct caller are deleted after parity and zero-call proof. |
| External object refs | Current PassByRef resolves only Brain Blackboard refs; `s3_uri` is historical/planned vocabulary, not a live resolver. | Phase 5 creates `TrustedLocalObjectRef` plus `ExternalOffloadCandidate`; Phase 6 creates `EncryptedExternalObjectRef` under ADR-0015; CAS addressing remains Phase 10. |
| TOON codec                | No verified current TOON implementation.                                                                                                                        | Add minimal lossless `TOONCodec` v0 in core for structured Engram View sections and tests only.                                                                                            |

### 4.2 Current-to-target transition

| Current implementation                     | Canonical Phase 5 contract               | Required transition                                                                                                                           |
| ------------------------------------------ | ---------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Phase 4 cells-only `SearchCells` plus canonical `cells.scope_path` | One typed unversioned `SearchCells` | Milestone 01/CU-461 uses the resolved universal Core `SearchScope`, completes its caller matrix, then adds the Core-owned cell/final-summary contract under the canonical name. Cells-only/versioned/compatibility surfaces are deleted while deployment and Brain data/index semantics remain unchanged. |
| `cell_edges` primitives plus retained `GraphSearch` / `CreateKGRelation` | First canonical `UpsertCellEdges` / `TraverseCellGraph` slice | Milestone 02 defines the closed contracts and real caller, then atomically retires legacy RPC/DTO/caller surfaces after parity; no compatibility wrapper. |
| `synapses`                                 | BrainSynapse / `synapses` evidence       | Use through canonical Synapse API for Consolidation Cycle evidence, Q decay, and outcome attribution.                                                 |
| Execution Trace / UDB / domain records     | Separate owner APIs and stores            | Use typed refs only: Execution Trace for graph-run history, UDB for negative experience, Task DAG/FinalVerdict for bounded control evidence, canonical BrainCell/CellEdge/BrainSynapse owners for memory evidence, and `ExecutionTraceArtifact/v1` for the sole bounded artifact variant. `WorkflowRunRecord` is deferred. |
| `cells` with `source_type='documentation'` | Documentation BrainCells under `_doc`    | Continue using BrainCell / `cells` API with documentation metadata and explicit visibility.                                                   |
| none verified                              | BrainEngram / `engrams`                  | Add target storage/API, payloads, SDK wrappers, Router retrieval hooks, and tests.                                                            |
| none verified                              | Engram View / `engram_view`              | Add derived `engram_view.index` representation linked to BrainEngram; fallback to Markdown.                                                     |
| none verified                              | TOON v0 structured codec                 | Add lossless encode/decode/token-count primitive for Engram View structured sections; full compression router remains Phase 10.               |
| `MatchDuckDB`                              | Brain typed analytical dataset match      | Migrate the live Commerce caller to Router graph → `brain_dataset_match`; keep DuckDB private and delete the engine/domain-coupled RPC after parity and zero-call proof. |
| Trusted-local ref + external-offload candidate | Cold Layer preparation | Store Phase 5 Parquet in allowlisted trusted staging with source/content integrity. Phase 6 alone turns a candidate into an encrypted S3/R2 object ref; later Phase 10 may re-address it through CAS. |

---

## 5. Phase 5 Scope

### In scope

- One Core-owned `SearchScope` with tenant/exact/descendants modes and one Brain use case; CU-461 directly replaces cells-only `SearchCells` with one typed unversioned cell/final-summary schema in the application repository, with no compatibility period or deployment subsystem.
- The first canonical `UpsertCellEdges` / `TraverseCellGraph` vertical slice over `cell_edges`, with an atomic `GraphSearch` / `CreateKGRelation` cutover after parity.
- BrainEngram / `engrams` target contract and storage/API.
- Engram View / `engram_view` v0 using EngramIndex as a derived projection of the parent BrainEngram.
- Core-owned TOON v0 encoding called first by Engram View generation for closed
  structured evidence rows, with JSON fallback.
- Router Graph-First retrieval after the BrainEngram/View contracts exist.
- BrainDreamer-led Consolidation Cycle using closed FinalVerdict, ExecutionTrace, DebugCase, BrainSynapse, BrainCell, CellEdge, and bounded `ExecutionTraceArtifact/v1` refs. `WorkflowRunRecord` remains deferred and no generic Artifact union is introduced.
- Q-value aging/decay only through canonical Synapse API, with `q_composite` generated/read-only.
- Cold Layer export/readiness for Consolidation Cycle evidence and later Phase 10 compression/backup.
- TestMan golden cases for graph-first retrieval, BrainEngram generation, Engram View fidelity, and Consolidation Cycle runbooks.
- Tenant isolation tests for project tenants, `_doc`, `_test`, and `_system`.
- Local/prod parity for public contracts and payload shapes.

### Not Phase 5 gates

- Concrete network/media transports or generated protocol handlers.
- Desktop/voice product surfaces.
- Geospatial intelligence/maps/location products.
- Sandbox/Constitution/generated-code execution hardening.
- ContextForge dashboard/MCP productization and review UI; Phase 8 also migrates
  useful navigation off target-legacy `/agents/hierarchy/` into typed Graph
  Journey and deletes the heuristic route.
- Generated code/scaffolds, worktree mutation, patch execution or promotion
  before the Phase 6 classification and Phase 7 sandbox contracts.
- LoRA implementation or adapter fidelity testing.
- Production ContextProjection routing, CAS, Borg backup, ContextSeed packaging, and ecosystem exchange.
- Full Memory Linter / Continuity Ledger governance; those build after BrainEngram evidence exists.

### P5-X ACP and local-subscription adoption

The active
[ACP Coding Agent and Local Subscription Model Bridge plan](../../plans/active/M-platform-acp-agent-client-protocol-coding-bridge.md)
is aligned to P5-X as a separate adoption slice after its CP-5A inputs exist. It does not retroactively become a
CP-5 core closure criterion, and CP-5 completion does not imply that the ACP plan is
complete. Promotion from the active plan to executable Linear-backed task(s) remains
required before implementation.

The first release is deliberately bounded: Zed or a headless ACP client launches
`contextunity acp serve`; each `session/prompt` selects the fixed compiled
`coding.readonly.v1` graph; Graph-First retrieval and EngramIndex assemble scoped repo
memory; an optional local-only Codex subscription adapter supplies the model call; and
the prompt produces exactly one bounded graph run / Task DAG / terminal Execution Trace.
No structural graph generation or mid-run graph rewriting is introduced.

All executable subscription slices—LS0 recorded-corpus compatibility spike, LS1 Codex
local-only vertical slice, LS2 separate Claude/Grok evaluation, and LS3 supervision and
developer UX—start here. The adapter is resolvable only by an
interactive OS-user-owned `contextunity local` / `contextunity acp serve` process. It
must fail closed for server, compose, remote Router, scheduled, shared Worker,
multi-user and multi-tenant paths; the project manifest cannot enable it.

### P5-X local small-model evaluation

The active
[MiniCPM5-1B Local Small-Model Evaluation plan](../../plans/active/R-router-minicpm5-local-small-model-evaluation.md)
starts its first executable, non-gating slice in P5-X. It reuses the Phase 3
ModelRegistry/CheapestViable/auto-extract substrate and CP-5A graph-memory outputs without
reopening those gates. A completed CP-5 does not imply that MiniCPM has passed
Model Catalog Qualification.

The bounded P5-X scenarios are a loopback vLLM transport smoke plus one fixed
read-only graph for fact/relation or intent/retrieval candidates and the ACP auxiliary
preprocessing path. MiniCPM emits a closed candidate; deterministic schema, tenant,
capability and policy checks accept or escalate it to a configured safe model. It is not
the global dispatcher, cannot change graph topology, and gains no tool/security/write
authority. Production model-catalog qualification remains blocked on exact text-only
capability resolution and Phase 7B compatible TestMan evidence.

---

## 6. Canonical Data Contracts

Every public request uses an `*Input` model that omits `tenant_id`. The service
derives tenant from `VerifiedAuthContext` and creates a `Stored*`/result model
that carries the resolved tenant. Payload tenant spoofing is rejected, never
overwritten silently. Open `dict`/`Any`, `**kwargs`, `cast`, and untyped row
indexing are forbidden at L4. A JSON object is accepted only at an explicit L2
transport/storage seam as `JsonObject`, then validated into a named closed
domain model before policy or routing code reads it.

### 6.1 Scope path

`scope_path` is the canonical hierarchical memory scope.

| Field        | Required    | Meaning                                                                   |
| ------------ | ----------- | ------------------------------------------------------------------------- |
| `tenant_id`  | yes         | Token-derived tenant scope.                                               |
| `scope_path` | recommended | ltree-compatible hierarchy such as `contextmed.medical_records.oncology`. |
| `scope_kind` | optional    | `project`, `component`, `domain`, `doc`, `test`, `system`.                |
| `source_ref` | optional    | One closed owner-validated `EvidenceRef` variant, never a generic id/payload. |
| `metadata`   | yes         | JSON metadata; no phase-specific SQL columns.                             |

Rules:

- User/project tenants must not begin with `_`.
- `_doc` stores documentation BrainCells only with explicit visibility metadata.
- `_test` stores fixtures and depersonalized golden data excluded from production learning/export by default.
- `_system` stores internal platform records behind platform APIs only.
- Public APIs and storage both say `scope_path` after the Phase 1 preflight.
- Reserved tenants and scope paths are separate axes: `_doc` is a tenant;
  `system.blueprints...` is a valid ltree-compatible scope inside that tenant.
  The scope validator must not reject component paths merely because they do
  not equal `_doc`.

### 6.2 CellEdges

CellEdges are semantic relations between BrainCells.

| Field                       | Required      | Meaning                                                                                                      |
| --------------------------- | ------------- | ------------------------------------------------------------------------------------------------------------ |
| `edge_id`                   | recommended   | Deterministic id or composite key.                                                                           |
| `tenant_id`                 | token-derived | Same tenant as source/target BrainCells unless a platform API explicitly bridges system records.             |
| `source_cell_id`            | yes           | Source BrainCell id.                                                                                         |
| `target_cell_id`            | yes           | Target BrainCell id.                                                                                         |
| `relation`                  | yes           | `supports`, `contradicts`, `depends_on`, `derived_from`, `part_of`, `precedes`, `causes`, `related_to`, etc. |
| `weight`                    | yes           | Edge strength/confidence, bounded `[0.0, 1.0]` unless explicitly migrated data requires normalization.       |
| `evidence_refs`             | recommended   | Closed BrainSynapse, BrainCell, FinalVerdict, ExecutionTrace, DebugCase, or bounded `ExecutionTraceArtifact/v1` refs; no WorkflowRun or generic Artifact ref. |
| `metadata`                  | yes           | Provenance, source, creation policy, phase, review state.                                                    |
| `created_at` / `updated_at` | yes           | Temporal provenance.                                                                                         |

Rules:

- CellEdges are not BrainSynapses.
- Edge creation must verify both endpoint BrainCells are tenant-visible.
- Contradiction/support edges should not silently overwrite existing edges;
  corrections create reviewed CellEdge provenance transitions.

### 6.3 BrainEngram

BrainEngram is the canonical compiled memory surface.

| Field                | Required      | Meaning                                                                             |
| -------------------- | ------------- | ----------------------------------------------------------------------------------- |
| `engram_id`          | yes           | BrainEngram identifier.                                                             |
| `tenant_id`          | token-derived | Project tenant for project knowledge; `_system` only for internal platform engrams. |
| `engram_kind`        | yes           | `topology`, `runbook`, `entity`, `doctrine`, `summary`, `retrieval_index`, etc.     |
| `scope_path`         | recommended   | Scope covered by this engram.                                                       |
| `markdown`           | yes           | Human-readable canonical compiled knowledge.                                        |
| `linked_cell_ids`    | yes           | BrainCells used as source material.                                                 |
| `linked_edge_ids`    | recommended   | CellEdges used as structure/evidence.                                               |
| `source_synapse_ids` | recommended   | BrainSynapse Q/outcome evidence.                                                    |
| `evidence_refs`      | recommended   | Closed refs to source Cell/Edge/Synapse, FinalVerdict, ExecutionTrace, DebugCase, or bounded `ExecutionTraceArtifact/v1` owners; no WorkflowRun or generic Artifact ref. |
| `submitted_confidence` | yes         | Confidence asserted by the source/producer before platform policy.                          |
| `effective_confidence` | yes         | Confidence after the source-type cap and current policy version.                            |
| `source_type`        | yes           | Closed source classification used by the cap policy; unknown values fail closed.            |
| `cap_policy_version` | yes           | Exact policy version/digest that produced effective confidence.                             |
| `materialization_state` | yes        | `draft`, `active`, `superseded`, `archived`, `rejected`.                            |
| `governance_state`    | yes           | `EngramGovernanceState`: `provisional`, `review_required`, `durable`, `deprecated`, `blocked`.                            |
| `content_hash`       | yes           | Hash of canonical Markdown.                                                         |
| `metadata`           | yes           | Consolidation Cycle id, source window, model/tool info, reviewer state.                     |

Rules:

- BrainCurator writes BrainEngram outputs.
- Raw BrainCells remain source material; BrainEngram is compiled from them.
- BrainEngram can be regenerated from closed source refs resolved through their
  owning APIs; copied source payloads and unknown ref kinds are rejected.
- Automatic activation without source evidence is rejected. A privileged human
  proposal may create a review-required draft through a distinct
  `ProposeEngram` input; public `CreateEngram` must not ambiguously choose
  between reject and draft.
- A closed allowed-state matrix defines valid materialization/governance pairs.
  Router receives a typed `EngramEligibilityDecision`; it never infers
  eligibility from either axis alone.
- Phase 5 performs minimum invalidation: missing/tombstoned evidence or
  withdrawn source scope makes a dependent Engram unavailable or stale before
  the next read. Phase 9 adds propagation, DualGating, Linter, review thresholds
  and durable promotion over this same model rather than replacing it.

### 6.4 Engram View v0 with EngramIndex

Engram View is the agent-facing projection of a BrainEngram. It belongs to the BrainEngram lifecycle; it is not independent durable knowledge. Phase 5 introduces `engram_view.index` v0 as a derived, regeneratable EngramIndex surface.

EngramIndex is not a compression-only codec. It is an addressable memory index:
compact headings and summaries carry stable closed `EvidenceRef` variants so an
agent can focus/expand only the evidence it needs through the owning API.
It replaces the older `engram_view.aaak` proposal: EngramIndex has no
encode/decode contract and never claims it can reconstruct canonical knowledge
from a compressed payload.

| Field              | Required      | Meaning                                                                               |
| ------------------ | ------------- | ------------------------------------------------------------------------------------- |
| `engram_view_id`   | yes           | Engram View identifier.                                                               |
| `engram_id`        | yes           | Parent BrainEngram.                                                                   |
| `tenant_id`        | token-derived | Same visibility boundary as parent BrainEngram.                                       |
| `format`           | yes           | `engram_view.index`.                                                                  |
| `format_version`   | yes           | `v0` for Phase 5.                                                                     |
| `payload_ref`      | recommended   | Blackboard/trusted-local ref in Phase 5. If bytes later cross into external object storage, ADR-0015 requires the Phase 6 encrypted-external variant. |
| `source_hash`      | yes           | Hash of parent BrainEngram Markdown.                                                  |
| `content_hash`     | yes           | Hash of Engram View payload.                                                          |
| `token_estimate`   | yes           | Markdown tokens, Engram View tokens, structured-section tokens, reduction percentage. |
| `structured_codec` | optional      | `json` or `toon.v0` for structured evidence sections.                                 |
| `line_refs`        | yes           | Closed stable `EvidenceRef` variants per summary item. |
| `focus_ops`        | yes           | Supported operations such as `focus(line_id)`, `expand(ref)`, and `get_cells(cell_ids)`. |
| `cache_metadata`   | recommended   | Cache key, cache scope, stability, source hash, generated timestamp.                  |
| `fidelity`         | yes           | `passed`, `failed`, `not_checked`, score, suite id.                                   |
| `fallback`         | yes           | Usually `markdown`.                                                                   |
| `metadata`         | yes           | Generation model/rules, redaction status, and typed provenance summary. |

Rules:

- Markdown BrainEngram is canonical in Phase 5.
- Engram View / EngramIndex is derived, disposable, and can be discarded/regenerated from the parent BrainEngram.
- EngramIndex refs address BrainCells and CellEdges, not fragile Markdown line numbers.
- Each ref carries the source/content hash needed to detect stale focused reads.
- Under context budget pressure, pinned/focused content degrades to ref-only instead of disappearing silently.
- Router may inject Engram View only after fidelity and redaction checks pass.
- Structured evidence sections may use TOON v0 only when lossless round-trip and token-benefit checks pass.
- If Engram View fails checks or source hash changes, Router falls back to Markdown BrainEngram.
- Phase 10 can harden EngramIndex, add production TOON routing, CAS storage, ContextSeed packaging, and LoRA Distillation using Phase 5 usage data.

### 6.5 TOON v0 structured codec

TOON v0 is a minimal lossless codec for repeated-key structured arrays used inside Engram View evidence tables.

| Field                 | Required | Meaning                                       |
| --------------------- | -------- | --------------------------------------------- |
| `codec`               | yes      | `toon.v0`.                                    |
| `input_kind`          | yes      | Closed `StructuredEvidenceRow` union for Phase 5 Engram View sections. |
| `schema_header`       | yes      | Header row with field names and simple types. |
| `encoded_payload`     | yes      | TOON-encoded rows.                            |
| `source_hash`         | yes      | Hash of canonical JSON input.                 |
| `content_hash`        | yes      | Hash of encoded payload.                      |
| `json_token_estimate` | yes      | Estimated token count for JSON baseline.      |
| `toon_token_estimate` | yes      | Estimated token count for TOON.               |
| `round_trip_status`   | yes      | `passed` required for use.                    |

Rules:

- TOON v0 is lossless: `decode(encode(data)) == data` for supported structures.
- Engram View generation is the production caller. A reusable codec helper with
  only unit tests is not a completed Phase 5 slice.
- JSON remains canonical fallback for structured Engram View sections.
- TOON v0 must not hide redaction or tenant-boundary metadata.
- Phase 5 does not add global ContextProjection routing.

### 6.6 Consolidation Cycle job envelope

| Field                  | Required    | Meaning                                                                   |
| ---------------------- | ----------- | ------------------------------------------------------------------------- |
| `consolidation_id`             | yes         | Consolidation Cycle run id.                                                       |
| `tenant_id`            | yes         | Tenant being consolidated.                                                |
| `scope_path`           | optional    | Scope window.                                                             |
| `evidence_window`      | yes         | Bounded time/source range considered. |
| `evidence_refs`        | yes         | Non-empty closed owner-validated `EvidenceRef` union. |
| `source_synapse_ids`   | recommended | BrainSynapse evidence.                                                    |
| `candidate_cell_ids`   | recommended | Candidate BrainCells.                                                     |
| `candidate_edge_ids`   | recommended | Candidate CellEdges.                                                      |
| `requested_by`         | yes         | `BrainDreamer`, maintenance policy, or privileged operator.               |
| `worker_activity_refs` | yes         | Worker execution refs/provenance.                                         |
| `status`               | yes         | `planned`, `running`, `completed`, `failed`, `no_change`, `needs_review`. |
| `outputs`              | yes         | BrainEngram ids, Engram View ids, no-change reason, or failure refs.      |

---

## 7. Work Packages

### 5.1 Canonical scope selection and direct SearchCells cutover

**Problem**: Phase 4 exposes a cells-only `SearchCells` stream that cannot represent typed empty/gate-off outcomes. Backward compatibility is explicitly removed, so the canonical name must change once with all callers. Recovery review found that the first direct-cutover G0 was a false positive: mandatory-path selector semantics, caller migration, strict stream decoding and gate activation were not implementable as written.

**G0 status:** blocked pending renewed independent adversarial verification. The universal `SearchScope`, live caller matrix, config, use-case/embedder/storage and application release-gate targets are authored.

**G0 target checklist (architecture decisions only; production completion remains unchecked in the CU-461 task):**

- [x] Define one Core `SearchScope(mode="tenant" | "exact" | "descendants", path?, max_depth?)`; forbid separate public variants, `None`, empty path, magic roots and illegal combinations.
- [x] Target defines Core-owned `SearchCellsRequest`, exact tagged wire items, `SearchCellsSummary`, strict decoder and SDK `SearchCellsResult`.
- [x] Target maps every Router/Forge/MemoryManager/prompt/UDB/direct caller to explicit `SearchScope` construction, bounded filters and summary behavior.
- [x] Target keeps the sole `SearchCells(ContextUnit)` envelope/method and requires unchanged generated descriptor proof while replacing semantics directly.
- [x] Target defines verified `SearchCellsAuthority`, one `SearchCellsUseCase`/authorizer, private `AuthorizedSearchScope`, bulkhead/embedder order and closed storage query/port.
- [x] Set Core hard descendant maximum to `64`; each descendant request carries explicit depth, Brain config may narrow it, and canonical `search_cells.enabled=true` emergency gate applies uniformly to every mode.
- [x] Deployment and data migration are prove-unchanged axes. CU-461 adds no Ansible, UFW, systemd-drain, cohort-manifest, or deployment-state subsystem.
- [x] Target deletes capability marker, pseudo-cell, cells-only decoder, versioned symbols, compatibility alias/fallback, generic policy aliases and field-location classification.
- [x] Target moves cache ownership from evidence helpers to a dedicated Router execution scope.
- [x] Target preserves token tenant/`_doc`/`_test`, metadata-filter bounds, permission/bulkhead, SQLite/Postgres rows/indexes and UDB/Trace redaction.
- [x] Target requires online-index definition/validity, generated docs, runtime/active-Planner residual, security/performance and two unchanged live-required gates.

**Validation**:

| Test | Expected result |
|---|---|
| Caller matrix | Every supported caller constructs explicit `SearchScope`; no optional/magic scope. |
| Stream state machine | Cells followed by exactly one final summary; missing/duplicate/early summary, cell-after-summary, unknown item and over-limit reject. |
| Empty / gate-off | Zero cells and one terminal `applied` / `gate_off` summary under resolved gate semantics. |
| Old payload | Rejected before use case/embedder/storage; no fallback or alias. |
| `_doc` / `_test` | Docs authority, bounded metadata filters and production test exclusion reject before storage. |
| Rollback | Restore the prior application bytes; no data rewrite or deployment subsystem is required. |

---

### 5.2 Extend canonical CellEdge storage and traversal

**Problem**: Current graph relations exist, but public architecture must expose CellEdges / `cell_edges` and keep them separate from BrainSynapses.

**Implementation checklist**:

- [ ] Define the first closed `UpsertCellEdgesInput` and `TraverseCellGraphInput` contracts with evidence refs, relation allowlists and traversal budgets.
- [ ] Implement the first `upsert_cell_edges(...)` and `traverse_cell_graph(...)` SDK/handler ports; graph-first policy remains a Router caller, not a Brain storage method.
- [ ] Use canonical `cell_edges` storage directly.
- [ ] Verify both endpoint BrainCells are tenant-visible before edge creation.
- [ ] Attach only closed owner-validated evidence refs where available; generic event ids/payloads are rejected.
- [ ] After milestone 02 parity and zero-call proof, remove `GraphSearch`, `CreateKGRelation`, generic graph DTOs and callers atomically, then add a naming/contract regression scan proving they cannot return; add no compatibility wrapper.
- [ ] Represent create/update/reject/no-change in the typed CellEdge mutation result/provenance; actionable rejects/failures additionally link to UDB.

**Contract parity gate**:

```text
proto/payload → handler → storage bridge → SDK → Router platform tool → graph-first integration test
```

**Validation**:

| Test                    | Expected result                                                                    |
| ----------------------- | ---------------------------------------------------------------------------------- |
| Create CellEdge         | Current graph-edge storage row exists and canonical query returns it.              |
| Cross-tenant endpoint   | Rejected with `policy_fault`; no edge created.                                     |
| BrainSynapse separation | Synapse query does not return CellEdges; CellEdges query does not return Synapses. |
| Contradiction edge      | Stored with evidence and review metadata, not silent overwrite.                    |
| Graph traversal         | Multi-hop query respects tenant, scope, relation allowlist, and max hops.          |

---

### 5.3 Implement Graph-First retrieval cascade

**Dependency**: starts only after 5.4 BrainEngram and 5.5 Engram View/TOON pass
their contract, fidelity and fallback tests. It is the final CP-5A consumer,
not the first graph-memory task.

**Problem**: Agents should not default to broad vector search when structured graph memory or compiled engrams can answer better.

**Retrieval cascade**:

1. Apply tenant and `scope_path` constraints.
2. Build a bounded seed set from explicit refs, matching active Engram metadata,
   and exact/structured/keyword BrainCell candidates.
3. Traverse CellEdges from eligible seed cells with relation, hop, cycle,
   tenant, scope, and result bounds.
4. Batch-resolve the seed/expanded BrainCell and CellEdge refs to every related
   active BrainEngram whose closed source refs contain that evidence.
5. Rank and deduplicate the related Engrams, validate each EngramIndex, and
   focus/expand or use canonical Markdown under the context budget.
6. Fill remaining gaps from eligible raw structured/keyword evidence; use RRF
   over compatible rankers only where useful.
7. If still insufficient, use vector search as bounded fallback seed discovery
   inside the already narrowed scope. Run those candidates through steps 3–5
   exactly once before any eligible raw vector result fills a remaining gap;
   vector reseeding cannot recurse.
8. Return a typed no-change/no-evidence result when nothing useful is found; an
   expected empty result is not a UDB fault.

The narrow Brain contract is a batched
`ResolveEngramsByEvidenceRefsRequest/Result`, not a Brain-owned orchestration
RPC. The request carries a closed union of BrainCell/CellEdge refs, bounded
scope/result inputs and no caller-supplied tenant. Each result carries the
active `engram_id`, matched refs, lifecycle status, source hash and visibility
metadata required for Router validation. The token supplies tenant authority.

**Implementation checklist**:

- [ ] Add Router/Brain retrieval config that selects cascade policy by task and budget.
- [ ] Make RRF a pluggable ranker over current vector/text search, not the only retrieval strategy.
- [ ] Reuse Phase 3 retrieval depth tiers and Phase 4 ReadQueue/backpressure.
- [ ] Add the typed batched Brain reverse lookup and SDK/local parity; index
  BrainEngram closed source refs so lookup does not scan payloads or issue one
  request per traversed record.
- [ ] Enforce max seed cells, hops, relations, expanded cells, related Engrams,
  focused refs, total token budget, and vector fallback limit.
- [ ] Allow at most one bounded vector-reseed pass through traversal and reverse
  Engram lookup; share the original budget and prohibit recursive fallback.
- [ ] Cache per graph run and tenant.
- [ ] Return a typed retrieval explanation and append it to the owning Execution Trace for graph calls; only actionable faults go to UDB.

**Validation**:

| Test             | Expected result                                                              |
| ---------------- | ---------------------------------------------------------------------------- |
| Related Engrams | One seed whose graph reaches evidence in another active Engram returns both when budget permits. |
| Edge path exists | Retrieval follows CellEdges and records source edge ids plus reverse-lookup matches. |
| Related Engram rejected | Foreign, stale, superseded, cyclic, or over-budget matches are excluded deterministically. |
| Vector fallback  | Used only when graph/structured paths fail or are insufficient.              |
| Vector reseed | Fallback cells re-enter bounded graph/reverse-Engram discovery once; no recursive vector loop. |
| N+1 guard        | Traversal and reverse lookup use bounded batched Brain calls.                 |
| Backpressure     | Under Brain pressure, retrieval degrades with typed result/trace step and safe fallback. |

---

### 5.4 Add BrainEngram storage, API, and Curator write path

**Problem**: Phase 5 needs a compiled memory product that preserves source evidence and can feed agents/humans without re-querying raw memory every time.

**Implementation checklist**:

- [ ] Add BrainEngram payload/API/storage target under `engrams`.
- [ ] Add separate authority-shaped SDK methods:
  - `propose_engram(...)` for a privileged review-required human draft;
  - internal `activate_engram(...)` for BrainCurator only;
  - `get_engram(...)`
  - `query_engrams(...)`
  - `supersede_engram(...)`
- [ ] Require linked BrainCells and a non-empty closed `EvidenceRef` union for every generated engram.
- [ ] Store Markdown as canonical human-readable compiled surface.
- [ ] Require redaction status, source visibility, reviewer state,
  `submitted_confidence`, `effective_confidence`, closed `source_type`,
  and `cap_policy_version`; unknown source types use no permissive cap.
- [ ] Add prompt-cache metadata: `cache_key`, `cache_scope`, `cache_stability`, and `source_hash`.
- [ ] Add independent `materialization_state`
  (`draft|active|superseded|archived|rejected`) and `governance_state`
  (`provisional|review_required|durable|deprecated|blocked`) with a closed valid-pair
  matrix and a typed read-eligibility decision.
- [ ] Re-resolve source existence, tombstone and scope authority at activation
  and read; missing/tombstoned/scope-withdrawn sources invalidate eligibility.
- [ ] Add idempotency by `(tenant_id, scope_path, engram_kind, source_hash)`.
- [ ] Persist create/supersede/reject/no-change as BrainEngram lifecycle transitions; actionable faults additionally link to UDB by ref.

**Validation**:

| Test                  | Expected result                                                                               |
| --------------------- | --------------------------------------------------------------------------------------------- |
| Create BrainEngram    | Stored with closed linked source refs, redaction metadata, cache metadata, and content hash. |
| Missing evidence      | Automatic/Curator activation is rejected; only `ProposeEngram` can create a review-required draft. |
| Duplicate source hash | Idempotent update/no-change, not duplicate active engram.                                     |
| Supersede             | Old engram remains queryable as superseded; active query returns new one.                     |
| Tenant isolation      | Tenant A cannot read Tenant B engrams; project-specific engrams remain in the project tenant. |
| Materialization/governance matrix      | Invalid state pairs and unknown source types reject; Router cannot read a merely active-but-blocked Engram. |
| Source withdrawal     | Missing/tombstoned/scope-withdrawn source makes the dependent read stale/unavailable before prompt injection. |

**Contract parity gate**:

```text
proto/payload → handler → storage → SDK → Router retrieval tool → integration test
```

---

### 5.5 Generate Engram View v0 using EngramIndex

**Problem**: BrainEngram Markdown is readable and canonical, but agents need a compact, addressable representation that can be loaded cheaply during graph execution and expanded on demand without relying on brittle Markdown line numbers.

**Implementation checklist**:

- [ ] Generate `engram_view.index` from BrainEngram Markdown and linked source cells.
- [ ] Preserve the BrainEngram's closed source refs to eligible owner records.
- [ ] Store per-summary refs as a closed tagged `EvidenceRef` union; do not use a generic `source_event_ids` bag or address canonical Markdown by line number.
- [ ] Add retrieval operations for `focus(line_id)`, `expand(ref)`, and `get_cells(cell_ids)` over token-scoped Brain APIs.
- [ ] Store Engram View as a derived projection linked to the parent BrainEngram, preferably under the BrainEngram artifact/lifecycle rather than as independent durable knowledge.
- [ ] Include `source_hash` of the Markdown BrainEngram and `content_hash` of the Engram View payload.
- [ ] Include token estimates and reduction percentage.
- [ ] Include prompt-cache metadata derived from parent BrainEngram source hash.
- [ ] Add redaction check so Engram View cannot reintroduce blocked content.
- [ ] Add fidelity canary tests before Router injection is allowed.
- [ ] Fallback to Markdown BrainEngram if fidelity fails, source hash changes, or Engram View is unavailable.
- [ ] Persist typed pin/focus state when a graph asks to keep a subset resident: `pin_set`, `pin_degraded`, `pin_stale`, `pin_refreshed`.
- [ ] Persist typed Engram View generation/lifecycle statuses:
  - `brain.engram_view.generated`
  - `brain.engram_view.fidelity_failed`
  - `brain.engram_view.fallback_used`
  - `brain.engram_view.regenerated`

**Validation**:

| Test                 | Expected result                                                                   |
| -------------------- | --------------------------------------------------------------------------------- |
| Generate Engram View | BrainEngram produces `engram_view.index` with stable source refs.                 |
| Source hash mismatch | Engram View rejected/regenerated before use.                                      |
| Focus expansion      | `focus`/`expand` returns token-scoped source cells/edges and rejects stale hashes. |
| Token reduction      | Living target: initial 40–60% reduction for eligible engrams; addressability wins over raw compression ratio. |
| Fidelity canary      | Answers from Markdown and Engram View match on golden questions within threshold. |
| Fallback             | Router uses Markdown BrainEngram when Engram View fails.                          |
| Redaction            | Engram View contains no blocked/redacted content.                                 |
| Tenant isolation     | Tenant cannot read another tenant's Engram View.                                  |

**Contract parity gate**:

```text
proto/payload → handler → storage → SDK → Router retrieval tool → integration test
```

---

### 5.6 Core-owned TOON v0 with Engram View as first caller

**Problem**: Engram View contains both semantic summaries and structured evidence. EngramIndex is appropriate for semantic/agent access, but repeated-key arrays such as source refs, CellEdges, retrieval candidates, and BrainSynapse summaries are better represented by a lossless structured codec.

**Implementation checklist**:

- [ ] Add minimal `TOONCodec` v0 with closed contracts:
  - `encode(rows: Sequence[StructuredEvidenceRow]) -> EncodedSection`;
  - `decode(section: EncodedSection) -> tuple[StructuredEvidenceRow, ...]`;
  - `token_count(section: StructuredSection | EncodedSection) -> int`.
- [ ] Support Phase 5 structures only: flat arrays of objects with simple scalar values, nulls, unicode, and escaped separators.
- [ ] Require exact round-trip before use: `decode(encode(data)) == data`.
- [ ] Make Engram View generation the named production caller and use TOON v0
  only for its structured sections:
  - linked BrainCells;
  - linked CellEdges;
  - source BrainSynapses;
  - other allowed closed `EvidenceRef` variants;
  - retrieval candidate tables.
- [ ] Fallback to JSON if round-trip fails, token savings are below threshold, or redaction metadata is unsafe.
- [ ] Store TOON selected/fallback/round-trip statuses on the Engram View generation record; expected JSON fallback is not a UDB fault.
- [ ] Keep production ContextProjection routing for Phase 10.

**Validation**:

| Test                | Expected result                                                           |
| ------------------- | ------------------------------------------------------------------------- |
| Round trip          | `decode(encode(data)) == data`.                                           |
| Edge cases          | Empty arrays, one row, unicode, nulls, and escaped delimiters round-trip. |
| Token reduction     | Living target: 18–40% reduction on repeated-key structured arrays.        |
| Engram View section | CellEdges/source refs serialize to TOON and decode back.                  |
| Fallback            | JSON used when TOON fails or saves no tokens.                             |
| Tenant/redaction    | Encoded payload contains no cross-tenant or blocked fields.               |

---

### 5.7 Implement BrainDreamer-led Consolidation Cycle

**Problem**: Phase 4 stores evidence, but the platform still needs a controlled workflow to consolidate high-value patterns into BrainEngrams.

**Implementation checklist**:

- [ ] Add BrainDreamer planning API:
  - select tenant/scope/evidence window;
  - select candidate BrainCells, CellEdges, Synapses, FinalVerdicts, and Execution Traces through the closed `EvidenceRef` union;
  - create Consolidation Cycle job envelope.
- [ ] Add Worker activities for analysis/compilation only:
  - evidence fetch;
  - candidate grouping;
  - contradiction/support scan;
  - draft Markdown BrainEngram;
  - draft Engram View candidate;
  - quality/fidelity checks.
- [ ] Return each parallel Worker activity result as a Phase 4-compatible closed
  `GraphContribution`; reduce the expected slots deterministically before
  BrainCurator validation. Large drafts use explicit Blackboard/trusted-local
  refs, never a board-wide query or mutable shared state.
- [ ] BrainCurator reviews and writes final BrainEngram plus derived Engram View metadata.
- [ ] Do not let Worker decide what to consolidate or directly own memory policy.
- [ ] Use closed owner-validated source refs for every Consolidation Cycle decision.
- [ ] Support `no_change` outcome when evidence is insufficient.
- [ ] Persist planning/activity/Curator/no-change/review outcomes in the typed `ConsolidationRun` lifecycle; actionable faults additionally create linked UDB occurrences.

**Validation**:

| Test                   | Expected result                                                              |
| ---------------------- | ---------------------------------------------------------------------------- |
| Successful Consolidation Cycle | BrainDreamer job → Worker activities → BrainCurator writes BrainEngram.      |
| No evidence            | `no_change` `ConsolidationRun` status; no empty engram and no UDB fault. |
| Worker failure         | Failed `ConsolidationRun` activity plus linked UDB occurrence; no partial corrupt BrainEngram. |
| Source linkage         | BrainEngram includes closed source refs to eligible owners. |
| Ownership              | Tests prove Worker cannot write final BrainEngram without BrainCurator path. |

**Contract parity gate**:

```text
BrainDreamer plan → Worker activity → BrainCurator write → storage → SDK → Router retrieval → integration test
```

---

### 5.8 Add Q-value aging through canonical Synapse API `[P5-X]`

**Problem**: Stale BrainSynapse evidence can keep outdated strategies alive if it never ages.

**Implementation checklist**:

- [ ] Add Consolidation Cycle activity that proposes Q-value aging candidates.
- [ ] Update only `q_action`, `q_hypothesis`, and `q_relevance` through canonical Synapse API.
- [ ] Treat `q_composite` as generated/read-only.
- [ ] Keep `infra_fault`, `upstream_fault`, `policy_fault`, and `reference_fault` from penalizing agent Q-values by default.
- [ ] Persist typed `SynapseAgingDecision` records with source refs and policy metadata; actionable faults additionally link to UDB.
- [ ] Exclude `_test` and `_doc` from production learning/export by default.

**Validation**:

| Test                | Expected result                                                             |
| ------------------- | --------------------------------------------------------------------------- |
| Stale Synapse       | Eligible Q dimensions decay according to policy.                            |
| Generated composite | `q_composite` changes only through generated formula/storage recompute.     |
| Infra fault         | Does not penalize agent Q by default.                                       |
| Duplicate aging     | Idempotency prevents multiple decay applications in the same policy window. |
| Explainability      | `SynapseAgingDecision` explains every Q aging decision. |

---

### 5.9 Establish Cold Layer export and offload-candidate readiness

**Problem**: Consolidation Cycle and later compression/backup need analytical snapshots that do not overload hot Postgres or raw graph execution paths.

**Implementation checklist**:

- [ ] Define a closed export-kind union and `ColdExportManifest` for BrainCells, CellEdges, BrainSynapses, BrainEngrams, and derived Engram Views; Execution Trace/UDB export remains outside this Brain task.
- [ ] Use a DuckDB/Parquet-compatible layout that Phase 5 verifies locally and
  Phase 6 can stream unchanged into encrypted external-object offload.
- [ ] Store Phase 5 Parquet only through an allowlisted trusted-local reference
  plus source/content integrity. Any S3/R2/S3-compatible external target fails
  closed until Phase 6 performs application-level encryption under ADR-0015.
- [ ] Keep analytical dataset matching and the Commerce migration in their
  separate P5-X task. Cold-export acceptance depends only on the closed export,
  trusted-local readback, integrity and offload-candidate contracts.
- [ ] Include verified project/tenant subject, scope, source integrity, export
  timestamp, redaction status, schema version and trusted-local reference.
- [ ] Produce a closed `ExternalOffloadCandidate` with purpose,
  classification, schema/size bounds and provenance; it contains no raw path,
  key, algorithm or caller-supplied tenant.
- [ ] Exclude `_test` from production export by default.
- [ ] Protect `_doc` exports with documentation visibility metadata.
- [ ] Add restore/read verification for sampled rows via DuckDB `read_parquet`
  from the trusted-local reference.
- [ ] Persist created/readback-verified/failed in `ColdExportManifest`; actionable failures additionally create UDB occurrences without exported content.
- [ ] Keep encrypted external offload/rotation in Phase 6 and
  CAS/Borg/ContextSeed packaging in Phase 10; Phase 5 prepares verified local
  snapshots and candidates only.

**Validation**:

| Test              | Expected result                                                                                                |
| ----------------- | -------------------------------------------------------------------------------------------------------------- |
| Export sample     | BrainCells, CellEdges, Synapses, Engrams and Engram Views export with schema version, trusted-local ref and offload candidate. |
| Redaction         | Export does not contain blocked raw payloads.                                                                  |
| `_test` exclusion | Production export omits `_test` unless explicitly sanitized.                                                   |
| Readback          | DuckDB reads exported Parquet from trusted-local ref and matches sampled source hashes.                       |
| External boundary | S3/R2 external target is rejected; no plaintext object is written before Phase 6.                              |
| Rollback          | Disable export flag; hot memory APIs continue unchanged.                                                       |

---

### 5.10 TestMan golden retrieval and Consolidation Cycle runbooks

**Problem**: Graph memory and compiled knowledge must be testable before later security/governance/compression phases depend on them.

**Implementation checklist**:

- [ ] Add golden tests for the sole canonical SearchCells cells+summary contract, empty, gate-off, stale-schema rejection, CellEdges, graph-first, BrainEngram, View/TOON, Consolidation and cold export. Keep pre-cutover cells-only observations only as historical migration evidence. Record Q aging separately when enabled.
- [ ] Store runbooks and failure explanations as documentation BrainCells under `_doc`.
- [ ] Use `_test` tenant for fixtures and exclude from production learning/export.
- [ ] Record phase-local golden/benchmark artifacts and production-path evidence refs. Do not introduce `WorkerTestMan` or canonical `TestRunRecord`; Phase 7 owns that runtime and durable record.
- [ ] Add CP-5 benchmark artifacts and regression thresholds.

**Validation**:

| Test               | Expected result                                                            |
| ------------------ | -------------------------------------------------------------------------- |
| Graph-first golden | Retrieval chooses expected source path and records evidence.               |
| Engram golden      | Expected closed source refs produce deterministic BrainEngram. |
| Engram View golden | EngramIndex view passes fidelity canary and focus/expand target or falls back. |
| TOON v0 golden     | Structured Engram View evidence round-trips exactly or falls back to JSON. |
| Dream no-change    | Insufficient evidence produces no-change runbook BrainCell.                |
| Tenant proof       | Project, `_doc`, `_test`, and `_system` boundaries pass.                   |

---

### 5.11 Headless Lab memory and RouterArchitect candidate adoption `[P5-X]`

**Problem**: Full ContextForge UI is Phase 8, but the platform needs an earlier development assistant once Phase 5 graph memory and BrainEngrams exist. Without an early headless kernel, ContextUnity cannot dogfood its own plans until too late.

**Implementation checklist**:

- [ ] Implement the Headless Lab memory kernel as equivalent CLI and MCP capability over one
  typed application contract and canonical SDKs; only Forge UI/workspace and
  supervised review orchestration are deferred to Phase 8.
- [ ] Index website docs, planning docs, rules, runbooks, and implementation notes as BrainCells under `_doc` with `scope_path = system.blueprints...` where appropriate.
- [ ] Expose Graph-First architecture search over `_doc`, BrainEngrams, CellEdges, and BrainSynapse evidence.
- [ ] Preserve routing outcome records for Headless Lab Kernel runtime calls: role (`thinker`/`worker`/`runtime_check`/`human_review`), selected model/tool, input/output refs, runtime check outcome, Router control action, retry/replan metadata, cost, latency, and Q delta.
- [ ] Emit bounded phase-local test/candidate evidence refs only. Phase 7 later owns WorkerTestMan execution and canonical `TestRunRecord`; Phase 5 must not pre-create either owner.
- [ ] Support `lab://blueprints`, `lab://experience`, `lab://negative`, `lab://engram`, and `lab://step0` resource resolution through approved APIs.
- [ ] Keep RouterArchitect goal planning, scaffolds and patch-candidate
  generation in a separate P5-X vertical slice that consumes the memory kernel
  through its typed read contract. Neither slice blocks CP-5B or Phase 6
  foundation work.
- [ ] In the separate RouterArchitect task, record proposal metadata and source
  hashes; outputs remain candidate artifacts until later
  Shield/Worker/Forge/governance gates.
- [ ] Block direct production writes, direct DB access, direct secret access, and self-approval.

**Validation**:

```bash
contextunity lab index-blueprints  # platform-authorized; service fixes destination to _doc, no tenant argument
contextunity lab ask "How should I implement BrainEngram SDK wrappers?"
contextunity lab plan --goal "add Headless Lab Kernel command tests"
contextunity lab review list
```

---

### 5.12 Platform surface: graph-memory CLI and operator API

**Problem**: Phase 5 needs real CLI and agent-facing MCP callers for its
canonical gRPC/SDK contracts. Forge dashboard/workspace productization belongs
to Phase 8 and cannot be a CP-5 dependency.

**Implementation checklist — CLI**:

- [ ] Add `contextunity memory cells search/show` over the sole canonical `SearchCells` SDK with closed exact/descendant options, `--source-type`, `--explain` and `--json`; no legacy/versioned alias or fallback.
- [ ] Add `contextunity memory edges list/add/remove` through canonical CellEdges APIs.
- [ ] Add `contextunity memory engrams list/show/view/focus` with `--format markdown|index|toon`.
- [ ] Add `contextunity brain consolidate trigger/status/explain` for BrainDreamer-led Consolidation Cycle operations.
- [ ] CLI Dream commands request Brain-owned policy and Worker-executed activities; they do not write BrainEngrams directly.
- [ ] Add retrieval explanation output that names Graph-First steps before vector fallback.

- [ ] Consolidation Cycle status is readable through the same token-scoped
  Brain operator API; triggering requests Brain policy and never writes an
  Engram directly.

**Validation**:

```bash
contextunity memory cells search --scope-path project.router --explain
contextunity memory edges list --cell <cell_id>
contextunity brain consolidate trigger --mode on-demand
# Tenant/user authority is derived from verified auth; these commands accept no in-band tenant.
contextunity memory engrams view <engram_id> --format index
contextunity memory engrams focus <engram_id> --line <line_id>
```

---


The canonical SearchCells application-contract cutover is owned entirely by §5.1 / CU-461 and completes before later work packages consume the search contract. No deployment subsystem or separate terminal migration task is introduced.

## 8. Implementation Blueprint

The work packages above define graph-memory behavior and Consolidation Cycle ownership. These folded blocks preserve the concrete SQL, payload, handler, SDK, Router retrieval, codec, Worker, cold-export, and test scaffolds required for CP-5 implementation.

Blueprint status labels:

| Label                      | Meaning                                                           |
| -------------------------- | ----------------------------------------------------------------- |
| **Current verified**       | Present in the current `contextunity/` codebase.                  |
| **Target Phase 5**         | Must exist by CP-5 completion.                                    |
| **Migration-ready**        | Intended to be implemented directly as migration/code.            |
| **Sketch**                 | Shape is useful, but exact code may change during implementation. |
| **Blocked by later phase** | Explicitly not a Phase 5 gate.                                    |

<details>
<summary>Current implementation anchors after Phase 1 canonical storage preflight</summary>

| Canonical concept           | Canonical storage / bridge        | Current status                                     | Phase 5 rule                                                        |
| --------------------------- | --------------------------------- | -------------------------------------------------- | ------------------------------------------------------------------- |
| BrainCell / `cells`         | `cells`                           | Required by Phase 1                                | Public APIs, SDKs, Router tools, and SQL use BrainCell/cells.       |
| BrainCell `scope_path`      | `cells.scope_path`                | Required by Phase 1                                | Public payloads use `scope_path`; no legacy scope column.           |
| CellEdges / `cell_edges`    | `cell_edges`                      | Required by Phase 1                                | Public APIs, SDKs, Router tools, and SQL use CellEdges/cell_edges.  |
| BrainSynapse / `synapses`   | `synapses`                        | Required by Phase 2                                | Consume through canonical Synapse API only.                         |
| Execution Trace / UDB / domain records | separate owner stores/APIs | Phase 4 canonical boundary | Consolidation resolves closed refs through each owner; no generic journal API. |
| BrainEngram / `engrams`     | none verified                     | Target Phase 5                                     | Add new storage/API; Markdown is canonical.                         |
| Engram View / `engram_view` | none verified                     | Target Phase 5                                     | Derived projection linked to BrainEngram; disposable/regeneratable. |
| Cold export / analytical match | `MatchDuckDB` direct Commerce bridge + object URLs | Current RPC is live but target-legacy because it leaks engine/domain/URL/tenant concerns | Add trusted refs and engine-neutral Brain match result refs; migrate Commerce to a Router graph; CAS remains Phase 10. |
| TOON v0                     | no verified implementation        | Target Phase 5                                     | Minimal lossless codec for structured Engram View sections only.    |

Current code anchors:

| Area               | Path                                                                                 | Notes                                                                                                   |
| ------------------ | ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------- |
| Brain proto        | `contextunity/packages/core/protos/brain.proto`                                      | Phase 4 `SearchCells` is currently cells-only. Milestone 01 changes that same RPC directly to the canonical typed cell/summary contract and migrates all callers; no V2 adapter. Milestone 02 adds `UpsertCellEdges` / `TraverseCellGraph`. |
| Graph edges schema | `contextunity/services/brain/src/contextunity/brain/storage/postgres/schema.py`      | `cell_edges` exists with tenant/source/target/relation/weight/metadata.                                 |
| Graph storage      | Current Brain graph storage primitives                                              | Milestone 02 establishes the canonical CellEdge storage port; storage helpers alone are not an accepted public contract. |
| Graph queries      | `contextunity/services/brain/src/contextunity/brain/storage/postgres/kg_queries.py`  | Existing recursive CTE behavior is migration input, not proof of the target SDK/handler/caller slice. |
| Knowledge handler  | Current generic graph handlers                                                      | Milestone 02 migrates callers to focused CellEdge handlers and removes the generic compatibility surface after zero-call proof. |
| Legacy analytical bridge | `contextunity/services/brain/src/contextunity/brain/service/handlers/commerce.py` | `MatchDuckDB` reads Parquet through transient in-memory DuckDB and writes leftovers through caller URLs; it is migration input, not the target contract. |
| Legacy direct caller | `contextunity/extensions/commerce/src/contextunity/commerce/modules/matcher/brain_duckdb.py` | Commerce bypasses Router and calls the Brain RPC directly; Phase 5 migrates it into the matcher graph. |
| Target tool path | Router Brain platform-tool registry + Commerce matcher graph | `brain_dataset_match` exposes closed refs/rules/results; DuckDB remains an internal Brain adapter. |

**Public-contract rule:** From Phase 1 onward, SQL and public contracts use canonical names directly: BrainCell, CellEdges, BrainSynapse, BrainEngram, Engram View.

</details>

<details>
<summary>Migration-ready SQL: scope paths and CellEdges on canonical tables</summary>

**Status:** Target Phase 5 additive migration over canonical `cells` and `cell_edges`; no compatibility views.

Scope-path indexes:

```sql
ALTER TABLE cells ADD COLUMN IF NOT EXISTS scope_path LTREE NULL;

CREATE INDEX IF NOT EXISTS cells_scope_path_gist
  ON cells USING GIST (scope_path);

CREATE INDEX IF NOT EXISTS cells_tenant_scope_idx
  ON cells (tenant_id, scope_path);
```

Canonical CellEdges table shape:

```sql
CREATE TABLE IF NOT EXISTS cell_edges (
    edge_id     TEXT PRIMARY KEY,
    tenant_id   TEXT NOT NULL,
    source_cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE CASCADE,
    target_cell_id TEXT NOT NULL REFERENCES cells(id) ON DELETE CASCADE,
    relation    TEXT NOT NULL,
    weight      DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    evidence_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    status      TEXT NOT NULL DEFAULT 'active',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, source_cell_id, target_cell_id, relation)
);

CREATE INDEX IF NOT EXISTS cell_edges_source_idx ON cell_edges (tenant_id, source_cell_id);
CREATE INDEX IF NOT EXISTS cell_edges_target_idx ON cell_edges (tenant_id, target_cell_id);
CREATE INDEX IF NOT EXISTS cell_edges_relation_idx ON cell_edges (tenant_id, relation);
CREATE INDEX IF NOT EXISTS cell_edges_evidence_gin ON cell_edges USING GIN (evidence_refs);
```

CellEdge create query:

```sql
INSERT INTO cell_edges (
  edge_id, tenant_id, source_cell_id, target_cell_id, relation, weight, metadata, evidence_refs, status
)
VALUES (
  %(edge_id)s, %(tenant_id)s, %(source_cell_id)s, %(target_cell_id)s, %(relation)s,
  %(weight)s, %(metadata)s::jsonb, %(evidence_refs)s::jsonb, %(status)s
)
ON CONFLICT (tenant_id, source_cell_id, target_cell_id, relation) DO UPDATE SET
  weight = EXCLUDED.weight,
  metadata = EXCLUDED.metadata,
  evidence_refs = EXCLUDED.evidence_refs,
  status = EXCLUDED.status,
  updated_at = now()
RETURNING edge_id;
```

Scope-filtered BrainCell query:

```sql
SELECT id, tenant_id, source_type, source_id, title, content, struct_data,
       scope_path, content_hash, created_at, updated_at
FROM cells
WHERE tenant_id = %(tenant_id)s
  AND (%(scope_path)s IS NULL OR scope_path <@ %(scope_path)s::ltree)
ORDER BY updated_at DESC
LIMIT %(limit)s;
```

RLS rule: keep current tenant enforcement and do not introduce blanket visibility policies. `_doc`, `_test`, `_system`, and `_audit` must be explicit safe tenants with scoped service tokens.

</details>

<details>
<summary>Migration-ready SQL: BrainEngram, Engram View, cold exports, and Dream jobs</summary>

**Status:** Target Phase 5 additive tables. BrainEngram Markdown is canonical;
Engram View is a derived artifact; cold export records a trusted-local ref and
external-offload candidate. Phase 6 owns encrypted S3/R2 refs; CAS and
ContextSeed packaging are Phase 10.

```sql
CREATE TABLE IF NOT EXISTS engrams (
  engram_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  scope_path LTREE NULL,
  engram_kind TEXT NOT NULL,
  title TEXT NOT NULL,
  markdown TEXT NOT NULL,
  source_cell_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  source_edge_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  source_synapse_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  evidence_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
  source_hash TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  redaction_state TEXT NOT NULL DEFAULT 'unchecked',
  reviewer_state TEXT NOT NULL DEFAULT 'draft',
  confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
  prompt_cache JSONB NOT NULL DEFAULT '{}'::jsonb,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  status TEXT NOT NULL DEFAULT 'draft',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  supersedes_engram_id TEXT NULL REFERENCES engrams(engram_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS engrams_active_source_hash_uq
  ON engrams (tenant_id, scope_path, engram_kind, source_hash)
  WHERE status IN ('draft', 'active');

CREATE INDEX IF NOT EXISTS engrams_tenant_scope_status_idx
  ON engrams (tenant_id, scope_path, status);

CREATE INDEX IF NOT EXISTS engrams_sources_gin
  ON engrams USING GIN (source_cell_ids, source_edge_ids, source_synapse_ids, evidence_refs);
```

```sql
CREATE TABLE IF NOT EXISTS engram_view (
  engram_view_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  engram_id TEXT NOT NULL REFERENCES engrams(engram_id) ON DELETE CASCADE,
  view_format TEXT NOT NULL DEFAULT 'engram_view.index',
  view_payload TEXT NOT NULL,
  structured_codec TEXT NULL,
  structured_payload TEXT NULL,
  source_hash TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  token_estimate INTEGER NOT NULL DEFAULT 0,
  reduction_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
  fidelity_score DOUBLE PRECISION NULL,
  redaction_state TEXT NOT NULL DEFAULT 'unchecked',
  prompt_cache JSONB NOT NULL DEFAULT '{}'::jsonb,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  status TEXT NOT NULL DEFAULT 'active',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS engram_view_active_engram_format_uq
  ON engram_view (tenant_id, engram_id, view_format, source_hash)
  WHERE status = 'active';

CREATE INDEX IF NOT EXISTS engram_view_tenant_engram_idx
  ON engram_view (tenant_id, engram_id, status);
```

```sql
CREATE TABLE IF NOT EXISTS cold_exports (
  export_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  scope_path LTREE NULL,
  export_kind TEXT NOT NULL,
  schema_version TEXT NOT NULL,
  ref_kind TEXT NOT NULL CHECK (ref_kind = 'trusted_local'),
  trusted_local_uri TEXT NOT NULL,
  content_hash TEXT NOT NULL,
  source_hash TEXT NOT NULL,
  source_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
  row_count BIGINT NOT NULL DEFAULT 0,
  redaction_state TEXT NOT NULL DEFAULT 'unchecked',
  readback_state TEXT NOT NULL DEFAULT 'pending',
  external_offload_state TEXT NOT NULL DEFAULT 'candidate'
    CHECK (external_offload_state IN ('candidate', 'accepted_by_phase6')),
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  verified_at TIMESTAMPTZ NULL
);

CREATE INDEX IF NOT EXISTS cold_exports_tenant_scope_kind_idx
  ON cold_exports (tenant_id, scope_path, export_kind, created_at DESC);
```

```sql
CREATE TABLE IF NOT EXISTS consolidation_cycle_jobs (
  job_id TEXT PRIMARY KEY,
  tenant_id TEXT NOT NULL,
  scope_path LTREE NULL,
  planner TEXT NOT NULL DEFAULT 'BrainDreamer',
  curator TEXT NOT NULL DEFAULT 'BrainCurator',
  evidence_window JSONB NOT NULL DEFAULT '{}'::jsonb,
  candidate_refs JSONB NOT NULL DEFAULT '{}'::jsonb,
  outcome TEXT NOT NULL DEFAULT 'planned',
  evidence_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
  result_engram_id TEXT NULL REFERENCES engrams(engram_id),
  idempotency_key TEXT NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS consolidation_cycle_jobs_idempotency_uq
  ON consolidation_cycle_jobs (tenant_id, idempotency_key);
```

RLS must use explicit tenant checks from Phase 1/2/3/4 patterns. Do not use `USING true`; do not let `_audit` read raw tenant evidence.

</details>

<details>
<summary>Proto and payload contract skeleton</summary>

**Status:** CU-461 recovery target is authored; renewed independent G0 verification remains blocking. `ContextUnit` and the sole `SearchCells` RPC envelope remain unchanged; Core owns the strict public scope/payload/result codec, while Brain imports it and owns only verified authority, authorization and storage capability. No V2 or compatibility surface is introduced.

Handler order is normative and the exact signature/error map lives in the CU-461 task: decode `ContextUnit` → strict Core request validation → verified token + `resolve_token_tenant(request.tenant_id)` + `SearchCellsAuthority` → exactly one use-case call → cell items + one summary. Unknown/legacy payload is `INVALID_ARGUMENT` before the use case; token/tenant is `PERMISSION_DENIED` before it; request-level docs/test/source/scope authorization precedes gate/bulkhead/embedder/storage; above-cap depth is `INVALID_ARGUMENT`; gate-off is the sole successful zero-cell summary.

```proto
// contextunity/packages/core/protos/brain.proto
service BrainService {
  // Zero-or-more cell items followed by exactly one summary.
  rpc SearchCells(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
  rpc UpsertCellEdges(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
  rpc TraverseCellGraph(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
  rpc ProposeEngram(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
  rpc ActivateEngram(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
  rpc GetEngram(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
  rpc QueryEngrams(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
  rpc GenerateEngramView(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
  rpc GetEngramView(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
  rpc RegisterColdExport(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
}
```

```python
# Shared public types live under contextunity/packages/core/src/contextunity/core/.
# Brain payload/handler and every SDK caller import them; they do not re-own them.
from typing import Annotated, Literal
from pydantic import AfterValidator, Field

class BrainCellRef(StrictPayloadModel):
    kind: Literal["brain_cell"] = "brain_cell"
    ref_id: str
    content_hash: str

class CellEdgeRef(StrictPayloadModel):
    kind: Literal["cell_edge"] = "cell_edge"
    ref_id: str
    content_hash: str

class BrainSynapseRef(StrictPayloadModel):
    kind: Literal["brain_synapse"] = "brain_synapse"
    ref_id: str
    content_hash: str

class FinalVerdictRef(StrictPayloadModel):
    kind: Literal["final_verdict"] = "final_verdict"
    ref_id: str
    content_hash: str

class ExecutionTraceRef(StrictPayloadModel):
    kind: Literal["execution_trace"] = "execution_trace"
    ref_id: str
    content_hash: str

class DebugCaseRef(StrictPayloadModel):
    kind: Literal["debug_case"] = "debug_case"
    ref_id: str
    content_hash: str

class ExecutionTraceArtifactRef(StrictPayloadModel):
    kind: Literal["execution_trace_artifact_v1"] = "execution_trace_artifact_v1"
    ref_id: str
    content_hash: str

type EvidenceRef = Annotated[
    BrainCellRef
    | CellEdgeRef
    | BrainSynapseRef
    | FinalVerdictRef
    | ExecutionTraceRef
    | DebugCaseRef
    | ExecutionTraceArtifactRef,
    Field(discriminator="kind"),
]
type EvidenceRefs = tuple[EvidenceRef, ...]

type ScopePath = Annotated[
    str,
    StringConstraints(min_length=1, max_length=512),
    AfterValidator(validate_ltree_scope_path),
]
type BoundedSourceType = Annotated[str, StringConstraints(min_length=1, max_length=128)]
SEARCH_SCOPE_MAX_DEPTH = 64

class SearchScope(StrictPayloadModel):
    """The sole public search-scope contract across supported retrieval APIs."""

    mode: Literal["tenant", "exact", "descendants"]
    path: ScopePath | None = None
    max_depth: int | None = Field(default=None, ge=1, le=SEARCH_SCOPE_MAX_DEPTH)

    @model_validator(mode="after")
    def validate_shape(self) -> "SearchScope":
        valid = (
            (self.mode == "tenant" and self.path is None and self.max_depth is None)
            or (self.mode == "exact" and self.path is not None and self.max_depth is None)
            or (
                self.mode == "descendants"
                and self.path is not None
                and self.max_depth is not None
            )
        )
        if not valid:
            raise ValueError("invalid SearchScope field combination")
        return self

class SearchCellsMetadataFilter(StrictPayloadModel):
    service: str | None = Field(default=None, min_length=1, max_length=256)
    doc_type: str | None = Field(default=None, min_length=1, max_length=256)


class SearchCell(StrictPayloadModel):
    """Final public ranked-cell shape; policy decisions exist only on the summary."""
    id: str = Field(min_length=1, max_length=256)
    tenant_id: str = Field(min_length=1, max_length=128)
    cell_kind: str = Field(min_length=1, max_length=128)
    content: str
    score: float = Field(ge=0.0)
    vector_score: float | None = None
    text_score: float | None = None
    source_type: BoundedSourceType
    source_ref: str | None = Field(default=None, max_length=2048)
    scope_path: ScopePath | None = None
    content_hash: str | None = Field(default=None, max_length=256)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    visibility: Literal["private", "tenant", "public"] = "tenant"
    metadata: JsonDict = Field(default_factory=dict)

class SearchCellsRequest(StrictPayloadModel):
    tenant_id: str = Field(min_length=1, max_length=128)  # routing only; verified token authorizes
    query_text: str = Field(min_length=1, max_length=8_192)
    scope: SearchScope
    source_types: tuple[BoundedSourceType, ...] = Field(default=(), max_length=32)
    metadata_filter: SearchCellsMetadataFilter = Field(default_factory=SearchCellsMetadataFilter)
    limit: int = Field(default=10, ge=1, le=100)

class SearchCellsCellItem(StrictPayloadModel):
    kind: Literal["cell"] = "cell"
    cell: SearchCell

class SearchCellsSummary(StrictPayloadModel):
    decision: Literal["applied", "gate_off"]
    effective_scope: SearchScope | None = None

    @model_validator(mode="after")
    def validate_decision(self) -> "SearchCellsSummary":
        if (self.decision == "applied") != (self.effective_scope is not None):
            raise ValueError("applied requires effective_scope; gate_off forbids it")
        return self

class SearchCellsSummaryItem(StrictPayloadModel):
    kind: Literal["summary"] = "summary"
    summary: SearchCellsSummary

type SearchCellsItem = Annotated[
    SearchCellsCellItem | SearchCellsSummaryItem,
    Field(discriminator="kind"),
]

class SearchCellsGateOffError(Exception): ...


class SearchCellsResult(StrictPayloadModel):
    cells: tuple[SearchCell, ...]
    summary: SearchCellsSummary

    @model_validator(mode="after")
    def validate_result(self) -> "SearchCellsResult":
        if self.summary.decision == "gate_off" and self.cells:
            raise ValueError("gate_off result cannot contain cells")
        return self

    def require_applied(self) -> tuple[SearchCell, ...]:
        if self.summary.decision != "applied":
            raise SearchCellsGateOffError("search_cells_gate_off")
        return self.cells

class SearchCellsProtocolError(Exception):
    def __init__(self, codes: tuple[str, ...]) -> None:
        self.codes = codes
        super().__init__(",".join(codes))

async def decode_search_cells(
    stream: AsyncIterator[ContextUnit], *, limit: int
) -> SearchCellsResult:
    cells: list[SearchCell] = []
    summary: SearchCellsSummary | None = None
    errors: list[str] = []
    adapter = TypeAdapter(SearchCellsItem)

    def record(code: str) -> None:
        if code not in errors:
            errors.append(code)

    async for unit in stream:
        try:
            item = adapter.validate_python(unit.payload)
        except ValidationError:
            record("unknown_or_invalid_item")
            continue
        if summary is not None:
            record("duplicate_summary" if item.kind == "summary" else "cell_after_summary")
            continue
        if item.kind == "cell":
            if len(cells) >= limit:
                record("server_over_limit")
                continue
            cells.append(item.cell)
        else:
            summary = item.summary
    if summary is None:
        record("missing_summary")
    elif summary.decision == "gate_off" and cells:
        record("cells_with_gate_off")
    if errors:
        raise SearchCellsProtocolError(tuple(errors))
    assert summary is not None
    return SearchCellsResult(cells=tuple(cells), summary=summary)

# Brain-private authority/capability types; not alternate public scope models.
class SearchCellsAuthority(StrictPayloadModel):
    tenant_id: str
    principal_id: str
    user_id: str | None
    effective_permissions: tuple[str, ...]

class AuthorizedSearchScope(StrictPayloadModel):
    tenant_id: str
    principal_id: str
    user_id: str | None
    effective_permissions: tuple[str, ...]
    scope: SearchScope

class SearchCellsPolicySettings(StrictPayloadModel):
    enabled: bool = True
    max_descendant_depth: int = Field(default=8, ge=1, le=SEARCH_SCOPE_MAX_DEPTH)
    runtime_posture: Literal["production", "development", "test"]

class InvalidSearchRequest(Exception): ...
class SearchPermissionDenied(Exception): ...

class SearchCellsAuthorizer:
    def authorize_request(
        self, *, authority: SearchCellsAuthority, request: SearchCellsRequest,
        settings: SearchCellsPolicySettings,
    ) -> AuthorizedSearchScope:
        if "brain:read" not in authority.effective_permissions:
            raise SearchPermissionDenied("brain_read_required")
        if authority.tenant_id == "_test" and settings.runtime_posture == "production":
            raise SearchPermissionDenied("test_tenant_denied")
        if authority.tenant_id == "_doc":
            if "docs:read" not in authority.effective_permissions:
                raise SearchPermissionDenied("docs_read_required")
            if request.source_types != ("documentation",):
                raise SearchPermissionDenied("documentation_source_required")
        if request.scope.mode == "descendants":
            assert request.scope.max_depth is not None
            if request.scope.max_depth > settings.max_descendant_depth:
                raise InvalidSearchRequest("descendant_depth_exceeds_brain_cap")
        return AuthorizedSearchScope(
            tenant_id=authority.tenant_id, principal_id=authority.principal_id,
            user_id=authority.user_id, effective_permissions=authority.effective_permissions,
            scope=request.scope,
        )

class SearchCellsStorageQuery(StrictPayloadModel):
    query_text: str
    query_vector: tuple[float, ...]
    source_types: tuple[BoundedSourceType, ...]
    metadata_filter: SearchCellsMetadataFilter
    limit: int

class SearchCellsStore(Protocol):
    async def search_cells(
        self, *, query: SearchCellsStorageQuery,
        authorized_scope: AuthorizedSearchScope,
    ) -> tuple[SearchCell, ...]: ...

class SearchCellsUseCase:
    async def execute(
        self, authority: SearchCellsAuthority, request: SearchCellsRequest
    ) -> SearchCellsResult:
        authorized_scope = self.authorizer.authorize_request(
            authority=authority, request=request, settings=self.settings
        )
        if not self.settings.enabled:
            return SearchCellsResult(
                cells=(), summary=SearchCellsSummary(decision="gate_off")
            )
        async with self.bulkhead.acquire(authority.tenant_id):
            vector = tuple(await self.embedder.embed(request.query_text))
            cells = await self.store.search_cells(
                query=SearchCellsStorageQuery(
                    query_text=request.query_text, query_vector=vector,
                    source_types=request.source_types, metadata_filter=request.metadata_filter,
                    limit=request.limit,
                ),
                authorized_scope=authorized_scope,
            )
        return SearchCellsResult(
            cells=cells,
            summary=SearchCellsSummary(
                decision="applied", effective_scope=authorized_scope.scope
            ),
        )

class CellEdgeInput(StrictPayloadModel):
    source_cell_id: str
    target_cell_id: str
    relation: CellRelation
    weight: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence_refs: EvidenceRefs
    metadata: CellEdgeMetadata

class UpsertCellEdgesInput(StrictPayloadModel):
    edges: tuple[CellEdgeInput, ...]

class TraverseCellGraphInput(StrictPayloadModel):
    entrypoint_ids: tuple[str, ...]
    relations: tuple[CellRelation, ...] = ()
    scope: SearchScope
    max_hops: int = Field(default=2, ge=0, le=5)
    limit: int = Field(default=200, ge=1, le=1000)

class ActivateEngramInput(StrictPayloadModel):
    scope_path: str | None = None
    engram_kind: str
    title: str
    markdown: str
    source_cell_ids: tuple[str, ...]
    source_edge_ids: tuple[str, ...] = ()
    source_synapse_ids: tuple[str, ...] = ()
    evidence_refs: tuple[EvidenceRef, ...]
    source_hash: str
    redaction_state: str
    prompt_cache: PromptCacheMetadata
    metadata: EngramMetadata

class GenerateEngramViewPayload(StrictPayloadModel):
    engram_id: str
    view_format: str = 'engram_view.index'
    structured_codec: str | None = 'toon.v0'
    min_fidelity: float = Field(default=0.90, ge=0.0, le=1.0)

class RegisterColdExportPayload(StrictPayloadModel):
    export_kind: str
    scope_path: str | None = None
    schema_version: str
    trusted_local_ref: TrustedLocalObjectRef
    offload_candidate: ExternalOffloadCandidate
    content_hash: str
    source_hash: str
    source_refs: tuple[SourceRef, ...] = ()
    row_count: int = 0
    redaction_state: str
```

Contract parity gate:

```text
proto → payload model → handler → storage → SDK → Router platform tool → integration test
```

</details>

<details>
<summary>Storage adapter skeleton: cells, CellEdges, BrainEngram, Engram View</summary>

**Status:** Sketch. The sole private capability is declared in `contextunity/services/brain/src/contextunity/brain/storage/protocols/knowledge.py` and implemented symmetrically in `storage/sqlite/search.py` and `storage/postgres/store/search.py`; the use case and `AuthorizedSearchScope` live in `contextunity/services/brain/src/contextunity/brain/search_cells.py`. Preserve current graph traversal behavior.

```python
class CellsStoreMixin:
    async def search_cells(
        self,
        *,
        query: SearchCellsStorageQuery,
        authorized_scope: AuthorizedSearchScope,
    ) -> tuple[SearchCell, ...]:
        async with await self.tenant_connection(
            authorized_scope.tenant_id,
            user_id=authorized_scope.user_id,
        ) as conn:
            rows = await fetch_cell_rows(
                conn, query=query, authorized_scope=authorized_scope,
            )
            return tuple(SearchCell.from_row(row) for row in rows)

class CellEdgesStoreMixin:
    async def upsert_cell_edges(
        self,
        *,
        auth: VerifiedAuthContext,
        request: UpsertCellEdgesInput,
    ) -> CellEdgeBatchResult:
        await self._assert_cells_visible(
            auth=auth,
            cell_ids=request.endpoint_ids(),
        )
        rows = await upsert_edge_rows(conn, auth=auth, request=request)
        return CellEdgeBatchResult.from_rows(rows)

    async def traverse_cell_graph(
        self,
        *,
        auth: VerifiedAuthContext,
        request: TraverseCellGraphInput,
    ) -> CellGraphTraversal:
        rows = await traverse_cell_rows(
            conn=conn,
            auth=auth,
            request=request,
        )
        return CellGraphTraversal.from_rows(rows)

class EngramStoreMixin:
    async def activate_engram(
        self,
        *,
        auth: CuratorAuthContext,
        request: ActivateEngramInput,
    ) -> BrainEngram:
        row = await insert_engram_row(conn, auth=auth, request=request)
        return BrainEngram.from_row(row)

    async def get_active_engram(
        self,
        *,
        auth: VerifiedAuthContext,
        query: ActiveEngramQuery,
    ) -> BrainEngram | None:
        row = await fetch_active_engram_row(conn, auth=auth, query=query)
        return None if row is None else BrainEngram.from_row(row)

class EngramViewStoreMixin:
    async def put_engram_view(
        self,
        *,
        auth: CuratorAuthContext,
        view: EngramViewArtifact,
    ) -> StoredEngramView:
        # Engram View source_hash must equal parent BrainEngram source_hash.
        row = await upsert_engram_view_row(conn, auth=auth, view=view)
        return StoredEngramView.from_row(row)
```

Must preserve:

1. Current token/tenant extraction from Brain handlers.
2. Current `cells.scope_path`, `cell_edges`, one search use case, auth and data/query semantics. CU-461 replaces primitive/optional scope inputs with one Core `SearchScope`, directly replaces the cells-only public search carrier and migrates every caller; no legacy behavior or versioned alias survives.
3. Existing recursive CTE semantics for bounded graph traversal.
4. Existing `hybrid_search` vector/text/RRF bridge as fallback, not as first source.

</details>

<details>
<summary>Brain handler skeleton with tenant validation preserved</summary>

**Status:** Target canonical handler. The sole unversioned `SearchCells` validates the tagged request and emits typed cells plus one summary over the shared use case/auth/storage path.

```python
class GraphMemoryHandlersMixin:
    @grpc_error_handler
    async def UpsertCellEdges(self, request, context):
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context)
        params = UpsertCellEdgesInput.model_validate(unit.payload)
        auth = resolve_verified_auth_context(unit, token, context)

        result = await self.storage.upsert_cell_edges(auth=auth, request=params)
        # The typed result and CellEdge provenance own the mutation state.
        # The service boundary records only actionable faults in UDB by ref.
        return make_response(payload=result, parent_unit=unit)

    @grpc_stream_error_handler
    async def SearchCells(self, request, context):
        unit = parse_unit(request)
        try:
            params = SearchCellsRequest.model_validate(unit.payload)
        except ValidationError as exc:
            await context.abort(StatusCode.INVALID_ARGUMENT, safe_error(exc))
        try:
            token = require_verified_token(context, permission=Permissions.BRAIN_READ)
            tenant_id = resolve_token_tenant(
                token, requested_tenant_id=params.tenant_id,
                boundary="Brain.SearchCells",
            )
            authority = SearchCellsAuthority(
                tenant_id=tenant_id,
                principal_id=token.agent_id or token.user_id or token.token_id,
                user_id=token.user_id,
                effective_permissions=tuple(sorted(token.effective_permissions)),
            )
            outcome = await self.search_cells_use_case.execute(authority, params)
        except InvalidSearchRequest as exc:
            await context.abort(StatusCode.INVALID_ARGUMENT, safe_error(exc))
        except (SecurityError, SearchPermissionDenied) as exc:
            await context.abort(StatusCode.PERMISSION_DENIED, safe_error(exc))
        for cell in outcome.cells:
            yield make_response(
                payload=SearchCellsCellItem(cell=cell), parent_unit=unit,
            )
        yield make_response(
            payload=SearchCellsSummaryItem(summary=outcome.summary),
            parent_unit=unit,
        )

class EngramHandlersMixin:
    @grpc_error_handler
    async def ActivateEngram(self, request, context):
        unit = parse_unit(request)
        token = extract_token_from_context(context)
        validate_token_for_write(unit, token, context)
        params = ActivateEngramInput.model_validate(unit.payload)
        auth = resolve_curator_auth_context(unit, token, context)

        result = await self.storage.activate_engram(auth=auth, request=params)
        # BrainEngram lifecycle and closed provenance refs are authoritative.
        return make_response(payload=result, parent_unit=unit)
```

Handler tests must verify that `request.tenant_id` selects only a tenant covered by the verified token/project binding. It is routing input, not authority; spoofed/unauthorized selection is `PERMISSION_DENIED`, and `SearchScope` carries no tenant field.

</details>

<details>
<summary>Core SDK and local/prod parity skeleton</summary>

**Status:** CU-461 recovery target. gRPC and local mode expose only one unversioned typed `search_cells(SearchCellsRequest) -> SearchCellsResult`; old payloads are unsupported and fail before execution.

```python
# contextunity/packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py
class SearchCellsMixin:
    async def search_cells(
        self, request: SearchCellsRequest,
    ) -> SearchCellsResult:
        unit = ContextUnit(payload=request.model_dump(mode="json"))
        stream = self._stub.SearchCells(unit.to_protobuf(self._cu_pb2), metadata=self._get_metadata())
        return await decode_search_cells(stream, limit=request.limit)

# cell_edges.py
class CellEdgesMixin:
    async def upsert_cell_edges(
        self,
        request: UpsertCellEdgesInput,
        *,
        trace_id: str | None = None,
    ) -> CellEdgeBatchResult: ...

    async def traverse_cell_graph(
        self,
        request: TraverseCellGraphInput,
    ) -> CellGraphTraversal: ...

# engrams.py / engram_view.py
class EngramsMixin:
    async def propose_engram(self, request: ProposeEngramInput) -> BrainEngram: ...
    async def activate_engram(self, request: ActivateEngramInput) -> BrainEngram: ...
    async def get_engram(self, request: GetEngramInput) -> BrainEngram: ...
    async def query_engrams(self, request: QueryEngramsInput) -> AsyncIterator[BrainEngram]: ...

class EngramViewMixin:
    async def generate_engram_view(self, request: GenerateEngramViewInput) -> EngramViewArtifact: ...
    async def get_engram_view(self, request: GetEngramViewInput) -> StoredEngramView: ...
    async def focus_engram_view(self, request: FocusEngramViewInput) -> FocusedEngramView: ...
```

Local mode parity requirements:

1. Local/gRPC expose only the same unversioned canonical SDK/RPC and discriminator shapes.
2. Cells, empty and gate-off outcomes contain exactly one terminal summary.
3. Old/mixed schemas fail before execution; Router bindings have no fallback/alias.
4. Integration tests cover in-process/local and live PostgreSQL Brain; the repository release gate verifies the unchanged application candidate.

</details>

<details>
<summary>Router graph-first retrieval and platform tool skeleton</summary>

**Status:** Target Phase 5. Implement in `contextunity/services/router/src/contextunity/router/cortex/compiler/memory_injection/` and platform tools.

```python
class GraphFirstRetriever:
    async def retrieve(
        self,
        *,
        auth: VerifiedAuthContext,
        request: RetrievalRequest,
    ) -> RetrievalBundle:
        bundle = RetrievalBundle(source_path=[])

        engram = await self.brain.get_best_engram(auth=auth, request=request)
        if engram:
            view = await self._safe_engram_view(engram)
            bundle.add(view or engram.markdown, source='engram')
            if bundle.sufficient():
                return bundle

        cell_result = await self.brain.search_cells(
            SearchCellsRequest(
                tenant_id=auth.tenant_id,
                query_text=request.query,
                scope=request.search_scope,
                limit=request.budget.max_cells,
            )
        )
        cells = cell_result.require_applied()  # gate_off is typed unavailable, never empty
        entrypoints = rank_entrypoints(cells, request.task)
        edges = await self.brain.traverse_cell_graph(
            TraverseCellGraphInput(
                entrypoint_ids=tuple(cell.id for cell in entrypoints),
                scope=request.search_scope,
                max_hops=request.budget.max_graph_hops,
                limit=request.budget.max_edges,
            )
        )
        bundle.add_edges(edges)
        if bundle.sufficient():
            return bundle

        structured = await self._keyword_structured_search(auth=auth, request=request)
        bundle.add(structured, source='structured_keyword')
        if not bundle.sufficient():
            fallback_result = await self.brain.search_cells(request.vector_fallback(auth.tenant_id))
            bundle.add(fallback_result.require_applied(), source='vector_fallback')

        await self.trace.append_step(RetrievalTraceStep.from_bundle(bundle))
        return bundle.truncate_to_budget()
```

Platform tools:

```python
BRAIN_TOOLS = {
  'brain.search_cells': SearchCellsTool,
  'brain.upsert_cell_edges': UpsertCellEdgesTool,
  'brain.traverse_cell_graph': TraverseCellGraphTool,
  'brain.query_engrams': QueryEngramsTool,
  'brain.get_engram_view': GetEngramViewTool,
}
```

No N+1 Brain calls: batch cells, edges, engrams, and Engram View reads per graph run; cache by tenant/scope/source hash.

</details>

<details>
<summary>TOON v0 codec skeleton</summary>

**Status:** Target Phase 5, intentionally minimal. Full compression registry and analytics move to Phase 10.

```python
# contextunity/packages/core/src/contextunity/core/toon/codec.py
class TOONCodec:
    version = 'toon.v0'

    def encode(self, rows: tuple[StructuredEvidenceRow, ...]) -> EncodedSection:
        if not rows:
            return 'toon.v0\ncolumns:\nrows:0\n'
        columns = list(rows[0].keys())
        for row in rows:
            if list(row.keys()) != columns:
                raise ValueError('toon.v0 requires stable columns')
        body = ['|'.join(columns)]
        body.extend('|'.join(self._escape(row[col]) for col in columns) for row in rows)
        payload = 'toon.v0\nrows:%d\n%s' % (len(rows), '\n'.join(body))
        if self.decode(payload) != rows:
            raise ValueError('toon.v0 round-trip failed')
        return payload

    def decode(self, payload: EncodedSection) -> tuple[StructuredEvidenceRow, ...]:
        # Decode exact rows, null markers, unicode, and escaped separators.
        ...

    def encode_or_fallback(
        self,
        section: StructuredSection,
        *,
        min_savings_pct: float,
    ) -> EncodedStructuredSection:
        try:
            toon = self.encode(section.rows)
            if token_estimate(toon) < section.json_token_estimate * (1 - min_savings_pct / 100):
                return EncodedStructuredSection.toon(toon)
        except TOONCodecError as exc:
            self.metrics.record_fallback(exc.reason)
        return EncodedStructuredSection.json(self.json_codec.encode(section))
```

Golden tests must cover empty rows, one row, unicode, nulls, numbers, booleans, escaped delimiters, redaction fields, and JSON fallback.

</details>

<details>
<summary>Consolidation Cycle workflow skeleton</summary>

**Status:** Target Phase 5. BrainDreamer plans; Workers execute activities; BrainCurator writes BrainEngram.

```python
class BrainDreamer:
    async def plan(
        self,
        *,
        auth: VerifiedAuthContext,
        request: ConsolidationRequest,
    ) -> ConsolidationJob:
        candidates = await self.selector.select_candidates(
            auth=auth,
            scope_path=request.scope_path,
            sources=['execution_traces', 'debug_cases', 'final_verdicts', 'synapses', 'cells', 'cell_edges'],
            window=request.evidence_window,
        )
        if not candidates.has_minimum_evidence():
            return ConsolidationJob.no_change(...)
        return ConsolidationJob.planned(...)

class ConsolidationCycleActivities:
    async def compile_markdown(self, job: ConsolidationJob) -> DraftEngram:
        evidence = await self.fetch_evidence(job.candidate_refs)
        return await self.compiler.to_markdown(evidence)

    async def generate_engram_view_candidate(self, draft: DraftEngram) -> DraftEngramView:
        return await self.engram_view_generator.generate(draft)

class BrainCurator:
    async def accept(
        self,
        job: ConsolidationJob,
        draft: DraftEngram,
        view: DraftEngramView | None,
    ) -> CuratorDecision:
        if not draft.evidence_refs:
            return await self.no_change(job, reason='missing_evidence')
        engram = await self.brain.activate_engram(draft.to_activation_input())
        if view and view.fidelity_score >= self.min_fidelity:
            await self.brain.put_engram_view(view.for_engram(engram.engram_id))
        return CuratorDecision.accepted(engram)
```

Worker guardrail:

```text
Worker may fetch, analyze, compile drafts, run fidelity checks, and return artifacts.
Worker must not decide durable memory policy or directly activate final BrainEngram.
```

</details>

<details>
<summary>Cold export and DuckDB readback skeleton</summary>

**Status:** Target Phase 5. Use current `MatchDuckDB` only as characterization
input. Replace it with a typed Brain dataset-match capability and Router tool,
migrate the Commerce matcher graph, and remove the direct/engine-coupled surface
after parity. Add general cold export records and an offload candidate. This
skeleton is not production S3 upload.

```python
class ColdExportService:
    async def export_slice(
        self,
        *,
        auth: VerifiedAuthContext,
        request: ColdExportInput,
    ) -> ColdExportRecord:
        rows = await self.storage.fetch_export_rows(auth=auth, request=request)
        redacted_rows = self.redactor.apply(rows)
        parquet_bytes = self.duckdb.write_parquet_bytes(redacted_rows, schema_version='phase5.v1')
        content_hash = sha256_bytes(parquet_bytes)
        trusted_ref = await self.local_objects.put_bounded(
            auth=auth,
            content_hash=content_hash,
            data=parquet_bytes,
            root=self.config.trusted_local_root,
        )
        offload_candidate = ExternalOffloadCandidate.from_verified_export(
            auth=auth,
            request=request,
            trusted_ref=trusted_ref,
            content_hash=content_hash,
        )
        record = await self.brain.register_cold_export(
            export_kind=request.export_kind,
            scope_path=request.scope_path,
            schema_version='phase5.v1',
            trusted_local_ref=trusted_ref,
            offload_candidate=offload_candidate,
            content_hash=content_hash,
            source_hash=hash_refs(rows),
            source_refs=collect_refs(rows),
            row_count=len(rows),
            redaction_state='verified',
        )
        await self.verify_readback(record)
        return record

    async def verify_readback(self, record: ColdExportRecord) -> None:
        sample = await self.duckdb.read_parquet(record.trusted_local_ref, limit=100)
        if not sample_matches_source_hashes(sample, record.source_hash):
            raise ColdExportReadbackMismatch(record.export_id)
```

Security:

1. DuckDB must be read-only for LLM-generated analytical queries.
2. Object URI allowlists and path confinement are required.
3. `_test` is excluded from production export unless explicitly sanitized.
4. `_audit` may store derived audit artifacts only, never raw tenant evidence.

</details>

<details>
<summary>Concrete test skeletons and commands</summary>

**Status:** Target Phase 5; no mocks-only success.

Executable test signatures and fixtures live in the linked ACDD tasks, where
their protocols and named result models can be type-checked against the real
implementation. This phase document intentionally does not preserve untyped
pytest pseudocode as a competing contract authority.

Commands:

```bash
cd contextunity
pytest services/brain/tests/integration/test_scope_path_retrieval.py
pytest services/brain/tests/integration/test_cell_edges.py
pytest services/brain/tests/integration/test_engrams.py
pytest services/brain/tests/integration/test_engram_view.py
pytest packages/core/tests/test_toon_codec.py
pytest services/router/tests/integration/test_graph_first_retrieval.py
pytest services/worker/tests/test_consolidation_cycle.py
pytest services/brain/tests/integration/test_cold_export.py
```

</details>

---

## 9. Configuration and Feature Flags

Feature flags are service-local `.yml` fields. Do not add phase flags or separate phase-mode behavior.

Suggested Phase 5 flags:

```yaml
# brain.yml
search_cells:
  enabled: true  # BRAIN_SEARCH_CELLS_ENABLED; emergency false returns one gate_off summary
  max_descendant_depth: 8  # BRAIN_SEARCH_CELLS_MAX_DESCENDANT_DEPTH; Core hard max is 64

cell_edges:
  enabled: false
  max_graph_hops: 3
  max_results: 1000

engrams:
  enabled: false

engram_view:
  enabled: false
  format: "engram_view.index"
  min_reduction_pct: 40
  fidelity_threshold: 0.90
  structured_codec_enabled: false
  structured_codec: "toon.v0"
  fallback_structured_codec: "json"
  fallback: "markdown"

synapses:
  aging_enabled: false
  aging:
    inactive_days: 30
    decay_amount: 0.05
    max_updates_per_cycle: 1000

cold_export:
  enabled: false
  local_backend: "filesystem" # trusted local staging only
  trusted_local_root: "file://./.contextunity/cold"
  require_content_hash: true
  parquet_schema_version: "phase5.v1"
```

```yaml
# router.yml — the production caller owns this gate
memory:
  graph_first_retrieval:
    enabled: false
    max_cells: 50
    max_engrams: 5
    max_graph_hops: 3
    vector_fallback_limit: 20
    rrf_enabled: false
    rrf_k: 60
lab:
  headless:
    enabled: false
    max_files: 500
    max_total_bytes: 10485760
```

```yaml
# worker.yml
consolidation_cycle:
  enabled: false
  max_jobs_per_cycle: 20
  max_evidence_refs_per_job: 10000
  max_candidate_cells: 500
  max_candidate_edges: 1000
  require_closed_evidence_refs: true
```

Environment mapping is explicit and tested through the same Pydantic resolver:
`BRAIN_SEARCH_CELLS_ENABLED`, `BRAIN_SEARCH_CELLS_MAX_DESCENDANT_DEPTH`, `BRAIN_CELL_EDGES_ENABLED`,
`BRAIN_ENGRAMS_ENABLED`, `BRAIN_ENGRAM_VIEW_ENABLED`,
`BRAIN_ENGRAM_VIEW_STRUCTURED_CODEC_ENABLED`,
`BRAIN_SYNAPSES_AGING_ENABLED`, `BRAIN_COLD_EXPORT_ENABLED`,
`ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED`, and
`ROUTER_LAB_HEADLESS_ENABLED`, and `WORKER_CONSOLIDATION_CYCLE_ENABLED`. An environment value is a config C0 input to the
named nested field, not a second flat config authority.

---

## 10. Test Data Strategy

| Field                 | Detail                                                                                                                            |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| BrainCell fixtures    | Deterministic project BrainCells with `scope_path`, current-bridge rows with `scope_path`, documentation BrainCells under `_doc`. |
| CellEdges fixtures    | Supports/contradicts/depends-on/derived-from/part-of relations with known graph traversal answers.                                |
| BrainSynapse fixtures | Phase 2/4 Q-value and final-verdict fixtures with closed source refs. |
| Evidence-ref fixtures | Phase 4 DAG/FinalVerdict, ExecutionTrace, DebugCase and bounded ExecutionTraceArtifact refs with owner lookup fixtures. `WorkflowRunRecord` is absent/deferred and is not a CP-5 fixture input. |
| Engram fixtures       | Expected Markdown BrainEngrams from fixed closed source refs. |
| Engram View fixtures  | `engram_view.index` candidates with known token counts, focus refs, and fidelity canary answers.                                  |
| TOON fixtures         | Structured evidence arrays with expected TOON payloads, JSON fallback cases, and round-trip assertions.                           |
| Cold fixtures         | Small DuckDB/Parquet exports with object refs, source hashes, schema versions, backend type, and redaction metadata.              |
| Tenants               | `contextmed`, `commerce-pim`, `acme_backend`, `_doc`, `_test`; `_system` only through internal platform tests.                    |
| Fixture safety        | Production snapshots must be depersonalized and redacted before entering fixtures. Prefer generated data for CP-5 gates.          |
| Metadata              | Use JSON metadata fields for phase/source/seed/provenance; no phase-specific SQL columns.                                         |

---

## 11. Performance and Reliability Baselines

These are living targets verified after implementation:

| Operation                 | Initial target                                                  | Notes                                                                      |
| ------------------------- | --------------------------------------------------------------- | -------------------------------------------------------------------------- |
| Scoped BrainCell search | p95 ≤ 10 ms for 50k cells with scope index                      | All `SearchScope` modes, strict cell/summary decode and cohort cutover included. |
| CellEdges graph traversal | p95 ≤ 25 ms for 3 hops / 1k candidate edges                     | Bounded max hops/results.                                                  |
| Graph-first retrieval     | p95 ≤ 80 ms excluding LLM calls                                 | Includes engram, edge, keyword, and fallback decision.                     |
| Engram View load          | p95 ≤ 5 ms after storage fetch                                  | Payload may be PassByRef.                                                  |
| Engram View generation    | living target; record CP-5 baseline                             | Offline/Consolidation Cycle path.                                                  |
| TOON v0 encode/decode     | p95 ≤ 2 ms for 1k simple rows                                   | Lossless structured sections only.                                         |
| Consolidation Cycle job planning  | p95 ≤ 200 ms for candidate selection excluding Worker execution | Uses bounded owner-indexed EvidenceRef/Synapse reads. |
| Cold export sample        | ≥ 10k records/min local backend                                 | Measures export before object upload; upload/readback measured separately. |
| Cold local readback       | p95 ≤ 200 ms for small fixture readback                         | DuckDB reads Parquet through the trusted-local ref; remote S3 is Phase 6.  |

Regression threshold: CP-5 fails if p95 latency regresses by more than 15% against accepted Phase 5 benchmarks without documented mitigation.

---

## 12. Migration and Rollback

| Mechanism           | Rule                                                                                                                         |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Feature flags       | Service-local `.yml` fields only. No phase flags.                                                                            |
| Search scope       | Core hard max is `SEARCH_SCOPE_MAX_DEPTH=64`; `brain.yml: search_cells.enabled=true` and `search_cells.max_descendant_depth=8` are Brain-owned. Every descendants request carries explicit depth; Brain may reject above its cap, never clamp/widen. Emergency gate-off applies uniformly to tenant/exact/descendants. |
| Search cutover      | CU-461 changes the application contract and all current callers in one repository slice. Deployment/Ansible and data migration remain unchanged; no compatibility path is retained. |
| CellEdges flag      | `brain.yml: cell_edges.enabled` / `BRAIN_CELL_EDGES_ENABLED` defaults off until canonical caller tests pass. |
| Graph-first flag    | `router.yml: memory.graph_first_retrieval.enabled` / `ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED` is the single runtime gate. |
| Engram flag         | `brain.yml: engrams.enabled` / `BRAIN_ENGRAMS_ENABLED` defaults off until Curator/read caller tests pass. |
| Engram View flag    | `brain.yml: engram_view.enabled` / `BRAIN_ENGRAM_VIEW_ENABLED` defaults off until generation/Router fallback tests pass. |
| TOON v0 flag        | `brain.yml: engram_view.structured_codec_enabled` defaults off until round-trip/token/fallback tests pass. |
| Consolidation Cycle flag | `worker.yml: consolidation_cycle.enabled` / `WORKER_CONSOLIDATION_CYCLE_ENABLED` defaults off; PATH L/T caller tests must hit the resolver. |
| Synapse aging flag  | `brain.yml: synapses.aging_enabled` / `BRAIN_SYNAPSES_AGING_ENABLED` defaults off; Worker does not own policy. |
| Cold export flag    | `brain.yml: cold_export.enabled` / `BRAIN_COLD_EXPORT_ENABLED` defaults off until Worker/readback caller tests pass. |
| Cold staging backend | `brain.yml: cold_export.local_backend` selects an allowlisted trusted-local backend. `s3`/`r2` are invalid until Phase 6 implements encrypted offload. |
| Rollback            | Restore the prior application bytes. Brain data/indexes are unchanged, so rollback requires no data rewrite. |
| Physical storage    | Phase 1 already settled canonical Brain memory table names; Phase 5 must not rename them again.                              |

Rollback must preserve:

1. Phase 1 Blackboard and PassByRef.
2. Phase 2 BrainSynapse records and Q-values.
3. Phase 3 BrainCells and documentation BrainCells.
4. Phase 4 Execution Traces, UDB cases, and domain-owned DAG/FinalVerdict records.
5. Existing graph-edge rows and BrainCell rows.
6. BrainEngram Markdown even if Engram View or TOON v0 is disabled.
7. Tenant isolation for project tenants, `_doc`, `_test`, and `_system`.

---

## 13. CP-5 Validation Matrix

Rows 1–13 and 15–22 form CP-5A/CP-5B. Row 14 is the independent P5-X
Q-aging gate; it is recorded when enabled and cannot block CP-5 or compensate
for a failed core row.

| #   | Gate                     | Test type        | Pass condition                                                                                                              |
| --- | ------------------------ | ---------------- | --------------------------------------------------------------------------------------------------------------------------- |
| 1   | Scope-path contract      | Unit/contract    | Core/SDK expose one validated `SearchScope`, strict cell/final-summary result and one Brain-private authorized storage boundary; canonical rows remain readable. |
| 2   | Scope tenant isolation   | Integration      | Project, `_doc`, `_test`, `_system` scope boundaries fail closed.                                                           |
| 3   | CellEdges contract       | Integration      | Create/query/traverse CellEdges through canonical API over `cell_edges`.                                                    |
| 4   | Synapse separation       | Regression       | BrainSynapse and CellEdges APIs cannot return each other's records.                                                         |
| 5   | Graph-first cascade      | Integration      | Retrieval follows seed/edge/reverse-Engram/verified-view/raw-gap/vector order, returns graph-related Engrams, and records source paths. |
| 6   | ReadQueue parity         | Load/integration | Graph-first retrieval batches/caches and degrades safely.                                                                   |
| 7   | BrainEngram storage      | Integration      | BrainEngram created with closed source refs and content hash. |
| 8   | BrainEngram lifecycle    | Integration      | Draft/active/superseded/archived/rejected behavior is deterministic.                                                        |
| 9   | Engram View v0           | Integration      | `engram_view.index` generated with source refs, source hash, content hash, token estimate, focus/expand, and fallback.        |
| 10  | Engram View fidelity     | Golden           | Fidelity canary passes or Router falls back to Markdown.                                                                    |
| 11  | TOON v0                  | Unit/golden      | Structured sections round-trip exactly, improve tokens when enabled, or fall back to JSON.                                  |
| 12  | Consolidation Cycle ownership    | Workflow         | BrainDreamer plans, Worker executes, BrainCurator writes.                                                                   |
| 13  | Dream no-change          | Workflow         | Insufficient evidence emits no-change and creates no empty engram.                                                          |
| 14  | Q aging `P5-X`           | Integration      | Q dimensions update through Synapse API; generated composite remains derived.                                               |
| 15  | Cold export              | Integration      | Trusted-local export/readback succeeds with source integrity/redaction, emits an offload candidate, and rejects external plaintext upload. |
| 16  | Documentation BrainCells | Integration      | Phase 5 runbooks/docs are BrainCells under `_doc` with visibility metadata.                                                 |
| 17  | `_test` exclusion        | Integration      | Fixtures do not feed production learning/export.                                                                            |
| 18  | Local parity             | Integration      | Local and Postgres backends share payload/API behavior.                                                                     |
| 19  | End-to-end CP-5          | Integration      | Closed owner-validated evidence refs → ConsolidationRun → BrainEngram → Engram View/TOON → Router retrieval/Execution Trace passes without mocks-only success. |
| 20  | Performance              | Benchmark        | Baselines met or accepted mitigation recorded.                                                                              |
| 21  | Operator surface         | Integration      | CLI calls canonical gRPC/SDK for scoped search, CellEdge traversal, Engram/View reads and Consolidation status; no direct DB or direct Curator write. |
| 22  | Canonical SearchCells cutover | Contract | Exactly one unversioned typed RPC/SDK schema remains; caller matrix, stale-client rejection, backend parity, and repository release proofs pass with no data rewrite. |

---

## 14. Files and Paths to Touch

Expected implementation areas:

```text
contextunity/
├── packages/core/protos/brain.proto
│   └── prove the sole SearchCells(ContextUnit) descriptor/envelope unchanged; typed payload changes in Core, not a second RPC
├── packages/core/src/contextunity/core/
│   ├── search_cells.py                         — NEW sole public SearchScope/SearchCell/request/item/summary/result owner
│   ├── __init__.py                             — sole public export set; no policy aliases
│   ├── sdk/clients/brain/search_cells.py       — NEW strict stream codec and gate-off result projection
│   ├── sdk/clients/brain/knowledge.py          — canonical facade only; delete cells-only/versioned methods
│   └── toon/                                   — NEW minimal TOON v0 codec for structured Engram View sections
├── services/brain/src/contextunity/brain/
│   ├── search_cells.py                         — NEW private authority/authorizer/settings/query/use-case owner
│   ├── core/config/main.py                     — SearchCellsConfig + canonical environment mapping; remove ScopePathsConfig
│   ├── service/brain_service.py                — one use-case construction point
│   ├── service/handler_base.py                 — injected use-case field
│   ├── service/handlers/cell_search.py         — strict Core request in; Core cell/summary items out
│   ├── payloads/knowledge.py                   — remove transitional SearchCellsPayload only
│   ├── storage/protocols/knowledge.py          — closed SearchCellsStore capability
│   ├── storage/sqlite/search.py                — AuthorizedSearchScope predicates
│   ├── storage/postgres/store/search.py        — AuthorizedSearchScope predicates
│   └── storage/postgres/schema.py              — existing online scope index validation plus additive engram/view/cold-export schema
├── services/router/src/contextunity/router/
│   ├── service/mixins/execution/runtime_scope.py — NEW cache context manager independent of evidence
│   ├── service/mixins/execution/{agent.py,agent_unary.py,node.py} — create/close one execution scope
│   ├── service/mixins/execution/{runtime_evidence_setup.py,runtime_evidence_finalizer.py} — remove cache ownership
│   ├── modules/providers/storage/brain.py      — typed SearchScope input and summary projection
│   ├── core/memory.py                          — explicit tenant mode + require_applied
│   ├── cortex/subagents/prompt_generator.py    — explicit tenant mode + require_applied
│   ├── cortex/compiler/platform_tools/brain/read_search.py — explicit mode + require_applied
│   └── cortex/udb_reporter.py                  — byte-identical infra-only retry
├── services/forge/src/contextunity/forge/lab/mcp/tools/docs.py — `_doc` tenant mode + typed gate-off error mapping
├── packages/core/tests/{test_search_cells_contract.py,test_search_cells_sdk.py}
├── services/brain/tests/{unit/test_search_cells_use_case.py,integration/test_scope_path_retrieval.py}
├── services/router/tests/unit/{test_search_cells_callers.py,test_execution_scope.py}
├── services/forge/tests/test_docs_search.py
├── tests/fixtures/phase5/
│   ├── cells_scope_seed_45.jsonl
│   ├── cell_edges_seed_45.jsonl
│   ├── evidence_refs_seed_45.jsonl
│   ├── engrams_expected/
│   ├── engram_view_expected/
│   ├── toon_expected/
│   └── cold_export/
├── services/brain/tests/integration/{test_cell_edges.py,test_engrams.py,test_engram_view.py}
├── packages/core/tests/test_toon_codec.py
├── services/router/tests/integration/test_graph_first_retrieval.py
└── services/worker/tests/test_consolidation_cycle.py
```

---

## 15. Phase 6 Readiness

Phase 5 is complete only when the immediate Phase 6 consumer can assume:

### Phase 6 encrypted external-object offload readiness

1. Cold-export candidates carry verified identity, purpose, classification,
   redaction state, schema/size bounds, source integrity and provenance.
2. Phase 5 proves trusted-local refs only and rejects protected external-object
   destinations; Phase 6 turns a candidate into an
   `EncryptedExternalObjectRef` under ADR-0015.
3. Engram View has no special encryption semantics. Any payload class uses the
   same encrypted-offload boundary only when its bytes leave trusted storage.
4. Phase 6 receives enough integrity and provenance metadata for encrypted
   upload, readback, AtomicShadowSwap and later backup verification without
   reopening Phase 5 memory semantics.
5. Phase 5 exposes one universal Core `SearchScope` and one unversioned typed `SearchCells` schema after CU-461 maps every caller; V1/V2 adapters, compatibility aliases and mixed execution are removed while stale clients fail closed.

Phase 7 and Phase 8 assumptions are owned by the Phase 6 and Phase 7 handoffs
respectively. Phase 5 must not certify consumers that bypass its immediate
security successor.

---

## 16. Completion Criteria

CP-5 passes when:

- [ ] Canonical scope retrieval uses one Core `SearchScope` through every caller, one Brain authorizer/private capability and both backends with tenant isolation.
- [ ] Exactly one unversioned typed `SearchCells` RPC/SDK schema remains; V1/V2 names and compatibility paths are removed, repository rollback restores prior application bytes, and Brain data requires no rewrite.
- [ ] CellEdges / `cell_edges` API works over canonical `cell_edges` and remains separate from BrainSynapse.
- [ ] Graph-first retrieval expands bounded seed evidence, reverse-resolves and
  deduplicates related active BrainEngrams, fills raw gaps, uses vector last,
  and records the complete source choice as typed explanations/Execution Trace
  steps.
- [ ] BrainEngram / `engrams` target storage/API exists with source-linked Markdown as canonical compiled memory.
- [ ] Engram View / `engram_view` v0 generates `engram_view.index` from BrainEngram and source cells, supports focus/expand, and falls back to Markdown on failure.
- [ ] TOON v0 encodes structured Engram View sections losslessly, improves eligible token counts, and falls back to JSON when unsafe or not useful.
- [ ] Engram View fidelity, redaction, source-hash, and tenant-isolation tests pass.
- [ ] Consolidation Cycle ownership is enforced: BrainDreamer plans, Workers execute, BrainCurator writes.
- [ ] Consolidation Cycle consumes only closed refs to Phase 4 Execution Trace, DAG/FinalVerdict, BrainCell, CellEdge, BrainSynapse, DebugCase, and bounded `ExecutionTraceArtifact/v1` owners without introducing a generic journal or redesigning owner contracts; `WorkflowRunRecord` and generic Artifact refs are excluded.
- [ ] Cold Layer export/readback readiness is proven for CP-5 fixture slices;
  external plaintext targets reject and the typed offload candidate is ready.
- [ ] Documentation and runbooks are BrainCells under `_doc` with visibility metadata.
- [ ] `_test` fixtures are excluded from production learning/export.
- [ ] Network/media, desktop/voice, geospatial product work, sandbox/Constitution, ContextForge product UI, CAS/ContextSeed, Borg, and LoRA implementation remain outside Phase 5 gates.
- [ ] Phase 6 can proceed from stable graph memory, BrainEngram, derived Engram
  View, provenance, redaction and tenant boundaries.

Independent P5-X completion is recorded in its owning task journals, not as a
CP-5 prerequisite: Q aging uses only canonical BrainSynapse APIs; Commerce
migrates from `MatchDuckDB`; Headless Lab remains read-only; and
RouterArchitect/ACP/MiniCPM adoption remains non-authoritative and fail-closed.
