# Canonical Vocabulary

This document defines the canonical vocabulary for the ContextUnity ecosystem. All phase docs, implementation plans, agents, and reviews must use these terms.

## 1. Core Services

| Canonical name | Responsibility |
|---------------|----------------|
| **ContextRouter** | Mind + transport. Graph compilation, routing, model/tool selection, protocol handling, PII masking through RouterShadower. |
| **ContextBrain** | Memory + Dreamer. Memory ownership, retrieval, learning traces, Dream Cycle policy, governance, archival policy. |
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
| **`contextunity/v1alpha8`** | Current manifest schema. Uses `router.config.policy`, typed `router.config.memory`, `router.graph.*.config.memory`, and `router.graph.*.runtime` for opaque template/executor keys. Unknown `apiVersion` values fail closed. |
| **`router.graph`** | Canonical v1alpha8 graph map. Each key is a graph id; each value declares a template, inline nodes, overrides, toolkits, typed graph config, and runtime bindings. |
| **`yaml:<template>`** | Explicit Router YAML-template reference, for example `template: "yaml:retrieval_augmented"`. |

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
| **BrainDreamer** | Plans Dream Cycle work and initiates Workers for consolidation, linter, synthesis, export, and distillation-preparation tasks. Worker workflows execute heavy work; Dreamer does not train models directly. |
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
| **WorkerAuditor** | Background audit workflow executor. Reads scoped evidence through APIs and writes derived signed findings/checkpoints to `_audit`; not a memory owner and not a governance authority. |

### 4.4. Shield Actors
| Canonical name | Purpose |
|----------------|---------|
| **ShieldVault** | KMS, secrets, keys, PKI. |
| **ShieldCipher** | Encryption/decryption and AtomicShadowSwap. |
| **ShieldSigner** | Ed25519 signatures and signing authority. |
| **ShieldSentry** | Firewall, Constitution, static/security policy checks. |

### 4.5. Forge Actors
| Canonical name | Purpose |
|----------------|---------|
| **ForgeLibrarian** | Indexes docs, plans, rules, and project knowledge into Brain; exposes agent-facing retrieval tools. |

## 5. Memory Entities

| Canonical term | Target storage/API | Definition |
|----------------|-------------------|------------|
| **Blackboard** | `blackboard` | Ephemeral hot-layer coordination bus. Stores transient records and UUID references with TTL. Not durable knowledge. |
| **BrainCell** | `cells` | Atomic knowledge unit: fact, preference, configuration item, document chunk, extracted context, or documentation record. Documentation records are BrainCells under `_doc` with documentation metadata. |
| **BrainSynapse** | `synapses` | Experience/learning trace: action, reasoning, outcome, fault class, reward, Q-values. Not a graph edge. |
| **CellEdges** | `cell_edges` | Explicit semantic graph relations between BrainCells. Separate from BrainSynapse. |
| **BrainEngram** | `engrams` | Canonical compiled memory artifact produced by Dream Cycle from BrainCells, CellEdges, and BrainSynapse evidence. Its human-readable Markdown surface is canonical. |
| **Engram View** | `engram_view` | Derived agent-facing projection of a BrainEngram. It belongs to the BrainEngram lifecycle, is disposable/regeneratable, and must be discarded if source-hash, fidelity, tenant, or redaction checks fail. Its default indexed access surface is EngramIndex. |
| **EngramIndex** | `engram_view.index` | Derived addressable index over a BrainEngram: lossless head, summary rows, BrainCell/CellEdges refs, `source_hash` checks, and focus/expand operations. Not canonical memory and not a compression-only codec. |
| **user_facts** | `user_facts` | Raw fact input table. Acts as a physical input bridge to governed BrainCell lifecycle and confidence caps. Not a public durable memory owner. |
| **episodic_events** | `episodic_events` | Raw episode input table. Acts as a physical input bridge. Used for extraction and synthesis. Not public durable knowledge. |

## 6. Storage and Payloads

