# Canonical Vocabulary

This document defines the canonical vocabulary for the ContextUnity ecosystem. All phase docs, implementation plans, agents, and reviews must use these terms.

## 1. Core Services

| Canonical name | Responsibility |
|---------------|----------------|
| **ContextRouter** | Mind + transport. Graph compilation, routing, model/tool selection, protocol handling, PII masking through RouterShadower. |
| **ContextBrain** | Memory + Dreamer. Memory ownership, retrieval, learning traces, Consolidation Cycle policy, governance, archival policy. |
| **ContextWorker** | Recursive executor. Executes hot tasks, heavy workflows, and sandboxed code. Workers execute consolidation but do not decide what should be consolidated. |
| **ContextShield** | The Citadel. Keys, encryption, signing, policy, Constitution, AOT/security boundaries. |
| **ContextForge** | Workspace. Forge Mode for humans; Lab Mode for agents; ForgeLibrarian indexes project knowledge and rules into Brain. |

## 2. Extensions
Extensions consume platform services via contracts. They are not platform services, not part of the canonical 5-service mesh, and not required to pass core phase gates. They operate at external/minimal trust unless a specific deployment hardens them separately.

| Extension | Package/status | Responsibility |
|-----------|----------------|----------------|
| **ContextCommerce** | `contextunity/extensions/commerce/` | PIM on Django Oscar, AI product matching via RLM, harvester pipelines, outcome-driven learning. Products as BrainCells, match scores in BrainSynapses, category structure as CellEdges. |
| **ContextRAG** | `contextunity/extensions/rag/` | RAG on platform memory. Graph-first retrieval via CellEdges before vector fallback; embedding pipeline via WorkerSandman; retrieval quality learning via BrainSynapse. Embeddings stored as BrainCells. |
| **ContextNews** | manifest-first POC extension pattern | News intelligence. Automated monitoring and ingestion; canonical event clustering; named entity extraction; signal scoring via BrainSynapses; alert triggers dispatch ContextRouter graphs. Articles, canonical events, and entities are BrainCells. |
| **ContextHub** | planned exchange extension | Cross-instance transport and exchange layer. Transports ContextSeeds between instances under governance. |
| **Spatial Extension** | — | Geospatial intelligence, maps, location-aware products, spatial UI. Core keeps `scope_path`/ltree only as memory scoping. |
| **Network Extension** | — | P2P, DNS, mDNS, WireGuard/Tailscale, service mesh, relay/edge networking. Core keeps abstract ContextNet hooks and local in-process registry. |
| **Desktop & Voice Extension**| — | Wayland, desktop shell, tray agents, voice input/dialog. Core keeps CLI/MCP/tool contracts. |

## 3. Project Manifests

| Term | Canonical meaning |
|------|-------------------|
| **ContextUnityProject manifest** | Project-level contract stored as `contextunity.project.yaml`. It declares services, tenant scope, Router graphs, tool bindings, model policy, tracing, Worker workflows, Brain domains, and Shield/secret references. Runtime clients are transport surfaces; the manifest is the execution source of truth. |
| **`contextunity/v1alpha8`** | Current manifest version under an in-version contract correction: typed domains live directly under `router.config` (`models`, `tools`, `prompts`, `memory`, `conductor`), tracing lives under `observability.tracing`, graph overrides use `router.graph.*.config`, and `router.graph.*.runtime` is the opaque template/executor bag. The intermediate `router.config.policy` wrapper is migration debt, not canonical shape. Unknown `apiVersion` values fail closed. |
| **`router.graph`** | Canonical v1alpha8 graph map. Each key is a graph id; each value declares a template, inline nodes, overrides, toolkits, typed graph config, and runtime bindings. |
| **`yaml:<template>`** | Explicit Router YAML-template reference, for example `template: "yaml:retrieval_augmented"`. |

### Configuration authority layers

| Layer | Authority | Canonical scope |
|-------|-----------|-----------------|
| **C0** | Deployment/operator | Service instance config, environment/credential inputs, security and resource ceilings. |
| **C1** | Project | Typed `contextunity.project.yaml` intent. |
| **C2** | Graph | Typed `router.graph.<id>.config` override. |
| **C3** | Node | Explicit typed node-local override. |

C0–C3 are defined by [ADR-0002](../adr/0002-manifest-first-architecture.md)
and must not be confused with the L0–L4 data/type boundaries.

## 4. Actors

### 4.1. Router Actors
| Canonical name | Purpose |
|----------------|---------|
| **RouterArchitect** | Designs and compiles graphs/DAGs. |
| **RouterChronos** | Scheduling, time, cadence, and rhythm. |
| **RouterConductor** | Selects models, tools, and execution route. |
| **RouterCensor** | Evaluates outputs and verdicts. |
| **RouterShadower** | Hides/anonymizes PII and external traffic. |
| **RouterGatekeeper** | Controls ingress traffic. |
| **RouterPathfinder** | Core routing/discovery seam. |

### 4.2. Brain Actors
| Canonical name | Purpose |
|----------------|---------|
| **BrainDreamer** | Plans Consolidation Cycle work and initiates Workers for consolidation, linter, synthesis, export, and distillation-preparation tasks. Worker workflows execute heavy work; Dreamer does not train models directly. |
| **BrainCurator** | Manages memory promotion, quality, and consolidation policy. Writes BrainEngrams from governed evidence. |
| **BrainArchiver** | Backups, restore verification, cold/archive flows, and Phase 10 storage/compression policy coordination. |
| **BrainMaintenance** | Scheduled maintenance policy owner for cleanup, aging, linter cadence, and lifecycle hygiene. |

### 4.3. Worker Actors
| Canonical name | Purpose |
|----------------|---------|
| **WorkerRunner** | Fast/hot-path execution. |
| **WorkerStrongman** | Heavy CPU/GPU/RAM workflows. |
| **WorkerSandman** | Isolated untrusted-code execution in sandbox/microVM posture. |
| **WorkerTestMan** | Golden tests, chaos tests, benchmark gates, regression harness. |
| **WorkerAuditor** | Planned background audit workflow executor. Reads scoped evidence through APIs and writes derived signed findings/checkpoints through the future audit-storage contract; not a memory owner and not a governance authority. |

### 4.4. Shield Actors
| Canonical name | Purpose |
|----------------|---------|
| **ShieldVault** | KMS, secrets, keys, PKI. |
| **ShieldCipher** | Cryptographic authority for external-object payload protection: key epochs, algorithm/policy approval, protected read/write evidence, and signed AtomicShadowSwap receipts. It does not own object-store I/O or domain pointers. |
| **ShieldSigner** | Ed25519 signatures and signing authority. |
| **ShieldSentry** | Firewall, Constitution, static/security policy checks. |

### 4.5. Forge Actors
| Canonical name | Purpose |
|----------------|---------|
| **ForgeLibrarian** | Indexes docs, plans, rules, and project knowledge into Brain; exposes agent-facing retrieval tools. |

## 5. Memory Entities

| Canonical term | Target storage/API | Definition |
|----------------|-------------------|------------|
| **Blackboard** | `blackboard` | Hot active-cell store: tenant-scoped TTL (`UNLOGGED`) payloads and PassByRef UUIDs plus a bounded scoped metadata menu (`BlackboardSticker/v1`). Complements Memory and Graph; not durable knowledge, not a classical opportunistic scheduler, not a generic Event Bus. Strict fan-in accounting remains Router `CoordinationFrame`; graph admission may declare conditions over sticker kinds in a scope. |
| **BrainCell** | `cells` | Atomic knowledge unit: fact, preference, configuration item, document chunk, extracted context, or documentation record. Documentation records are BrainCells under `_doc` with documentation metadata. Not a Blackboard sticker. |
| **BrainSynapse** | `synapses` | Experience/learning trace: action, reasoning, outcome, fault class, reward, Q-values. Not a graph edge and not a GraphBuilder — RouterArchitect/compiler own topology; Synapse biases route/tool choice. |
| **CellEdges** | `cell_edges` | Explicit semantic graph relations between BrainCells. Not Task-DAG edges and not sticker-to-sticker links. Consumed primarily via graph-first cascade / CompilerAutoInject; explicit drill-down via `TraverseCellGraph` (CLI/MCP/platform tool). |
| **BrainEngram** | `engrams` | Canonical compiled memory artifact produced by Consolidation Cycle from BrainCells, CellEdges, and BrainSynapse evidence. Default node-context surface (wiki-first); not a Blackboard sticker (a sticker may `owner_ref` an Engram). |
| **Engram View** | `engram_view` | Derived agent-facing projection of a BrainEngram. It belongs to the BrainEngram lifecycle, is disposable/regeneratable, and must be discarded if source-hash, fidelity, tenant, or redaction checks fail. Its default indexed access surface is EngramIndex. It is not a special encryption boundary; only an externalized payload follows ADR-0015. |
| **EngramIndex** | `engram_view.index` | Derived addressable index over a BrainEngram: lossless head, summary rows, BrainCell/CellEdges refs, `source_hash` checks, and focus/expand operations. Not canonical memory and not a compression-only codec. |
| **Conversation History** | Brain `ConversationRecord` + bounded query/retention projections; target `conversation_records` storage | Canonical owner-specific record of tenant/user/session conversation input. ContextBrain owns durability; Router writes/recent-reads, Worker synthesis/retention consumes older projections, and Forge/admin reads through Brain APIs. Records preserve `source_hash`, optional `graph_run_id` and idempotency. Conversation content is not Execution Trace, UDB, BrainCell or BrainSynapse. |
| **Episode / episodic_events** | removed; migration-only historical name | The public Episode RPC/SDK/type/handler/admin/Forge surface and vector storage are deleted. Reversible SQLite/Postgres migrations may recognize the physical legacy name only to reconcile into Conversation History or restore a downgrade; no runtime compatibility alias exists. |