| Term | Definition |
|------|------------|
| **PassByRef** | Large or shared payloads travel as UUID/object references rather than inline blobs. Typical metadata: URI plus `content_hash`. |
| **S3-compatible object storage** | Object-storage backing for large payloads, cold exports, backups, VM images, WASM artifacts, seed files, and CAS blobs. |
| **`s3_uri`** | Current/planned implementation field for direct object-storage references. |
| **`content_hash`** | Hash used to verify referenced content and prepare CAS migration/dedup. |
| **CAS** | Content-Addressable Storage. Stores blobs by SHA-256 and returns `cas://sha256:{hash}` references. |
| **Borg backup** | Deduplicated point-in-time backup strategy. |

## 7. Architecture Patterns & Concepts

| Canonical term | Definition |
|----------------|------------|
| **Flat Memory** | The foundational memory architecture. Memory is not a tool agents call — it is the shared medium agents operate in. Agents exchange UUID pointers to records that sit in ContextBrain; the compiler auto-injects memory context via `pipeline: memory: true`. |
| **Vector Memory** | Embedding infrastructure inside Flat Memory. Production: PostgreSQL with pgvector. Local mode: SQLite-vec. Vector search is the fallback path in Graph-First retrieval, not the primary. |
| **Federated Execution** | Inversion of Control pattern where ContextUnity generates intents and the project executes them inside its own perimeter through BiDi gRPC streams (`ToolExecutorStream`). The platform never takes database credentials or executes inside the project boundary. |
| **ContextUnit** | Transport envelope for inter-service communication. Carries UUID/object references rather than full large payloads. |
| **ContextToken** | Capability/auth token minted and validated through core/security flows. |
| **Safe adapter** | Typed, reviewable execution surface between agents and real tools/databases/APIs. |
| **LLM boundary** | Core safety rule: the LLM can reason, propose, summarize, and explain, but it is not the authority for direct tool access, database writes, secrets, memory promotion, or production state changes. |
| **Deterministic agent execution** | ContextUnity posture for converting probabilistic agent intent into bounded actions through manifests, Router paths, Shield policy, Worker execution, typed adapters, tests, Event Journal evidence, and review gates. |
| **ContextProjection** | Shared core representation policy for choosing JSON, Markdown, TOON, or EngramIndex at prompt/injection/serialization boundaries with safe fallback to canonical sources. Not a separate service, runtime, or language layer. |
| **ContextNet** | Abstract network/discovery contract used by core services. |
| **ContextSeed** | Portable knowledge pack for cross-instance exchange. Belongs in core domain; Hub transports it. |
| **ContextHub** | Governed cross-instance exchange extension. |
| **ContextUnity instance** | One local, team, product, or hosted deployment of ContextUnity with its own tenants, memory, manifests, governance, and trust decisions. |
| **Knowledge exchange** | Cross-instance movement of curated knowledge, procedures, manifests, benchmark evidence, artifact refs, and adapter metadata. |
| **ContextLedger** | Accounting/provenance subset around exchange and event history. |
| **Task DAG** | ContextRouter execution graph for multi-step work. Tracks `dag_id`, `graph_run_id`, `node_id`, `node_attempt`, fan-out/fan-in groups, verdicts, retries, and outcomes. |
| **UniversalDebugBus** | Cross-service debugging/event stream that captures typed failures and feeds observability, governance, TestMan, Dream Cycle, and Phase 10 analytics/distillation. |
| **Event Journal** | Durable typed event history built from UniversalDebugBus ingestion, Task DAG lifecycle events, and service evidence. Raw audit evidence remains tenant-scoped here rather than being copied into `_audit`. |
| **DLQ-0** | Pre-DebugBus dead-letter queue for typed events that cannot yet be persisted/classified/delivered. |
| **TOON** | Token-Oriented Object Notation. |
| **ContextRank** | Derived Brain-owned quality/trust/freshness score over cells, edges, synapses, engrams, tools, seeds, and registry artifacts. Phase 9 computes it shadow-first; Phase 10 may consume it read-only for routing and ecosystem ranking. Not storage, not authority, and not a service. |
| **Ecosystem Registry** | Governed index for signed ContextSeeds, procedure BrainEngrams/runbooks, extension manifests, compatibility reports, and optional LoRA adapter metadata. |
| **LoRA Distillation** | Mandatory Phase 10 teacher-student workflow. Governed BrainSynapse/Event Journal evidence becomes tenant-scoped training signal; Worker trains adapters; Router serves in shadow/fallback mode; Shield signs/encrypts artifacts; WorkerAuditor records eligibility findings. |