## 6. Storage and Payloads

| Term | Definition |
|------|------------|
| **PassByRef** | Large or shared payloads travel as a closed union of typed references rather than inline blobs. Blackboard UUID refs, trusted-local object refs, external-offload candidates, and encrypted-external refs are distinct variants; a raw URI is not interchangeable with all of them. |
| **`TrustedLocalObjectRef`** | Phase 5 reference to bytes kept inside the trusted local/project boundary, with local URI, content hash, size, media type, tenant/project scope and provenance. It may be used as the source of a later offload candidate. |
| **`ExternalOffloadCandidate`** | Domain-owned Phase 5 request to protect and externalize payload bytes. Carries policy and a trusted-local source ref, but is not a durable external ref and does not authorize a plaintext external write. |
| **`EncryptedExternalObjectRef`** | Phase 6 durable metadata-only reference to immutable ciphertext in external S3/R2-compatible storage. Carries object identity, plaintext/ciphertext hashes as policy permits, algorithm/key epoch and signed protection receipt; never plaintext or key material. |
| **S3-compatible object storage** | External/minimal-trust backing for large payloads, cold exports, backups, VM images, WASM artifacts, seed files, and CAS blobs. Under ADR-0015 it receives encrypted payload bytes only; signed metadata refs/receipts remain with the owning domain. |
| **`s3_uri`** | Historical/current implementation field for an object location. In new external-offload contracts it is valid only inside an `EncryptedExternalObjectRef` with complete signed protection metadata; it is not a standalone authorization or plaintext-write contract. |
| **`content_hash`** | Integrity value for referenced content. A Content-Addressable Storage implementation may use a digest internally, but it may not expose a cross-tenant equality oracle in a tenant-visible ID or object path. |
| **Content-Addressable Storage (CAS storage)** | Optional Phase 10 addressing and same-protection-scope deduplication layer for large immutable artifacts. It returns an opaque tenant/project/purpose-bound `cas_ref` whose versioned `backing_ref` is the existing ADR-0015 `TrustedLocalObjectRef` or `EncryptedExternalObjectRef`; a raw SHA-256 URI is not the public contract. Direct ADR-0015 object refs remain a permanent supported path. CAS storage is useful when the same Seed, LoRA dataset/adapter, cold export, or other immutable artifact is reused; it is not memory truth, an encryption layer, a backup requirement, or the compare-and-swap operation. |
| **Borg backup** | Deduplicated point-in-time backup strategy. |

## 7. Architecture Patterns & Concepts

| Canonical term | Definition |
|----------------|------------|
| **Flat Memory** | The foundational memory architecture. Memory is not merely a tool agents call — it is the shared medium agents operate in. Agents exchange UUID pointers to records in ContextBrain; the compiler auto-injects memory through the canonical typed `router.config.memory` contract. Flat Memory spans three complementary layers documented in ADR-0004: durable Memory (Cells/Edges/Synapses/Engrams/Conversation History), Active cells (Blackboard stickers), and Graph runtime (admission/CF/Architect). "Flat" does not forbid CellEdges, BrainEngrams, or regeneratable views, and does not imply blanket application-level encryption of Brain/Postgres rows. |
| **Vector Memory** | Embedding infrastructure inside Flat Memory. Production: PostgreSQL with pgvector. Local mode: SQLite-vec. Vector search is the fallback path in Graph-First retrieval, not the primary. |
| **Federated Execution** | Inversion of Control pattern where ContextUnity generates intents and the project executes them inside its own perimeter through BiDi gRPC streams (`ToolExecutorStream`). The platform never takes database credentials or executes inside the project boundary. |
| **ContextUnit** | Transport envelope for inter-service communication. Carries UUID/object references rather than full large payloads. |
| **ContextToken** | Capability/auth token minted and validated through core/security flows. |
| **Safe adapter** | Typed, reviewable execution surface between agents and real tools/databases/APIs. |
| **LLM boundary** | Core safety rule: the LLM can reason, propose, summarize, and explain, but it is not the authority for direct tool access, database writes, secrets, memory promotion, or production state changes. |
| **Deterministic agent execution** | ContextUnity posture for converting probabilistic agent intent into bounded actions through manifests, Router paths, Shield policy, Worker execution, typed adapters, tests, bounded Execution Trace evidence, domain-owned records, and review gates. |
| **ContextProjection** | Shared core representation policy for choosing JSON, Markdown, TOON, or EngramIndex at prompt/injection/serialization boundaries with safe fallback to canonical sources. Not a separate service, runtime, or language layer. |
| **Context Lineage** | Tenant-safe, typed provenance navigation across BrainCell evidence, BrainSynapse experience, BrainEngram compiled knowledge, and optional ContextSeed package membership. It is a federated owner-backed view, not a strict hierarchy, storage model, promotion authority, or replacement for CellEdges/Execution Trace. |
| **Agent Hierarchy / `/agents/hierarchy/`** | removed after Phase 8 Graph Journey parity | Target-legacy Forge tree reconstructed heuristically from trace provenance strings. Typed Task DAG/Graph Journey owns execution navigation; Brain Context Lineage separately owns Cell/Synapse/Engram provenance. No redirect or compatibility alias joins them. |
| **ContextNet** | Abstract network/discovery contract used by core services. |
| **ContextSeed** | Portable knowledge pack for cross-instance exchange. Belongs in core domain; Hub transports it. |
| **ContextHub** | Governed cross-instance exchange extension. |
| **ContextUnity instance** | One local, team, product, or hosted deployment of ContextUnity with its own tenants, memory, manifests, governance, and trust decisions. |
| **Knowledge exchange** | Cross-instance movement of curated knowledge, procedures, manifests, benchmark evidence, artifact refs, and adapter metadata. |
| **ContextLedger** | Accounting/provenance subset around exchange and event history. |
| **Task DAG** | ContextRouter execution graph for multi-step work. Tracks `dag_id`, `graph_run_id`, `node_id`, `node_attempt`, fan-out/fan-in groups, verdicts, retries, and outcomes. |
| **Execution Trace** | Brain-owned durable record of one bounded graph/run, including ordered steps and attempts, normalized usage/cost, timing, bounded prompt evidence, provenance/security flags, terminal status and optional protected artifact refs. Router finalizes it through a typed application port over `LogTrace`; `GetTraces`, Brain admin trace RPCs, and Forge Graph Journey are its canonical read surfaces. Raw prompts, responses, secrets, exception text, and tool payloads are forbidden in the immutable Trace JSON. |
| **ExecutionTraceArtifact** | Brain-owned protected child logically attached to one Trace attempt but physically separate from immutable Trace JSON. The initial closed `model_io` kind stores admitted bounded provider-bound request/visible-response content with separate authorization and hot/archive/restore/optional-purge lifecycle. It is not Conversation History, BrainCell, automatic memory/training input, or a generic blob bag. |
| **UniversalDebugBus (UDB)** | Domain subsystem for negative-experience memory, not a deployed service or generic lifecycle-event bus. Immutable `FaultOccurrence` facts correlate into `DebugCase` state with recurrence, mitigation, recovery evidence, resolution, and reopen history. Routine successful events do not enter UDB. |
| **`event_journal` (legacy physical name)** | Historical pre-Phase-4 physical name for Execution Trace storage. It may appear only in reversible migration and historical documentation; runtime storage and fresh schemas use `execution_traces`. It does not define an Event Journal product or authorize generic event APIs. |
| **DLQ-0** | Bounded metadata-only availability fallback for a fault occurrence that cannot yet reach idempotent UDB ingestion. Replay targets UDB; DLQ-0 is not a trace store, generic event journal, or second authority. |
| **TOON** | Token-Oriented Object Notation. |
| **ContextRank** | Derived Brain-owned quality/trust/freshness score over cells, edges, synapses, engrams, tools, seeds, and registry artifacts. Phase 9 computes it shadow-first; Phase 10 may consume it read-only for routing and ecosystem ranking. Not storage, not authority, and not a service. |
| **Ecosystem Registry** | Governed index for signed ContextSeeds, procedure BrainEngrams/runbooks, extension manifests, compatibility reports, and optional LoRA adapter metadata. |
| **LoRA Distillation** | Mandatory Phase 10 teacher-student workflow. Governed BrainSynapse and explicitly owned outcome/review evidence become tenant-scoped training signal; Worker trains adapters; Router serves in shadow/fallback mode; Shield signs/encrypts artifacts; WorkerAuditor records eligibility findings. Execution Trace or UDB references may support provenance but are not an undifferentiated training ledger. |