## 8. Tenants

| Tenant | Purpose |
|--------|---------|
| **`_doc` tenant** | System tenant for documentation BrainCells with documentation metadata and explicit visibility. No blanket visibility and no tenant bypass. |
| **`_test` tenant** | System tenant for fixtures/regression data. Strictly isolated, used only for testability contracts and test execution. |
| **`_system` tenant** | System tenant for internal platform records only. Project-specific durable knowledge normally belongs under the project tenant. |
| **`_audit` tenant** | System tenant for derived audit artifacts only: signed findings, run manifests, compliance indexes, anomaly summaries, auditor checkpoints, and redacted reports. Raw evidence remains tenant-scoped in Event Journal/DLQ-0. |

## 9. Security & Governance Patterns

| Canonical term | Definition |
|----------------|------------|
| **Citadel** | ContextShield-protected immutable/security boundary. |
| **Constitution** | Rule set enforced by ShieldSentry for code/security verification. |
| **No raw tool access** | Safety pattern where agents do not directly hold credentials or unrestricted database/tool handles. |
| **AtomicShadowSwap** | Safe rotation/migration protocol: write shadow artifact, verify, atomically flip pointer, clean old artifact after success. |
| **CryptographicMonopoly** | Single owner of signing authority/private signing material. |
| **ThreeLayerPromotion** | Memory promotion from hot/raw to governed durable layers and archive. |
| **DualGating** | Novelty gate plus relevance gate for memory recording. |
| **Source confidence caps** | Anti-theater rule: confidence is capped by evidence type. User claims, agent synthesis, runtime verification, imported seeds, and audited facts cannot all claim the same certainty. |
| **Problem Thread** | Governance/evidence index that links memory and work to an active problem, objective, or decision chain. Not a raw event store. |
| **Continuity Ledger** | Continuity/checkpoint index for recovery, handoff, restoration proof, and long-running work. Distinct from raw Event Journal evidence. |
| **Memory Linter** | Phase 9 framework that detects contradictions, orphans, stale facts, weak evidence, scope drift, visibility drift, source-hash drift, and unsafe export/distillation candidates. |
| **CompilerAutoInject** | Compiler inserts memory read/write behavior based on graph/manifest metadata. |
| **Graph-First, Vector-Fallback** | Retrieval posture where scope-path filtering, CellEdge graph traversal, structured filters, and keyword retrieval happen before vector search; vector search (pgvector HNSW / SQLite-vec) is fallback, not default. |
| **Inversion of Control** | Federated execution pattern: ContextUnity does not take project credentials or execute inside project boundaries. |
| **Platform builds itself** | ContextUnity prepares docs, CLI, MCP, TestMan, DebugBus, Brain memory, and sandbox boundaries so agents can safely build and validate ContextUnity itself. |
| **Local mode** | Core local development posture using local/in-process execution where appropriate, including SQLite-vec/in-process mesh plans. |
| **Open personal assistant** | Open or self-hostable agent assistant pattern, including OpenClaw-like systems: model-agnostic, tool-using, local/personal automation by default. |
| **Closed provider agent platform** | Provider-owned agent environment with hosted models, tools, workflows, and memory. |

## 10. Workspace Modes

| Mode | Audience | Purpose |
|------|----------|---------|
| **Forge Mode** | Human operator | Dashboard, docs, MCP config, observability, manual control. |
| **Lab Mode** | Agents and supervised automation | Self-coding, test generation, LoRA/distillation workflows, security verification, sandboxed execution. |