## 8. Tenants

| Tenant | Purpose |
|--------|---------|
| **`_doc` tenant** | System tenant for documentation BrainCells with documentation metadata and explicit visibility. No blanket visibility and no tenant bypass. |
| **`_test` tenant** | System tenant for fixtures/regression data. Strictly isolated, used only for testability contracts and test execution. |
| **`_system` tenant** | System tenant for internal platform records only. Project-specific durable knowledge normally belongs under the project tenant. |
| **`_audit` tenant (planned)** | Proposed tenant for derived audit artifacts. It is not in the current reserved-tenant allowlist and must not be used until its contract, authorization, storage, and tests land. Raw evidence remains with its original owner and scope. |

**Tenant Lifecycle** is the planned Shield-authoritative state and
Worker-orchestrated process for provisioning, suspension, resumption and
verified retirement. Suspension revokes access before background
reconciliation; retirement requires export/backup/hold/erasure proofs. It is
not a new service or a distributed ACID transaction.

## 9. Security & Governance Patterns

| Canonical term | Definition |
|----------------|------------|
| **Citadel** | ContextShield-protected immutable/security boundary. |
| **Constitution** | Rule set enforced by ShieldSentry for code/security verification. |
| **No raw tool access** | Safety pattern where agents do not directly hold credentials or unrestricted database/tool handles. |
| **Compare-and-swap** | Optimistic atomic update of a versioned logical pointer only when its expected prior version still matches. Always spell out this operation; it is unrelated to Content-Addressable Storage. |
| **AtomicShadowSwap** | Safe encrypted-external-object rotation/migration protocol: Worker writes a new immutable ciphertext object through Shield-approved crypto, Shield verifies/signs the protection receipt, the pointer-owning domain compare-and-swaps its versioned logical pointer, and cleanup occurs only after commit/rollback retention gates. For a CAS-backed object whose plaintext is unchanged during key/ciphertext rotation, the CAS binding registry owns this commit for its `backing_ref` while the opaque `cas_ref` stays stable. Shield never owns the domain pointer. |
| **CryptographicMonopoly** | Single owner of signing authority/private signing material. |
| **ThreeLayerPromotion** | Memory promotion from hot/raw to governed durable layers and archive. |
| **NeuroPath** | Governed maturation path for one immutable generated artifact. It binds the artifact digest to owner-issued classification, execution, evaluation, review, governance and target activation/rollback receipts. It is not a service, global artifact ledger, generic activation RPC, or action authority. |
| **DualGating** | Novelty gate plus relevance gate for memory recording. |
| **Source confidence caps** | Anti-theater rule: confidence is capped by evidence type. User claims, agent synthesis, runtime verification, imported seeds, and audited facts cannot all claim the same certainty. |
| **Problem Thread** | Governance/evidence index that links memory and work to an active problem, objective, or decision chain. Not a raw event store. |
| **Continuity Ledger** | Continuity/checkpoint index for recovery, handoff, restoration proof, and long-running work. Distinct from Execution Trace, UDB fault/recovery memory, and domain audit records. |
| **Memory Linter** | Phase 9 framework that detects contradictions, orphans, stale facts, weak evidence, scope drift, visibility drift, source-hash drift, and unsafe export/distillation candidates. |
| **CompilerAutoInject** | Compiler inserts memory read/write behavior based on graph/manifest metadata. |
| **Graph-First, Vector-Fallback** | Retrieval posture where scope-path filtering, CellEdge graph traversal, structured filters, and keyword retrieval happen before vector search; vector search (pgvector HNSW / SQLite-vec) is fallback, not default. |
| **Inversion of Control** | Federated execution pattern: ContextUnity does not take project credentials or execute inside project boundaries. |
| **Platform builds itself** | ContextUnity prepares docs, CLI, MCP, TestMan, bounded Execution Trace evidence, UDB negative-path evidence, Brain memory, and sandbox boundaries so agents can safely build and validate ContextUnity itself. |
| **Local mode** | Core local development posture using local/in-process execution where appropriate, including SQLite-vec/in-process mesh plans. |
| **Open personal assistant** | Open or self-hostable agent assistant pattern, including OpenClaw-like systems: model-agnostic, tool-using, local/personal automation by default. |
| **Closed provider agent platform** | Provider-owned agent environment with hosted models, tools, workflows, and memory. |

## 10. Decision, Lifecycle, and Capacity Vocabulary

| Canonical term | Meaning |
|---|---|
| **Read Bulkhead** | Bounded global/per-tenant concurrency, fair queueing, and deadline enforcement for reads. It grants capacity, not authorization, trust, or product eligibility. |
| **Engram Materialization State** | Whether a compiled BrainEngram version is `draft`, `active`, `superseded`, `archived`, or `rejected`. |
| **Engram Governance State** | Governance maturity/disposition: `provisional`, `review_required`, `durable`, `deprecated`, or `blocked`. |
| **Engram Eligibility Decision** | Read-time derived decision over materialization, governance, source validity, scope, and visibility. It does not mutate lifecycle state. |
| **Task DAG Preflight** | Non-authoritative validation and findings for a plan candidate. A successful preflight does not authorize execution. The closed contract is `TaskDAGPreflightReport`. |
| **Task DAG Compilation Result** | Compiler-owned result and optional immutable compiled-graph ref. `TaskDAGCompilationResult` is not execution authorization. |
| **Model Catalog Qualification** | Evidence-backed determination that an immutable model/runtime profile may become a qualified catalog entry. Qualification is separate from operator/config enablement and per-request route eligibility. |
| **Delegation Eligibility** | Local deterministic decision that a peer commitment satisfies current policy and dispatch constraints. The closed decision contract is `DelegationEligibilityDecision`; it does not mutate peer lifecycle state. |

Normative rules:

1. Product vocabulary names the owning capacity, lifecycle, decision, or evidence boundary explicitly.
2. Capacity and resource control use **bulkhead**.
3. Memory maturity uses **governance state**.
4. Read usability uses **eligibility decision**.
5. Candidate checking uses **preflight** or **validation**.
6. Compiler output uses **compilation result**.
7. Authority-bearing allow/deny uses an explicit owner-specific contract.
   Generic `ExecutionAuthorizationDecision` is not canonical. Current concrete
   examples include Shield `EffectAuthorizationDecision`; compilation,
   preflight, classification, review, and signature presence alone never grant
   execution authority.
8. Model evidence gating uses **qualification**.
9. **Promotion** owns lifecycle mutation; eligibility and qualification are read-only determinations.
10. Preview, preflight, compilation, classification, and review are evidence,
    not execution authority. The executing boundary must resolve and verify its
    concrete owner-issued authorization immediately before the effect.

## 11. Workspace Modes

| Mode | Audience | Purpose |
|------|----------|---------|
| **Forge Mode** | Human operator | Dashboard, docs, MCP config, observability, manual control. |
| **Lab Mode** | Agents and supervised automation | Self-coding, test generation, LoRA/distillation workflows, security verification, sandboxed execution. |
