

# ==========================================================================
# FILE: docs/adr/0001-agentic-swarm-ecosystem.md
# ==========================================================================

# ADR-0001: Agentic Swarm Ecosystem

## Status
Accepted

## Context
Phase 0 establishes the preflight doctrine to prevent architectural drift during the rebuilding of ContextUnity. The core premise of the system must be explicitly defined before any implementation (Phases 1-8) occurs. We need a clear definition of what ContextUnity is, and who its primary actors are.

## Decision
ContextUnity is an **Agentic Swarm Ecosystem**: a governed runtime for agent swarms, memory, tools, policy, and human workspace. The platform is designed to let agents help build the platform itself, but only through bounded CLI/MCP/tool surfaces, auditable memory, and deterministic security gates.

## Alternatives considered
* Treating agents purely as external clients utilizing a traditional API. (Rejected: limits the ability for agents to participate in building and maintaining the ecosystem itself).
* Unrestricted self-modification by agents. (Rejected: unsafe, leads to rapid architecture degradation without boundaries).

## Consequences
* Core APIs must be stable, composable, auditable, and explicitly usable by both humans and agents.
* Every new feature or interface must consider the "agent-as-a-user" path.
* Bounded CLI/MCP/test tools must be maintained as first-class surfaces.

## Non-goals
* Creating a general-purpose artificial general intelligence (AGI).
* Providing unregulated code execution environments without governance or security bounds.


# ==========================================================================
# FILE: docs/adr/0002-manifest-first-architecture.md
# ==========================================================================

# ADR-0002: Manifest-First Architecture

## Status
Accepted

## Context
As the ecosystem scales with multiple projects and tools, wiring them together via ad-hoc Python code leads to brittle connections, scattered configuration, and opaque system behavior. We need a deterministic, declarative way to define how projects connect to the platform.

## Decision
We adopt a **Manifest-First Architecture**. Projects connect and configure their integration with the platform exclusively through a `contextunity.project.yaml` manifest file.

## Alternatives considered
* Programmatic Python wiring (e.g., DSLs in code). (Rejected: difficult to statically analyze, harder for agents to modify safely, prone to hidden side-effects).
* Environment variables or separate JSON configs. (Rejected: too fragmented, lacks a unified declarative structure for graph behavior).

## Consequences
* Graph behavior, tool registration, and service connections enter the system through the manifest compiler.
* Ad-hoc Python wiring for core configuration is strictly forbidden.
* The manifest compiler becomes a critical system component enforcing architectural invariants (Phase 1).

## Non-goals
* Replacing all runtime logic with YAML (business logic still resides in Python).
* Forcing dynamic runtime state into static files.


# ==========================================================================
# FILE: docs/adr/0003-inversion-of-control-federated-execution.md
# ==========================================================================

# ADR-0003: Inversion of Control / Federated Execution

## Status
Accepted

## Context
A centralized system holding credentials for all connected client databases or services poses a massive security and liability risk. Furthermore, pushing all data through a central bottleneck restricts scalability and violates trust boundaries.

## Decision
We enforce **Inversion of Control and Federated Execution**. ContextUnity does not take client database credentials. Projects execute federated tools inside their own perimeter and return results to the platform.

## Alternatives considered
* Centralized credential management where ContextUnity directly queries client databases. (Rejected: unacceptable security posture, complex VPC peering requirements).

## Consequences
* We must rely on BiDi (Bidirectional) / federated tool execution.
* ContextToken scoping becomes mandatory for establishing trust boundaries.
* Project-owned handlers execute the actual workloads within their own infrastructure.

## Non-goals
* Managing client infrastructure or deployment of the federated executors.
* Solving P2P networking at the core level (this is deferred to the Network Extension).


# ==========================================================================
# FILE: docs/adr/0004-flat-memory-as-medium.md
# ==========================================================================

# ADR-0004: Flat Memory as Medium

## Status
Accepted

## Context
Agents often treat memory as a peripheral—calling a specific "save" or "load" tool when they deem it necessary. This leads to fragmented context, missed insights, and a reliance on the agent's explicit decision to remember something.

## Decision
**Flat Memory is the Medium**. Memory is not a manual tool call; it is the shared medium in which agents operate natively.

## Alternatives considered
* Explicit "MemorySave" and "MemorySearch" tools exposed to agents as their only memory interface. (Rejected: relies too heavily on agent planning capabilities, creates friction in continuity).

## Consequences
* PassByRef, Blackboard, and BrainSynapse lookup must be baked into the core execution loops.
* Compiler auto-injection of memory context starts early in the pipeline.
* Agents passively accumulate and utilize memory through their environment rather than explicitly managing the storage layer.

## Non-goals
* Creating a monolithic, unindexed dump of all text (Memory is flat but highly structured via graph/edges).
* Eliminating all explicit semantic search (search is still available, but contextual memory is injected passively).


# ==========================================================================
# FILE: docs/adr/0005-hybrid-grpc-brain.md
# ==========================================================================

# ADR-0005: Hybrid gRPC + Brain

## Status
Accepted

## Context
Communication between microservices requires distinct channels for distinct purposes. Mixing synchronous fast-path execution with heavy, persistent state management creates bottlenecks and degrades performance.

## Decision
We adopt a **Hybrid gRPC + Brain** communication model. gRPC is strictly reserved for fast, synchronous communication. ContextBrain handles all persistent, asynchronous memory and heavy state.

## Alternatives considered
* Using REST/HTTP for everything. (Rejected: too slow, lacks strict proto contracts).
* Pushing all data through gRPC streams, including large memory dumps. (Rejected: clogs the transport layer, limits message sizes, increases latency).

## Consequences
* Do not push large data payloads through gRPC; instead, pass references (PassByRef) and resolve them via Brain.
* Do not replace immediate control flow with asynchronous memory writes. Use gRPC for control, Brain for state.

## Non-goals
* Replacing gRPC with Kafka/RabbitMQ for standard service-to-service synchronous calls.
* Making Brain a real-time message broker.


# ==========================================================================
# FILE: docs/adr/0006-sandwich-architecture.md
# ==========================================================================

# ADR-0006: Sandwich Architecture

## Status
Accepted

## Context
Balancing flexible, non-deterministic agent planning with strict, safe execution is challenging. Mixing these concerns in the same layer leads to agents circumventing security or execution engines becoming too rigid to support emergent planning.

## Decision
We enforce a **Sandwich Architecture**. Creative planning stays "above" the execution line, while deterministic execution and safety stay "below" it.

## Alternatives considered
* Agents having direct, unmediated access to system execution APIs to execute their plans fluidly. (Rejected: catastrophic security and stability risks).
* Hardcoding all workflows so no planning is required. (Rejected: defeats the purpose of an agentic swarm ecosystem).

## Consequences
* ContextRouter and Swarm components are permitted to plan, dream, and be creative.
* ContextWorker, ContextShield, and storage systems must remain tightly bounded, deterministic, and oblivious to creative intent.
* A strict boundary exists where a creative plan is compiled into a deterministic execution graph before hitting the Worker layer.

## Non-goals
* Removing LLMs entirely from the execution layer (LLMs can be used for deterministic extraction, but not open-ended planning at the Worker level).


# ==========================================================================
# FILE: docs/adr/0007-governance-is-not-storage.md
# ==========================================================================

# ADR-0007: Governance is not Storage

## Status
Accepted

## Context
As memory and knowledge accumulate, the system must decide both *how trustworthy* an item is (Governance) and *where it should physically reside* based on access frequency (Storage tiering). Conflating these two concepts creates rigid systems where, for example, "highly trusted" data is forced into expensive hot storage even if rarely accessed.

## Decision
**Governance ≠ Storage**. Trust quality and physical storage location are strictly independent axes.

## Alternatives considered
* Tying promotion directly to storage tiers (e.g., promoted knowledge automatically moves to in-memory Redis). (Rejected: breaks cost optimization and decoupled architecture).

## Consequences
* Confidence promotion gates (Governance) dictate whether knowledge is accepted as true or authoritative.
* Hot/Warm/Cold storage movement (Storage) is dictated entirely by access patterns, retention policies, and cache algorithms.
* An authoritative BrainEngram can exist in cold storage if rarely queried.

## Non-goals
* Building a custom storage engine. We rely on standard DBs (PostgreSQL) but apply these conceptual axes in our application logic.


# ==========================================================================
# FILE: docs/adr/0008-recovery-is-not-continuity.md
# ==========================================================================

# ADR-0008: Recovery is not Continuity

## Status
Accepted

## Context
When a service or agent session crashes and restarts, restoring its memory to look exactly as it did before the crash can hide the failure from observability systems. This creates a false sense of uninterrupted continuity, complicating debugging and audit trails.

## Decision
**Recovery ≠ Continuity**. A recovered session is not a continuous session, and the system must record the interruption explicitly.

## Alternatives considered
* Transparent recovery where the session resumes identically without any marker. (Rejected: hides faults, breaks the causal chain in the Event Journal).

## Consequences
* The ContinuityLedger must mark recovered state honestly.
* Agents resuming work after a crash or eviction must be aware they are in a recovered state.
* The Event Journal will show an explicit recovery event rather than a seamless continuation.

## Non-goals
* Preventing automatic recovery (recovery should still be automatic, but properly logged).


# ==========================================================================
# FILE: docs/adr/0009-no-change-is-state.md
# ==========================================================================

# ADR-0009: No-Change is State

## Status
Accepted

## Context
In many systems, if an action produces no new data (e.g., a search returns empty, or a diff yields no changes), the event is silently discarded to save space. However, in an agentic ecosystem, learning that a path yields nothing is crucial intelligence that prevents future agents from repeating the same dead-end actions.

## Decision
**No-Change is State**. Outcomes that result in no new data are meaningful state changes in the agent's knowledge graph and must be treated as such.

## Alternatives considered
* Silently dropping events that do not mutate domain data. (Rejected: prevents agents from learning negative results).

## Consequences
* Outcomes like `no_evidence_found`, `no_state_change`, `uncertainty_increased`, and `candidate_rejected` are valid and meaningful.
* Event logs, DebugBus, and confidence audit logs must explicitly store non-changes.
* BrainSynapses will record traces of failed or empty attempts to inform future Q-value routing.

## Non-goals
* Storing massive amounts of completely redundant polling data (e.g., empty heartbeat logs). This applies to active tool executions and queries.


# ==========================================================================
# FILE: docs/adr/0010-wiki-first-compilation.md
# ==========================================================================

# ADR-0010: Wiki-First Compilation

## Status
Accepted

## Context
Raw memory (BrainCells) contains noise, contradictions, and fragmented facts. Exposing agents directly to raw memory for every query increases token costs, latency, and hallucination risks. We need a way to present consolidated, high-signal knowledge.

## Decision
**Wiki-First Compilation**. Knowledge should be compiled into structured products (BrainEngrams) rather than relying solely on raw semantic search over atomic facts (BrainCells).

## Alternatives considered
* Pure RAG over raw cells for every query. (Rejected: inefficient, noisy, lacks synthesized consensus).

## Consequences
* Engrams are compiled knowledge products; Cells are raw material.
* Agents should prefer BrainEngram surfaces before falling back to raw cells.
* The Dream Cycle (ContextBrain) is responsible for periodically consolidating Cells into Engrams.

## Non-goals
* Deleting raw Cells once an Engram is formed (Cells are retained for provenance and auditability).


# ==========================================================================
# FILE: docs/adr/0011-graph-first-vector-fallback.md
# ==========================================================================

# ADR-0011: Graph-First, Vector-Fallback

## Status
Accepted

## Context
Vector search (e.g., pgvector) is often treated as a silver bullet for retrieval. However, it struggles with precise entity relationships, spatial boundaries, and explicit access controls, leading to irrelevant or out-of-scope results.

## Decision
**Graph-First, Vector-Fallback**. Vector search is a fallback mechanism, not the default retrieval path.

## Alternatives considered
* Pure vector-based semantic search for all retrieval. (Rejected: inaccurate for structured queries, harder to enforce strict tenant and graph boundaries).

## Consequences
* Retrieval must prefer spatial, graph (CellEdges), engram, structured, and keyword filters before invoking pgvector.
* Vector search is used to bridge semantic gaps only after structured boundaries have narrowed the search space.

## Non-goals
* Removing vector search entirely (it remains a powerful tool for unstructured semantic matching within a bounded subgraph).


# ==========================================================================
# FILE: docs/adr/0012-aot-before-l3-autonomy.md
# ==========================================================================

# ADR-0012: AOT before L3+ Autonomy

## Status
Accepted

## Context
As agents gain autonomy (Level 3+), they require the ability to generate code, create workflows, and self-direct across multiple steps. Allowing this without strict, pre-compiled security boundaries invites runaway execution and severe security vulnerabilities.

## Decision
**AOT before L3+ Autonomy**. Higher autonomy requires compiled security boundaries Ahead-Of-Time (AOT).

## Alternatives considered
* Just-In-Time (JIT) security checking or purely prompt-based guardrails. (Rejected: trivially bypassed by LLMs, not deterministic).

## Consequences
* Task DAGs, swarms, autonomous graph generation, and generated code must pass through strict ContextShield and ContextWorker gates.
* Boundaries must be statically verifiable before execution begins.

## Non-goals
* Preventing agents from writing code entirely (they can, but it runs in bounded, AOT-verified sandboxes).


# ==========================================================================
# FILE: docs/adr/0013-extensions-do-not-block-core-phases.md
# ==========================================================================

# ADR-0013: Extensions do not block core phases

## Status
Accepted

## Context
ContextUnity has an ambitious scope, including spatial intelligence, P2P networking, and voice interfaces. Tying the delivery of the core orchestration, memory, and security platforms to these specialized domains will paralyze the roadmap.

## Decision
**Extensions do not block core phases**. Specialized domains move to Extensions, and the core platform only maintains the abstract hooks required for them to integrate.

## Alternatives considered
* Building spatial, voice, and networking capabilities directly into the core phases. (Rejected: delays critical core stability, introduces unnecessary dependencies for projects that do not need them).

## Consequences
* P2P/networking, desktop/Wayland, voice, geospatial/spatial products, and optional service-mesh transports move to Extensions.
* Core phases keep only the contracts/hooks needed for extensions to plug in.
* Extension development can proceed in parallel but cannot dictate the critical path of Phases 1-8.

## Non-goals
* Deprioritizing extensions (they are important products, but architecturally decoupled).


# ==========================================================================
# FILE: docs/adr/index.md
# ==========================================================================

# Architecture Decision Records (ADR) Index

This directory contains the core doctrine of ContextUnity, formalized as Architecture Decision Records (ADRs). These decisions form the non-negotiable architectural principles that govern the platform.

* [ADR-0001: Agentic Swarm Ecosystem](0001-agentic-swarm-ecosystem.md)
* [ADR-0002: Manifest-First Architecture](0002-manifest-first-architecture.md)
* [ADR-0003: Inversion of Control / Federated Execution](0003-inversion-of-control-federated-execution.md)
* [ADR-0004: Flat Memory as Medium](0004-flat-memory-as-medium.md)
* [ADR-0005: Hybrid gRPC + Brain](0005-hybrid-grpc-brain.md)
* [ADR-0006: Sandwich Architecture](0006-sandwich-architecture.md)
* [ADR-0007: Governance is not Storage](0007-governance-is-not-storage.md)
* [ADR-0008: Recovery is not Continuity](0008-recovery-is-not-continuity.md)
* [ADR-0009: No-Change is State](0009-no-change-is-state.md)
* [ADR-0010: Wiki-First Compilation](0010-wiki-first-compilation.md)
* [ADR-0011: Graph-First, Vector-Fallback](0011-graph-first-vector-fallback.md)
* [ADR-0012: AOT before L3+ Autonomy](0012-aot-before-l3-autonomy.md)
* [ADR-0013: Extensions do not block core phases](0013-extensions-do-not-block-core-phases.md)


# ==========================================================================
# FILE: docs/architecture/brain-service.md
# ==========================================================================

# Brain Service Architecture

ContextBrain is the centralized knowledge, vector, and graph storage service in the ContextUnity ecosystem.

## Directory Layout

```
services/brain/src/contextunity/brain/
├── service/
│   ├── server.py              # gRPC server with interceptor stack
│   ├── brain_service.py       # Main BrainService (mixin composition)
│   ├── interceptors.py        # BrainPermissionInterceptor
│   ├── helpers.py             # Token/tenant validation
│   ├── payloads.py            # Pydantic validation for gRPC
│   └── handlers/              # Domain-specific handlers
│       ├── knowledge.py       # Search, upsert, graph
│       ├── memory.py          # Episodic/entity memory
│       ├── traces.py          # Agent execution traces
│       ├── taxonomy.py        # Taxonomy CRUD
│       ├── commerce.py        # Commerce/verification
│       └── news.py            # News engine
├── storage/postgres/
│   ├── store/                 # Mixin pattern
│   │   ├── base.py            # Connection management
│   │   ├── search.py          # Vector search (pgvector)
│   │   ├── graph.py           # Knowledge graph CRUD
│   │   ├── episodes.py        # Memory
│   │   └── taxonomy.py        # Categories (ltree)
│   ├── news.py                # News post storage
│   └── schema.py              # DDL definitions
└── core/
    ├── config/                # BrainConfig
    ├── tokens.py              # AccessManager
    └── exceptions.py          # ContextbrainError (thin wrapper → contextcore.exceptions)
```

## Architectural Invariants

* **Multi-Tenant Isolation**: All stored data must be strictly partitioned by `tenant_id`. Cross-tenant reading or writing is strictly forbidden.
* **Vector Dimensions**: `PGVECTOR_DIM` must match the configured embedder model (1536 for OpenAI, 768 for local embedders/Vertex AI).
* **Latency Limits**: Vector retrieval must execute in under 1 second, and reranking must complete in under 500ms.
* **Persistence & Idempotency**: All write operations must be idempotent to prevent duplicate graph edges or facts.
* **Modular Schema**: The database schema is initialized dynamically via `build_schema_sql(vector_dim=X, include_commerce=True, include_news_engine=True)` depending on the active platform modules.
* **Centralization**: Domain projects must never deploy standalone databases for knowledge storage; they must consume and stream updates to ContextBrain using the `BrainClient` SDK.

## gRPC API Surface

All ContextBrain endpoints are defined in `packages/core/protos/brain.proto`. Key endpoints include:
* `Search` / `Upsert` / `GraphSearch` — knowledge storage & retrieval
* `GetTaxonomy` / `SyncTaxonomy` — hierarchical category management (using PostgreSQL `ltree`)
* `AddEpisode` / `GetRecentEpisodes` — episodic memory storing agent contexts
* `LogTrace` / `GetTraces` — observability tracing for reasoning chains

---

## Database Architecture & Migrations

ContextBrain uses PostgreSQL (with `pgvector` and `ltree` extensions) as its primary storage engine, supplemented by DuckDB/Cognee for local/ephemeral analytical graph processing.

### Database Store Mixins
The database class in `storage/postgres/store/base.py` is composed of discrete mixins to partition database code cleanly:
* `SearchMixin`: Vector-based search operations utilizing `pgvector` functions.
* `GraphMixin`: Nodes, edges, and semantic triples management.
* `EpisodesMixin`: Episodic memory recording for agent runs.
* `TaxonomyMixin`: Category hierarchy lookups using Postgres `ltree`.

### Schema & Migrations Golden Path
ContextBrain uses Alembic for schema migrations. Do not run ad-hoc raw SQL commands to modify tables.
1. **Schema DDL Definition**: Define new models or update schemas in `storage/postgres/schema.py` using SQLAlchemy.
2. **Generate Migration**: Run alembic auto-generation command:
   ```bash
   uv run alembic -c services/brain/alembic.ini revision --autogenerate -m "description"
   ```
3. **Inspect Migration**: Open the generated migration script in `services/brain/migrations/versions/` to verify correctness.
4. **Apply Migration**: Run database upgrade command to update the schema:
   ```bash
   uv run alembic -c services/brain/alembic.ini upgrade head
   ```

### Hybrid Engine (DuckDB & Cognee)
For fast local experimentation and memory consolidation workflows:
* **DuckDB Store**: An embedded SQL store (`storage/duckdb_store.py`) used for temporary session-scoped analysis and memory pruning tests.
* **Cognee**: An automatic pipeline engine that parses input chunks, computes vector embeddings, and constructs memory graphs within DuckDB or Postgres.

---

## gRPC RPC Handler Mapping

The gRPC server routes incoming requests in `service/server.py` to corresponding domain handlers under `service/handlers/`.

| gRPC Method | Handler File | Storage Mixin / Function |
|-------------|--------------|-------------------------|
| `Search` | `handlers/knowledge.py` | `SearchMixin.search_vectors()` |
| `Upsert` | `handlers/knowledge.py` | `SearchMixin.upsert_vector()` |
| `GraphSearch`| `handlers/knowledge.py` | `GraphMixin.query_triples()` |
| `SyncTaxonomy`| `handlers/taxonomy.py` | `TaxonomyMixin.sync_ltree()` |
| `GetTaxonomy`| `handlers/taxonomy.py` | `TaxonomyMixin.get_ltree()` |
| `AddEpisode` | `handlers/memory.py` | `EpisodesMixin.insert_episode()` |
| `GetRecentEpisodes`| `handlers/memory.py` | `EpisodesMixin.fetch_episodes()` |
| `LogTrace` | `handlers/traces.py` | `schema.py:TraceTable` (direct SQLAlchemy) |

---

## Security & Authorization Interceptor Stack

All client calls to ContextBrain are intercepted by `BrainPermissionInterceptor` in `service/interceptors.py` before executing the target handler.

### Interceptor Flow
1. **Token Retrieval**: Extract `authorization` metadata header containing the base64-encoded `ContextToken`.
2. **Signature Verification**: Validate token signature using public keys fetched from Shield or key config.
3. **Tenant & Scope Boundary**: For the target RPC method, verify that the token scopes possess the required permission matching the project/tenant context:

| RPC Method | Required Permission Scope |
|------------|---------------------------|
| `Search`, `GraphSearch`, `GetTaxonomy`, `GetRecentEpisodes`, `GetTraces` | `brain:read` |
| `Upsert`, `SyncTaxonomy`, `AddEpisode`, `LogTrace` | `brain:write` |
| `CommerceVerification` | `brain:commerce` |

4. **Context Injection**: Set `context.user_id` and `context.tenant_id` on the gRPC connection context based on variables extracted from the token. Handlers must strictly read these values to isolate database operations.

---

## Configuration Settings

ContextBrain is configured using the following environment variables (mapped to the `BrainConfig` Pydantic schema):

| Environment Variable | Default Value | Description |
|----------------------|---------------|-------------|
| `BRAIN_PORT` | `50051` | Port for the gRPC service daemon. |
| `POSTGRES_URL` | `postgresql://postgres:postgres@localhost:5432/contextbrain` | Primary PostgreSQL database connection string. |
| `PGVECTOR_DIM` | `1536` | Embedding vector dimensions (OpenAI=1536, Vertex=768). |
| `REDIS_URL` | `redis://localhost:6379/1` | Brain cache for tokens and configuration. |
| `ENABLE_COGNEE` | `false` | Enable/disable the Cognee memory pipeline. |
| `ENABLE_DUCKDB_FALLBACK` | `true` | Enable/disable DuckDB local storage fallbacks. |

---

## Golden Path: Adding a New gRPC Method

When extending ContextBrain capabilities, follow this implementation flow:
1. **Proto Definition**: Add the RPC signature in `packages/core/protos/brain.proto`:
   ```proto
   rpc NewMethod(ContextUnit) returns (ContextUnit);
   ```
2. **Rebuild Protos**: Run the compiler script to regenerate Python stubs:
   ```bash
   uv run python scripts/build_protos.py
   ```
3. **Pydantic Payloads**: Define strictly-typed input/output payload models in `service/payloads.py` to validate payload data.
4. **Implement Handler**: Create or update a handler under `service/handlers/`, ensuring it validates the token context and tenant boundaries.
5. **Update Service Mixin**: Expose the method inside `brain_service.py` by routing the gRPC call to the new handler.
6. **SDK Client**: Expose a user-friendly wrapper method in the `BrainClient` class under `packages/core/src/contextunity/core/sdk/brain.py`.


# ==========================================================================
# FILE: docs/architecture/cli-architecture.md
# ==========================================================================

# ContextUnity CLI Architecture

This document describes the design, directory layout, and contract invariants of the ContextUnity CLI (`packages/cli`).

## Role & Layout
The CLI package is the **unified developer entry point** for the ContextUnity platform. It orchestrates local services, manages configuration, and provides data migration/validation tools.

* **Package**: `contextunity-cli` (`contextunity.cli` namespace)
* **Entry point**: `contextunity` binary (via `pyproject.toml [project.scripts]`)
* **Framework**: [Typer](https://typer.tiangolo.com/) + [Rich](https://rich.readthedocs.io/)

```
packages/cli/src/contextunity/cli/
├── __init__.py              # __version__ only
├── main.py                  # Typer app + all commands
│   ├── app                  # Root Typer app
│   ├── local_app            # contextunity local ... sub-app
│   ├── up()                 # Reads cli.yaml → resolves target → delegates
│   ├── local_up_command     # Calls LocalSupervisor.run_forever()
│   ├── local_brain_export   # Export SQLite → Portable Archive v1
│   ├── local_brain_validate # Validate archive before import
│   ├── local_create_view_admin  # Django createsuperuser
│   ├── status()             # Redis service discovery
│   └── version()            # Print __version__
├── local_supervisor.py      # LocalSupervisor class
│   ├── start_grpc_servers() # Brain + Router + Worker (async)
│   ├── start_view_service() # Django subprocess on :8300
│   └── shutdown()           # Graceful: terminate + stop(grace=3)
└── commands/
    └── config.py            # config init / config show
        ├── config_init()    # Creates YAML skeleton in ~/.contextunity
        └── config_show()    # Prints resolved paths + found configs
```

---

## Related documentation

- [Operator authentication](../reference/operator-auth.md) — credentials file, local/remote login, Forge bootstrap
- [CLI package README](../../packages/cli/README.md)

All three service factories follow the same naming pattern: `<package>.local` with a `create_local_<service>()` function.

| Service | Import path | Function |
|---------|-------------|----------|
| Brain   | `contextunity.brain.service.local` | `create_local_brain()` |
| Router  | `contextunity.router.service.local` | `create_local_router()` |
| Worker  | `contextunity.worker.local` | `create_local_worker()` |

---

## Command Architecture & Flows

### 1. Execution Flow for `contextunity up`

```
User runs: contextunity up
  ↓
main_callback(--config-dir) → sets CU_CONFIG_DIR env
  ↓
up() → reads contextunity.yml via load_service_config("contextunity", fallback_dirs=CLI_DIRS)
  ↓ target == "local"
local_up_command() → asyncio.run(LocalSupervisor().run_forever())
  ↓
LocalSupervisor:
  1. create_local_brain()  → SQLite-backed gRPC Brain (port 50051)
  2. create_local_router() → LangGraph-backed gRPC Router (port 50052)
  3. create_local_worker() → Huey-backed gRPC Worker (port 50053)
  4. subprocess: ContextForge HTTP on :8300 (`CU_FORGE_BOOTSTRAP_BEARER` from CLI)
  5. optional subprocess: ContextForge MCP HTTP on :8301 when `forge.mcp_enabled`
  6. await SIGINT/SIGTERM → graceful shutdown
```

### 2. Execution Flow for `contextunity local brain-export`

```
User runs: contextunity local brain-export -t my-tenant
  ↓
local_brain_export(output, tenant, db_path)
  ↓
SqliteBrainStore(db_path) → opens SQLite file
  ↓
BrainPortableArchiveWriter(output_dir).export(store, tenant_ids)
  ↓
Writes: manifest.json + records.jsonl + embeddings.jsonl
  ↓
Prints summary: tenants, record counts per type
```

### 3. Execution Flow for `contextunity local brain-validate`

```
User runs: contextunity local brain-validate ./brain-export-v1
  ↓
BrainPortableArchiveReader(archive_path).validate()
  ↓ errors?
  ├── errors → prints list, exit(1)
  └── clean  → prints manifest summary
```

---

## Dependencies & Imports Rule

### Lazy Import Rule
To keep CLI commands responsive and avoid dependency bloat or load failures when specific services aren't installed, **all heavy imports (`brain`, `router`, `worker`, `view`) MUST be imported lazily inside specific command handlers**. Top-level imports in CLI command definition files are strictly restricted to lightweight frameworks (like `typer` and `rich`) and core settings.

```python
# ✅ Correct: lazy imports inside command functions
@app.command()
def brain_export():
    from contextunity.brain.storage.portable import BrainPortableArchiveWriter

# ❌ Wrong: top-level imports of heavy dependencies
from contextunity.brain.storage.portable import BrainPortableArchiveWriter  # at module level
```

| Dependency | Usage |
|-----------|-------|
| `contextunity.core.config` | Read YAML configs, `get_env()` |
| `contextunity.core.exceptions` | `ConfigurationError` |
| `contextunity.core.discovery` | `discover_services()` for `status` |
| `contextunity.brain.storage.portable` | Archive writer/reader for `brain-export`/`brain-validate` |
| `contextunity.brain.storage.sqlite` | `SqliteBrainStore` for local DB |
| `contextunity.brain.service.local` | `create_local_brain()` factory |
| `contextunity.router.service.local` | `create_local_router()` factory |
| `contextunity.worker.local` | `create_local_worker()` factory |

---

## Always-On CLI Invariants

1. **No Business Logic in CLI**: CLI commands must act only as thin orchestration wrappers. Do not embed domain business logic here.
2. **Lazy Import Pattern**: As documented above, keep the CLI boot path fast and lightweight.
3. **No Direct Database Queries**: Never execute raw SQL queries from the CLI. Always delegate to the appropriate storage abstractions (`SqliteBrainStore` or `BrainPortableArchiveWriter`).
4. **Configuration Safety**: All settings and paths must go through `contextunity.core.config`. No bare `os.getenv()`.
5. **CLI Size Constraints**: Command definition modules (e.g. `main.py`) must remain under 400 lines. If a command handler grows, delegate to CLI subcommands in `commands/`.
6. **Fail-Closed Target Resolution**: Unresolved targets (such as unregistered `stack:*` patterns) must crash explicitly. Never silently fall back to defaults.
7. **Blueprint Config Key Priority**: Always check `cli.default_target` in `contextunity.yml` rather than `cli.default_up_target` to determine execution behavior.


# ==========================================================================
# FILE: docs/architecture/code-quality.md
# ==========================================================================

# ContextUnity Code Quality, Static Typing, and Validation Invariants

This document establishes the canonical standards for Python static typing, linting, and Pydantic model configuration within the ContextUnity monorepo.

---

## 1. Static Typing Guidelines

To maintain runtime predictability and clean compile-time validation:
- **Zero `Any`**: The `Any` type is strictly forbidden across service, package, and module boundaries. Always replace `Any` with specific types, union types, `TypedDict`, generics (`TypeVar`), or `Protocol`.
- **Strong SDK Returns**: All client SDK methods (e.g., `BrainClient`, `RouterClient`) must return strongly-typed models or `TypedDict` objects. Never return generic dictionaries or `dict[str, Any]`.
- **Type Narrowing**: Rely on pattern matching, `isinstance` checks, L2 `TypeGuard`s (`is_json_dict`), or **`contextunity.core.narrowing`** for bare `object` at service boundaries. For L3 `ContextUnit.payload` keys use `contextunity.core.sdk.payload.get_*`. See [type-boundaries.md §4.5](type-boundaries.md).

---

## 2. Scale & Modularization

To keep the codebase maintainable and prevent monolithic file growth:
- **400-Line Limit**: No code file may exceed **400 lines**. If it grows past this limit, split it immediately into logical modules or sub-packages.
- **No Generic Helpers**: Avoid creating generic `helpers.py` or `utils.py` files. Group utility functions by specific domain (e.g., `cortex/steps/`, `modules/providers/`).

---

## 3. Pydantic Model Hardening

All Pydantic models defined or modified within ContextUnity must conform to these constraints:

| Constraint | Pattern / Option | Purpose |
|------------|------------------|---------|
| **Immutability** | `frozen=True` | Enforce read-only configurations, settings, and payload models to prevent side effects. |
| **Strict Parsing** | `model_config = {"extra": "forbid"}` | Forbid unknown fields to catch typos and malformed payloads at the boundaries. |
| **Enum Safety** | `Literal["value1", "value2"]` | Prefer literal types over raw string declarations for discrete state sets. |
| **Bounded Numerics** | `Field(ge=x, le=y)` | Always constrain numerical inputs (timeouts, counts, sizes) to prevent resource exhaustion. |
| **Directory Traversal** | `Field(pattern=r"^[a-zA-Z0-9_-]+$")` | Use regex pattern validation for user-supplied identifiers or filenames. |

---

## 4. Tooling & Conformance Checks

- **Linter**: Python code must format and lint cleanly under `ruff` with standard configurations.
- **Type boundaries**: Follow [type-boundaries.md](type-boundaries.md) and the **`contract-boundaries`** skill (design) → **`type-validation`** skill (toolchain). Tier checklists: [services/router/AGENTS.md](../../services/router/AGENTS.md), [packages/core/AGENTS.md](../../packages/core/AGENTS.md), and each `services/*/AGENTS.md` / `extensions/*/AGENTS.md`. Public summary: [website Code Quality & Types](https://cu.core.dev/development/code-quality/) (`website/src/content/docs/development/code-quality.md`).
- **Imports Boundary Test**: Global package import boundaries are automatically validated by conformance checks. Run `pytest tests/test_architecture_conformance.py` to ensure no service imports extensions or crosses boundary seams.


# ==========================================================================
# FILE: docs/architecture/commerce-platform.md
# ==========================================================================

# Commerce Platform Architecture (PIM)

ContextCommerce is the Product Information Management (PIM) system that ingests, normalizes, and enriches dealer inventory feeds for the storefronts.

## Directory Layout

```
extensions/commerce/
├── src/
│   ├── harvester/           # Multi-supplier ingestion
│   │   ├── management/commands/  # Django management commands
│   │   ├── transformers/    # Supplier-specific data transforms
│   │   └── models.py        # Dealer, DealerProduct models
│   ├── catalogue/           # Oscar product catalog
│   ├── config/              # Django settings
│   └── taxonomy/            # Category management
└── manage.py                # Django entry point
```

---

## Agent Squad Roles

The PIM system coordinates actions across 5 specialized AI agent personas working in concert:

### 1. Overlord (Dispatcher)
* **Role**: Orchestrates the main dashboard flow and user conversational interface.
* **Responsibilities**: Interprets chat inputs and dispatches actions like manual supplier crawls, triggering matching pipelines, or fetching metrics.

### 2. Matcher (The Linker)
* **Role**: Connects raw supplier inventory products to the canonical product database.
* **Responsibilities**: Evaluates name similarity, SKU mappings, and attribute overlaps. If confidence is below 95%, the product is placed in `UnmatchedQueue` for manual human resolution.

### 3. Lexicon (Researcher)
* **Role**: Content generation for marketing, specifications, and wiki databases.
* **Responsibilities**: Conducts search queries using the Perplexity engine to fill Wagtail CMS pages with rich product stories. Creates drafts to prevent publishing unreviewed data.

### 4. Mutator (Real-Time Editor)
* **Role**: Assists administrators inside the product editor UI.
* **Responsibilities**: Proposes real-time field modifications based on user inputs or automated suggestions.

### 5. Gardener (Ontologist)
* **Role**: Synchronizes taxonomies and product features with the central ContextBrain Knowledge Graph.
* **Responsibilities**: Enforces graph relationships (e.g. `Product -> USES -> Material`) to enable semantic search on storefronts.

---
## Development Guidelines

* **No Nuxt Code**: ContextCommerce agents only touch Django code/templates. Frontend presentation in Vue/Nuxt belongs entirely in the separate storefront packages.
* **Audit Logging**: Use Wagtail Revisions or django-reversion to preserve a historical log of every manual or automated product mutation.
* **HTMX Safety**: Utilize `hx-swap-oob="true"` to perform out-of-band updates on form fields during AI-suggested modifications.
* **Tenant Isolation**: Strictly partition all harvester, matcher, and product records using `tenant_id` fields to prevent multi-tenant cross-contamination.

---

## Manifest-Driven Integration Graph Mapping

All AI execution runs in ContextCommerce are governed by the router's LangGraph templates. These graphs must reside in `contextunity.project.yaml` manifests.

| Graph (Template) | Target Persona | Function / Actions |
|------------------|----------------|--------------------|
| `gardener` | Gardener (Ontologist) | Synchronizes categories and products to ContextBrain `ltree` nodes. |
| `enricher` | Lexicon (Researcher) | Crawls Perplexity and writes specifications / markdown drafts to Wagtail CMS. |
| `product_writer` | Lexicon / Mutator | Logic-agnostic API wrapper executing `generate-descriptions`. |
| `rlm_bulk_matcher`| Matcher (The Linker) | Normalizes supplier lists, executing trigram matching & SKU clustering. |

---

## Federated Tool Pattern

Rather than providing direct database access (PostgreSQL/Redis credentials) to the remote Router, ContextCommerce exposes local PIM functions using the `FederatedToolkit` SDK.

### Allowed PIM Actions
Only the following toolkit classes are allowed to be declared as federated entry points:
* `PIMCatalogToolkit`: Fetch/mutate Django products (`Product`, `StockRecord`).
* `PIMWikiToolkit`: Fetch/update Wagtail wiki page structures.
* `PIMHarvesterToolkit`: Trigger or fetch metrics from a crawler job.

### TDD Validation Requirement
All new federated tools MUST have corresponding unit tests inside `tests/unit/test_tool_*.py` using django test client or mock streams before deployment.

---

## Configuration Settings

ContextCommerce is configured using the following environment variables (mapped through Django Settings in `config/settings.py`):

| Environment Variable | Default Value | Description |
|----------------------|---------------|-------------|
| `DATABASE_URL` | `postgresql://postgres:postgres@localhost:5432/contextcommerce` | PIM PostgreSQL database connection string. |
| `REDIS_URL` | `redis://localhost:6379/3` | Cache and session storage for the PIM platform. |
| `CU_ROUTER_GRPC_URL` | `localhost:50050` | Client target for gRPC dispatching to the Router service. |
| `PERPLEXITY_API_KEY` | — | Token for external RAG validation queries. |

---

## Golden Paths & Runbooks

### Adding a New Federated Tool
1. Create a toolkit file under `src/catalogue/toolkits/` (or update an existing one).
2. Subclass `FederatedToolkit` from `contextunity.core.sdk.toolkit`.
3. Add an async method decorated with `@tool`:
   ```python
   from contextunity.core.sdk.toolkit import FederatedToolkit, tool

   class PIMCatalogToolkit(FederatedToolkit):
       @tool(timeout=30)
       async def get_product_details(self, sku: str) -> dict:
           # Read local Django model within thread-safe database sync wrapper
           product = await sync_to_async(Product.objects.get)(upc=sku)
           return {"title": product.title, "description": product.description}
   ```
4. Register the new toolkit class in Django settings `CU_FEDERATED_TOOLKITS`.
5. Map the tool capability in the remote template YAML on the Router service.

### Updating a Graph Manifest Safely
1. Open `contextunity.project.yaml` in the project root.
2. Locate the `graphs` or `router` configuration section.
3. Append or update the template name:
   ```yaml
   router:
     graphs:
       - name: enricher
         version: "1.2"
         overrides:
           model: vertex/gemini-2.5-flash
   ```
4. Run validation checks to ensure yaml formatting and properties are valid.

### Adding a Matcher Flow Step
1. Define the step logic under `src/harvester/transformers/matching.py` (e.g. `trigram_match_step`).
2. Add corresponding state definitions and results typing.
3. Update the matching runner pipeline (used by the Temporal background worker) to execute the new step sequentially.
4. Add unit test assertions ensuring unmatched products route to the human curation queue (`UnmatchedQueue`) when thresholds are missed.


# ==========================================================================
# FILE: docs/architecture/contextunit-protocol.md
# ==========================================================================

# ContextUnit Protocol (THE GOLDEN RULE)

This document defines the ContextUnit protocol, which governs all structured payloads and messages transmitted between ContextUnity services.

## The Protocol Invariant
ALL gRPC interactions MUST use the Pydantic `ContextUnit` model.
**NEVER** construct `context_unit_pb2.ContextUnit` directly in production code.

Only two narrow exceptions are recognized:
1. Low-level serialization tests that verify protobuf compilation itself.
2. `ContextUnit.to_protobuf()` method itself (the implementation).

```python
# ❌ INCORRECT (Strictly Forbidden)
unit = context_unit_pb2.ContextUnit()
unit.payload.update({"key": "value"})

# ✅ CORRECT
from contextunity.core import ContextUnit, context_unit_pb2

unit = ContextUnit(
    payload={"key": "value"},
    provenance=["service:action"],  # Provenance is REQUIRED
)
# Convert to protobuf just before sending
pb = unit.to_protobuf(context_unit_pb2)
```

---

## Provenance Requirements
Every `ContextUnit` MUST have a `provenance` list. This is the "trace bullet" that tracks the unit's journey through the system.
- **Format**: `["service:layer:action"]` (e.g., `["router:dispatcher:search_tool"]`)
- **Inheritance**: When responding to a request, extend the parent's provenance if relevant.
- **Conformance**: `tests/test_contextunit_conformance.py` enforces provenance on ALL constructors.

---

## Golden Paths for Schema Mutations

### Adding a ContextUnit Field
1. Add field to `ContextUnit` Pydantic model in `sdk/context_unit.py`.
2. Update `context_unit.proto` if it needs to be serialized over gRPC.
3. Run `uv run scripts/build_protos.py`.
4. Add tests to verify round-trip serialization.

### Adding a gRPC Method
1. Update proto file (`protos/brain.proto`, etc.).
2. Run `uv run scripts/build_protos.py`.
3. **Notify downstream services** — they must implement the new method.


# ==========================================================================
# FILE: docs/architecture/core-contracts.md
# ==========================================================================

# ContextCore (The Kernel) Core Contracts

This document describes the design, directory layout, and contract invariants of the ContextCore (kernel) package.

## Role & Layout
ContextCore provides the unified types, config validation, exception mapping, security intercepts, and public gRPC stubs shared across all service layers.

```
packages/core/src/contextunity/core/
├── manifest/                    # Declarative Layer (project manifests)
│   ├── models.py                # ContextUnityProject Pydantic models
│   ├── router.py                # RouterNode, RouterEdge, GraphConfig models
│   ├── generators.py            # ArtifactGenerator (manifest -> bundles)
│   └── helpers.py               # parse_tool_ref and other utilities
│
├── sdk/                         # Runtime Layer (SDK client + bootstrap)
│   ├── bootstrap/               # Project bootstrap logic
│   │   ├── api.py               # bootstrap_standalone(), bootstrap_django()
│   │   ├── client.py            # Client factory
│   │   ├── helpers.py           # Bootstrap helpers
│   │   ├── loop.py              # Event loop management
│   │   └── manifest.py          # Manifest-driven bootstrap
│   ├── clients/                 # Service clients
│   │   ├── brain/               # BrainClient (base, knowledge, memory, traces)
│   │   ├── router/              # RouterClient (sync, async, base)
│   │   ├── shield.py            # ShieldClient
│   │   └── worker.py            # WorkerClient
│   ├── streaming/               # BiDi streaming
│   │   ├── bidi.py              # ToolExecutorStream transport
│   │   └── heartbeat.py         # Stream heartbeat
│   ├── config.py                # ProjectBootstrapConfig (validated env)
│   ├── identity.py              # get_project_id(), get_tenant_id()
│   ├── contextunit.py           # ContextUnit (Pydantic model)
│   ├── models.py                # SecurityScopes, UnitMetrics, CotStep, SearchResult
│   ├── prompt_integrity.py      # Prompt versioning + OSS HMAC signing
│   ├── toolkit.py               # FederatedToolkit base class
│   └── tools.py                 # @federated_tool decorator
│
├── authz/                       # Unified Authorization Engine
│   ├── engine.py                # authorize(), AuthzDecision, VerifiedAuthContext
│   ├── access_manager.py        # AccessManager
│   └── context.py               # AuthContext
│
├── security/                    # Security Infrastructure
│   └── interceptors.py          # ServicePermissionInterceptor (base)
│
├── permissions/                 # Permission Registry
│   ├── constants.py             # Permissions class, NAMESPACE_PROFILES
│   ├── inheritance.py           # PERMISSION_INHERITANCE, expand_permissions
│   ├── access.py                # has_tool_access, has_graph_access, etc.
│   ├── policy.py                # Permission policies
│   └── validation.py            # Permission validation
│
├── token_utils/                 # Token utilities package
│   ├── serialization.py         # serialize_token, parse_token_string
│   ├── grpc.py                  # gRPC metadata extraction
│   ├── http.py                  # HTTP header extraction
│   └── public_key.py            # Public key utility
│
├── tokens.py                    # ContextToken, TokenBuilder
├── signing.py                   # SigningBackend, HmacBackend, SessionTokenBackend
├── ed25519.py                   # Ed25519Backend
├── config.py                    # SharedConfig, SharedSecurityConfig
├── logging.py                   # setup_logging, get_contextunit_logger
├── exceptions.py                # ContextUnityError hierarchy, ErrorRegistry
├── discovery.py                 # Redis-based service registration
├── grpc_utils.py                # Channel creation, TLS
├── interfaces.py                # BaseTransformer ABCs
│
├── cli/                         # CLI tools
│   ├── main.py                  # CLI entrypoint
│   ├── mint.py                  # Key generation CLI
│   └── validate.py              # Manifest validation CLI
│
├── *_pb2.py                     # Generated: gRPC stubs (7 protos)
└── *_pb2_grpc.py                # Generated: gRPC stubs
```

---

## Core Service Architecture Pattern
Every ContextUnity project MUST follow this integration pattern:

```
┌─────────────────────────────────────────┐
│           YOUR PROJECT                  │
│  (Temporal Worker + UI/Bot)             │
└─────────────────────────────────────────┘
              │           │
              ▼           ▼
┌──────────────────┐  ┌──────────────────┐
│  CONTEXT ROUTER  │  │    TEMPORAL      │
│  (LLM Logic)     │  │  (Orchestration) │
│  - Graphs        │  │  - Schedules     │
│  - Agents        │  │  - History       │
└──────────────────┘  └──────────────────┘
              │
              ▼
┌─────────────────────────────────────────┐
│           CONTEXT BRAIN                 │
│  (Data Storage)                         │
│  - PostgreSQL + pgvector                │
│  - Modular schema per project           │
└─────────────────────────────────────────┘
```
1. **Router** = All LLM/AI logic (graphs, agents, prompts)
2. **Brain** = All data storage (vectors, facts, posts)
3. **Temporal** = All workflow orchestration (not manual scheduling)
4. **Your Project** = Activities, UI, and project-specific config

---

## Type & Contract Boundaries

Canonical L0–L4 layering (`WireValue` → `JsonValue` → `ContextUnitPayload` → Pydantic),
honest guards, SDK inheritance rules, and the lessons log from the core typing sweep:

→ **[type-boundaries.md](type-boundaries.md)**

Agents **must** read that doc and follow `.agents/skills/contract-boundaries/SKILL.md`
before any typing, payload, or boundary change.

---

## Exception Hierarchy (`contextcore.exceptions`)
ContextCore acts as the single source of truth for all ContextUnity exceptions.

### Key exports
```python
from contextunity.core.exceptions import (
    ContextUnityError,      # Base for ALL service errors
    SecurityError,          # Auth/token failures → PERMISSION_DENIED
    StorageError,           # DB errors → UNAVAILABLE
    ModelError,             # LLM failures → INTERNAL
    grpc_error_handler,     # Decorator for unary gRPC methods
    grpc_stream_error_handler,  # Decorator for streaming gRPC methods
    error_registry,         # Code → exception class mapping
    register_error,         # Decorator for custom errors
)
```

### Service Pattern
Services define ONLY their local base class (no local re-exports):
```python
# In cu/brain/core/exceptions.py (entire file):
from contextunity.core.exceptions import ContextUnityError
class ContextbrainError(ContextUnityError): pass

# All shared exceptions import from contextunity.core directly:
from contextunity.core.exceptions import StorageError, grpc_error_handler
```

### gRPC Handler Usage
```python
from contextunity.core.exceptions import grpc_error_handler

class BrainService:
    @grpc_error_handler  # Auto-maps exceptions to gRPC status codes
    async def Search(self, request, context):
        ...
```

---

## Configuration Enums Constraints (`use_enum_values=True`)
Because `SharedConfig` uses `use_enum_values = True`, accessing Enum-typed fields (like `log_level`) will **always return a raw `str`**, not an Enum instance.
```python
# ❌ FORBIDDEN: Will raise AttributeError ("str has no attribute value")
self.log_level = shared_config.log_level.value

# ✅ REQUIRED: Direct assignment
self.log_level = shared_config.log_level
```

---

## Native LLM SDKs
**Never use `langchain-openai` (or similar heavy wrappers) inside LLM provider implementations.**
Service providers MUST use the native `openai` / `langfuse.openai` SDK directly to avoid dependency conflicts, simplify Pydantic V2 upgrades, and maintain zero-overhead HTTP communication.
- ALWAYS use `_openai_compat.build_native_openai_messages(request)` to parse `ContextUnit`.

---

## Proto Import Fixes
When running `grpc_tools.protoc`, you MUST fix the generated relative imports in python files:
```bash
sed -i 's/^import \([a-z_]*\)_pb2 as/from . import \1_pb2 as/' src/contextunity.core/*_pb2_grpc.py
```


# ==========================================================================
# FILE: docs/architecture/debug_observability_baseline.md
# ==========================================================================

# Debug Observability Baseline

All future implementation phases must preserve this debug observability baseline to ensure system-wide traceability.

## Core Concepts

1. **UniversalDebugBus:**
   - The centralized pub/sub system for routing structured traces, logs, and diagnostic events across the ecosystem.
2. **DLQ-0 (Dead Letter Queue Zero):**
   - Append-only replay storage for typed diagnostic events that cannot yet be delivered to UniversalDebugBus/Event Journal. Must never mask the original caller error.
   - Phase 2 Router writes memory-injection failures and post-node BrainSynapse write failures to DLQ-0 with ids, hashes, tenant/run/node metadata, and fault class only.
3. **Typed Error Metadata:**
   - All errors must inherit from `ContextUnityError` and attach strict, typed metadata (e.g., `tenant_id`, `request_id`, `resource_id`).
4. **Event Journal:**
   - Append-only log of critical state transitions (e.g., Token issuance, workflow completion).
5. **No-Change States:**
   - Systems must gracefully log when an operation is idempotent and skipped.
6. **Recovery States:**
   - Logs must emit distinct events when falling back to a secondary path or recovering from a transient failure.
7. **Fault Attribution:**
   - Every exception must clearly attribute fault through the shared taxonomy: `agent_fault`, `infra_fault`, `upstream_fault`, `policy_fault`, or `reference_fault`. Only `agent_fault` may automatically degrade learned Q-values.


# ==========================================================================
# FILE: docs/architecture/forge-service.md
# ==========================================================================

# ContextForge Service Architecture

ContextForge consolidates operator observability (**Forge Mode**) and developer tooling (**Lab Mode**) in one Starlette-based service. It replaces the former `services/view` (Django ContextView) and `services/workshop` (ContextWorkshop).

---

## Processes and ports

| Process | Command | Port | Role |
|---------|---------|------|------|
| HTTP dashboards | `python -m contextunity.forge` | **8300** | Starlette + GridViewSpec pages |
| MCP server | `python -m contextunity.forge mcp` | **8301** | Unified FastMCP (observability + Lab tools) |

Brain admin reads use **Brain gRPC** on `CU_BRAIN_GRPC_URL` (default `localhost:50051`) via `BrainAdminClient` — Forge does not host its own Admin gRPC servicer.

---

## Directory layout

```text
services/forge/src/contextunity/forge/
├── __main__.py              # HTTP / MCP / CLI dispatch
├── app.py                   # Starlette ASGI app
├── config.py                # ForgeConfig
├── auth/                    # Operator bearer, HTTP login, MCP gate
│   ├── operator_bearer.py
│   ├── middleware.py
│   ├── bootstrap.py
│   ├── login.py
│   └── mcp.py
├── dashboard/               # Forge Mode — observability UI
│   ├── routes.py            # HTTP routes
│   ├── host.py              # StarletteGridViewHost + SqlitePrefs
│   ├── pages/               # page_data → GridViewSpec builders
│   ├── render.py
│   └── prefs.py
├── cli/                     # contextunity-forge status|traces|memory|events
├── data/
│   └── brain_admin_client.py
├── lab/                     # Lab Mode (former workshop)
│   ├── compiler/            # Scaffolding YAML parser + codegen
│   ├── mcp/tools/           # docs, ingestion, devtools
│   └── cli.py
├── mcp/
│   ├── server.py            # FastMCP entry
│   └── tools/observability.py
└── store/
    └── agents.py            # Agent config SQLite
```

---

## Forge Mode (dashboards)

- **UI stack:** Starlette + Jinja2 + **grid-view-spec** (`GridViewSpec` → `StarletteGridViewHost`).
- **Data:** Brain Admin RPCs only (`admin:read` bearer) — no direct Postgres / no `brain_db`.
- **Routes:** index, agents, traces, events, memory, chart JSON — see `dashboard/routes.py` and route-parity tests.
- **Special pages:** `trace_detail` and `agent_hierarchy` use `template` block escape hatch until upstream `timeline` / `tree` blocks land in grid-view-spec.

---

## Lab Mode (developer tooling)

| Area | Purpose |
|------|---------|
| `lab/compiler/` | Parse scaffolding YAML, generate Python/YAML artifacts |
| `lab/mcp/tools/docs.py` | Search/read internal docs (`_doc` tenant) |
| `lab/mcp/tools/ingestion.py` | Doc refresh / cleanup (attenuated write token) |
| `lab/mcp/tools/devtools.py` | `run_ruff`, `run_tests` (stdio-only or `admin:write` over HTTP) |

Lab doc index uses Brain tenant **`_doc`** (`ForgeConfig.brain_tenant`).

---

## Authentication

Forge **never** calls `mint_service_token`. Operators authenticate via CLI:

```bash
contextunity local auth login
contextunity local up    # exports CU_FORGE_BOOTSTRAP_BEARER to Forge
```

Forge forwards the operator bearer to Brain Admin gRPC and MCP HTTP. See [operator-auth.md](../reference/operator-auth.md) and [forge-provisioning.md](../runbooks/forge-provisioning.md).

---

## MCP tool tiers

| Tier | Examples | HTTP default |
|------|----------|--------------|
| read | `search_traces`, `get_analytics_summary`, `list_tenants`, Lab doc search | allowed with `admin:read` |
| action | `run_ruff`, `run_tests`, `refresh_docs` | denied unless `admin:write` |

HTTP MCP requires bearer auth and binds `127.0.0.1` unless `FORGE_MCP_INSECURE=1`.

---

## Configuration

| Variable | Description |
|----------|-------------|
| `CU_FORGE_BOOTSTRAP_BEARER` | Operator token for Brain + dashboard |
| `CU_BRAIN_GRPC_URL` | Brain endpoint |
| `CU_PROJECT_SECRET` + `CU_LOCAL_MODE=1` | Local HMAC verification only (not minting) |
| `FORGE_HTTP_HOST` | Default `127.0.0.1`; use `0.0.0.0` in containers with `FORGE_SESSION_SECRET` |
| `FORGE_SESSION_SECRET` | Starlette session cookie signing (required for non-loopback HTTP) |
| `MCP_PORT` | MCP HTTP port (default 8301) |
| `FORGE_DATA_DIR` | SQLite agent store + grid column prefs |

---

## Golden paths

### Add a dashboard page

1. Add data builder in `dashboard/pages/builders.py` (Brain Admin RPC via `BrainAdminClient`).
2. Add `GridViewSpec` in `dashboard/pages/specs.py`.
3. Register route in `dashboard/routes.py`.
4. Extend route-parity tests in `tests/test_dashboard_route_parity.py`.

### Add an MCP observability tool

1. Implement in `mcp/tools/observability.py` (one Brain Admin RPC per tool).
2. Register in `mcp/server.py`.
3. Add smoke test in `tests/test_forge_mcp_observability_tools.py`.

### Add a Lab MCP tool

1. Add function under `lab/mcp/tools/`.
2. Register from `mcp/server.py` with correct tier (`read` vs `action`).

---

## Related docs

- [services/forge/AGENTS.md](../../services/forge/AGENTS.md)
- [services/forge/README.md](../../services/forge/README.md)
- [Consolidation plan (complete)](../../../planner/plans/done/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)
- [Admin tooling plan (complete)](../../../planner/plans/done/forge/H-forge-dashboard-admin-tooling-unification-brain-admin-mcp-cli-auth.md)


# ==========================================================================
# FILE: docs/architecture/global_hardening_decisions.md
# ==========================================================================

# Global Hardening Decisions Register

This register records the irreversible security and architectural hardening decisions that bind all phases.

## 1. Token as Single Point of Truth (SPOT)
- **Constraint:** All authentication and authorization MUST flow through the `ContextToken`.
- **Affected:** Shield, Router, Brain, Worker.

## 2. No Autonomous Production Writes
- **Constraint:** AI Agents cannot write to production DBs without explicit CI/human gates.

## 3. Strict Project Boundary
- **Constraint:** Domain logic (`projects/`) MUST NOT leak into the platform (`packages/`, `services/`).

## 4. Universal gRPC Stream Errors
- **Constraint:** All stream errors must be wrapped by the centralized `grpc_error_handler` using `PlatformServiceError`.

## 5. Ed25519 Token Signatures
- **Constraint:** Enterprise deployments must use Ed25519 keypairs via Shield. `HmacBackend` is restricted to open-source or local dev.

## 6. Storage Backend Immutability
- **Constraint:** Object storage paths (S3/R2) must treat objects as immutable. Versioning is handled at the DB layer.

## 7. ContextUnit Provenance
- **Constraint:** Every executed `ContextUnit` must carry an unforgeable cryptographic trace of the originating tenant and workflow.

## 8. Dream Cycle Ownership
- **Constraint:** Autonomous background tasks (Dream Cycles) must execute under dedicated, scope-restricted service accounts, never user accounts.

## 9. LoRA Pipeline Deferral
- **Constraint:** The Teacher-Student LoRA distillation pipeline is deferred to Phase 10. No shadow implementations are allowed earlier.

## 10. Zero-Trust Egress
- **Constraint:** All outbound network calls by LLMs or agents must route through the ContextNet proxy.

## 11. DB Connection Pooling
- **Constraint:** All PostgreSQL connections must enforce TCP Keepalives and PgBouncer transaction pooling.

## 12. PII Data Masking
- **Constraint:** PII must be masked *before* leaving the ContextShield perimeter.


# ==========================================================================
# FILE: docs/architecture/legacy_to_canonical_bridge.md
# ==========================================================================

# Legacy-to-Canonical Codebase Bridge

**Status:** Verified
**Phase:** 0 (Preflight)
**Related Milestone:** 03 — Legacy-to-canonical codebase bridge exists
**Target:** Phase 1 (Breaking Storage Reset)

## Overview

This document maps the legacy terminology and service names—currently existing as hardcoded strings, database tables, and service directories in the ContextUnity codebase—to the canonical "Agentic Swarm Ecosystem" doctrine adopted in Phase 0.

Because Phase 1 will execute a **Breaking Storage Reset** and codebase realignment, this map serves as the single source of truth for tracking what needs to be renamed, dropped, or migrated. It prevents "ghost code" from surviving the transition and provides clear instructions for database migration scripts.

Public prose and documentation should avoid using the legacy names found in the left column, except when explicitly referring to the current, unmigrated implementation.

---

## 1. Mapped Vocabulary and Code Paths

The following table categorizes verified legacy entities currently active in the codebase and maps them to their target canonical definitions.

| Current path / term | Classification | Canonical target before CP-1 |
| --- | --- | --- |
| `contextunity/services/zero/` / ContextZero | **Done (2026-07-04)** — renamed `router/cortex/privacy/` → `router/cortex/shadower/`; internal imports, `pyproject.toml` `[privacy]` extra → `[shadower]`, Shield cross-references, and Griffe API docs updated | **RouterShadower** (`router/cortex/shadower/`) |
| `contextunity/services/view/` / ContextView | **Removed** — merged into `services/forge` (Forge Mode) | **ContextForge Forge Mode** |
| `contextunity/services/workshop/` / ContextWorkshop | **Removed** — merged into `services/forge` (Lab Mode) | **ContextForge Lab Mode + Forge shared** |
| `knowledge_nodes` | **Done (2026-07-04)** — CP-1a breaking preflight rename applied (Postgres + SQLite), verified against a live populated database | **BrainCell** / `cells` |
| `taxonomy_path` | **Done (2026-07-04)** — column rename applied by the same preflight | **`scope_path`** |
| `agent_experiences` | **Done (2026-07-04)** — CP-1a preflight rename applied | **BrainSynapse** / `synapses` |
| `blackboard_records` | **Done (2026-07-04)** — CP-1a preflight rename applied | **Blackboard** / `blackboard` |
| `knowledge_edges` | **Done (2026-07-04)** — CP-1a preflight rename applied | **CellEdges** / `cell_edges` |
| `knowledge_aliases` | **Done (2026-07-04)** — CP-1a preflight rename applied (not previously listed here) | **CellAliases** / `cell_aliases` |
| `agent_traces` | **Done (2026-07-04)** — CP-1a preflight rename applied; Event Journal v0 columns (`event_id`, `event_type`, `severity`, `status`, `payload`, `source_refs`) added in the same migration | **Event Journal** / `event_journal` |
| `HmacBackend`, `SessionTokenBackend`, `ServicePermissionInterceptor`, `shield.secrets`, `shield.signing`, `shield.firewall` | Existing Shield/security primitives | **ShieldVault / ShieldCipher / ShieldSigner / ShieldSentry** (during Phase 6 preflight) |

Done 2026-07-04: the `AdminGetKnowledgeNodes` gRPC/proto name was renamed to `AdminGetCells`; generated stubs and internal callers now use the canonical wire name.

---

## 2. Verified Implementation Paths

During the Phase 0 audit, the following critical code paths were identified as explicitly relying on the legacy nomenclature. These files will be the primary targets during Phase 1 refactoring and Alembic/Django database migrations.

### Data Storage & Tables (`knowledge_nodes`, `taxonomy_path`, `agent_traces`) — renamed 2026-07-04
* `contextunity/extensions/commerce/src/contextunity/commerce/harvester/migrations/0006_init_brain_schema.py` — historical Django migration; legacy names are expected here and are not renamed (migrations are frozen history)
* ~~`contextunity/services/router/src/contextunity/router/modules/providers/storage/postgres/store.py`~~ — **removed 2026-07-04**: this was a second, disconnected DDL schema duplicating Brain's canonical `cells` ownership, never reachable via `ComponentFactory` (no `sink: postgres` registration existed), zero test coverage
* ~~`contextunity/services/router/src/contextunity/router/modules/providers/storage/postgres/models.py`~~ — removed with the rest of that package
* ~~`services/view/.../brain_db/*`~~ — removed; Forge uses Brain Admin gRPC (`services/forge/data/brain_admin_client.py`)

### Services & Infrastructure (`ContextZero`, `ContextView`, `ContextWorkshop`)
* `contextunity/infrastructure/scripts/start_contextunity_services.sh`
* `contextunity/infrastructure/ansible/inventory/group_vars/all/vars.yml`
* `contextunity/infrastructure/pulumi/Pulumi.dev.yaml.example`
* `contextunity/services/forge/` (ContextForge — Forge Mode dashboards + Lab Mode + unified MCP)
* `contextunity/packages/core/src/contextunity/core/exceptions.py` (Error definitions referencing `Zero`)
* `contextunity/website/src/content/docs/zero.mdx` (Astro documentation)

---

## 3. Phase 1 Migration Implications

The findings listed above have direct implications for Phase 1 execution:

1. **Database Migrations (The Storage Reset) — done 2026-07-04:**
   * `services/brain/storage/postgres/schema.py` and `sqlite/schema.py` carry an idempotent preflight rename (`build_preflight_rename_sql()` / `apply_preflight_renames()`) that converts a pre-CP-1 database to canonical names on next startup; `services/brain/migrations/versions/0009_cp1_storage_reset.py` mirrors the same rename in the historical Alembic chain.
   * Data preservation: verified against a live populated Postgres database — data survives the rename, RLS stays enforced, and a migrated database is index/constraint-identical to a freshly created canonical one. This is a rename in place, not a drop/recreate.

2. **Codebase Structural Refactoring — done 2026-07-04:**
   * `services/view/` and `services/workshop/` are **merged into `services/forge/`** (complete). Ansible, CLI, and docs reference ContextForge.
   * The transitional `router/cortex/privacy/` module is renamed to `router/cortex/shadower/`, aligning with the RouterShadower canonical role. Internal imports, the `pyproject.toml` `[privacy]` → `[shadower]` extra, Shield's cross-service references, and the Griffe-generated API docs are all updated.

3. **Continuous Integration:**
   * The `AdminGetKnowledgeNodes` → `AdminGetCells` proto/RPC rename is complete; `packages/core/protos/brain.proto` and generated stubs were regenerated on 2026-07-04.


# ==========================================================================
# FILE: docs/architecture/manifest-v1alpha8-migration.md
# ==========================================================================

# Manifest v1alpha8 Migration

v1alpha8 freezes the **public** project-manifest contract around typed
`config.{domain}` blocks per service and an opaque `router.graph.*.runtime`
bag for template/executor-specific keys. It retires the legacy `pipeline.*`
alias and the top-level `router.policy` shape in favor of `router.config.policy`.

## Active schema

- `apiVersion: "contextunity/v1alpha8"` is the only accepted manifest version.
- v1alpha7 manifests are no longer accepted at normal manifest load/bootstrap.
- The v1alpha8 contract is owned by Core (`packages/core/src/contextunity/core/manifest/`).
- Active plan: `planner/plans/active/H-platform-manifest-v1alpha8-config-shape.md`.
- Block registry: `planner/roadmap/manifest-config-registry.md`.

## Manifest Changes (v1alpha7 → v1alpha8)

| v1alpha7 | v1alpha8 |
|----------|----------|
| `apiVersion: contextunity/v1alpha7` | `apiVersion: contextunity/v1alpha8` |
| `router.policy` | `router.config.policy` |
| `graph.config.pipeline.memory` | `router.graph.<id>.config.memory.inject` |
| `graph.config.pipeline.memory_depth` | `router.graph.<id>.config.memory.depth` |
| `graph.config.pipeline.auto_extract` | `router.graph.<id>.config.memory.auto_extract` |
| `graph.config.pipeline.synapse_lookup` | `router.graph.<id>.config.memory.synapse_lookup` |
| Mixed typed + opaque keys under `graph.config` | `graph.config` typed (`extra="forbid"`); opaque keys live under `graph.runtime` |
| Implicit per-service sections (`brain:`, `worker:`, `shield:`) without uniform shape | Typed `services.<name>.config` wrappers (`brain.config`, `worker.config`, `shield.config`) |

## Manifest shape (v1alpha8)

```yaml
apiVersion: contextunity/v1alpha8
project:
  id: nszu
  name: NSZU
services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
router:
  config:
    policy:
      models:
        llm:
          default: openai/gpt-5-mini
          secret_ref: CU_ROUTER_DEFAULT_MODEL_KEY
    memory:
      inject: false
      auto_extract:
        enabled: false
  graph:
    analytics:
      nodes: [...]
      edges: [...]
      config:
        max_retries: 2
      runtime:           # opaque template/executor bag — not a public config domain
        legacy_keys: ...
```

Notes:

- `router.config.policy` is required (was `router.policy`).
- `router.config.memory` is the public v1alpha8 memory domain.
  `pipeline.*` is internal compiler/template cleanup only and **never** belongs
  in a project manifest.
- `router.graph.<id>.config.memory` provides per-graph overrides for
  `inject` / `depth` / `synapse_*` / `auto_extract`.
- `router.graph.<id>.runtime` is an opaque bag for template/executor-specific
  keys; it is not a stable public config domain.
- Registration bundles remain the only place where v1alpha7-derived
  `project_id` + `allowed_tenants` state lives at runtime (Redis key
  `router:registrations:{project_id}`).

## Tenant scope and registration

- `project.allowed_tenants` resolution (`resolve_project_allowed_tenants`):
  1. Non-empty `allowed_tenants` → use as-is
  2. Else → `[project.id]`
- For single-tenant projects, omit `allowed_tenants` and the SDK resolves it
  to `[project.id]`.
- For multi-tenant projects, declare `allowed_tenants` explicitly.
- RegisterManifest rejects root-level `bundle.tools[]`; federated tools come
  from per-graph `federated:*` bindings.

## Runtime key material

- OSS bootstrap and prompt-integrity verification use `CU_PROJECT_SECRET`.
- Shield-enabled projects publish canonical prompts to Shield; Router fetches
  them at execution time and verifies `prompt_version`.
- LLM provider keys come from provider env/config or Shield secrets.
- Ed25519 session token verification fetches public keys from Shield.
- Router/auth key material comes from env or Shield.

## Migration rule

No public v1alpha7 compatibility loader and no CLI migration command.

- Runtime/bootstrap accepts only `apiVersion: contextunity/v1alpha8`.
- v1alpha7 manifests are migrated manually in-repo because the active set is
  small (see "Active workspace status" below).
- `pipeline` is not accepted in public project manifests.
- If the compiler needs a short-lived internal alias while templates are
  cleaned up, that alias is internal-only and must not make v1alpha7 project
  manifests valid.

## Active workspace status

- `extensions/commerce/contextunity.project.yaml`: v1alpha8.
- `extensions/rag/contextunity.project.yaml`: v1alpha8.
- `packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml`:
  v1alpha8 (golden example).
- Legacy v1alpha7 manifests still in flight (manual migration):
  - `projects/nszu/contextunity.project.yaml`
  - `projects/traverse/contextunity.project.yaml`
  - `projects/pinkpony/contextunity.project.yaml`
- `projects/tagrai` and `projects/contextpm` are legacy/inactive and are not
  part of the active migration set.

## Stage Redeploy

For NSZU stage, `projects/nszu/deploy/ansible/deploy.sh deploy` runs local
tests, syncs code, and restarts `contextmed`/`contextmed-huey`. It does not
purge Router Redis or run Shield registration automatically.

Required before app redeploy:

- Router/core deployed with v1alpha8-capable code.
- `CU_PROJECT_SECRET` present in the app env.
- Shield project already provisioned if using Shield session tokens/secrets.
- `services.shield.enabled: true` present in the manifest when prompts are
  Shield-backed.
- Project manifests on `apiVersion: contextunity/v1alpha8`.

No manual Redis purge is required for normal redeploy. On app restart, SDK
bootstrap sends the current manifest hash; if the Router has an older hash, it
runs full RegisterManifest and writes `router:registrations:{project_id}`,
and `:hash` atomically. ToolExecutorStream authentication uses the project
gRPC token plus `ready {project_id, tools}` validation.

Run `deploy.sh shield_register_project` only when project Shield permissions
or Shield-side project provisioning changed. This manifest migration does
not change NSZU Shield permissions.

# ==========================================================================
# FILE: docs/architecture/namespace-rules.md
# ==========================================================================

# ContextUnity Namespace Rules & Naming Conventions

This document describes the naming conventions, packaging, and database rules for PEP 420 namespaces and Django application configurations across ContextUnity.

## 1. Naming Conventions

*   **Internal Python Name**: All services and packages must use the `contextunity.*` namespace (e.g., `contextunity.core`, `contextunity.commerce.api`, `contextunity.forge.dashboard`).
    *   **Prohibited**: Standalone names like `commerce`, `core`, `src.tasks`, `src.mcp`.
*   **PyPI Package Name**: All build artifacts published to PyPI must use the `contextunity-*` prefix (e.g., `contextunity-core`, `contextunity-commerce`).
    *   **Prohibited**: `contextunity.core` or other dotted variants as packaging names.
*   **Django App Names**: Any AppConfig must define `name` strictly matching its python path: `name = 'contextunity.commerce.pim'`.

## 2. Django Migration & Database Schema Protection

When migrating legacy apps (which were formerly standalone services) to the `contextunity.*` namespace, the *database tables must not be implicitly renamed*.

If you rename `src.wiki` to `contextunity.commerce.wiki`, Django will attempt to look for a table named `wiki_...` instead of `src_wiki_...`.

**Solution**: You must explicitly set `label` in the `AppConfig` to match the legacy string value.

```python
from django.apps import AppConfig

class PIMConfig(AppConfig):
    name = "contextunity.commerce.pim"
    label = "src_api"  # PRESERVED LEGACY DB PREFIX
```

## 3. Tool Registration & Settings

*   **Federated Tools**: MCP sub-servers are no longer bundled. Instead, expose tools as plain async functions decorated with `@federated_tool(str)` from `contextunity.core.sdk.registry`. Let the consumer router handle transport.
*   **Configuration Decoupling**: Shared packages (`packages/commerce`) must NEVER rely on `os.getenv` or `os.environ` for structural settings. All variables must be sourced either via explicitly documented parameters, or `getattr(settings, "...", ...)` when deployed as a Django App.

Failure to follow these protocols will break both integration downstream and `test-architecture` pipelines.


# ==========================================================================
# FILE: docs/architecture/platform-boundary.md
# ==========================================================================

# No Business Logic in Packages

This document defines the absolute architectural boundary between generic ContextUnity platform packages and project-level domain logic.

## The Rule: NEVER put business-specific values in package code

All packages under `packages/` and core services under `services/` (such as `contextrouter`, `contextbrain`, `contextworker`, etc.) must remain completely generic.

### What is Business Logic?
- **Project names** ("Pink Pony", "Traverse", "ValuesInAction")
- **Tenant names** ("pinkpony", "traverse", "mycompany")
- **Domain-specific defaults** (Ukrainian product types, specific categories)
- **Customer data** (API keys, URLs, endpoints)
- **Locale-specific strings** (prompt examples in specific languages)

### Where Business Logic Belongs
- **Environment variables** (`.env`, deployment config)
- **Config files** (TOML, YAML in deployment, NOT in packages)
- **Database** (taxonomy tables, knowledge base)
- **External files** loaded at runtime (prompts/, ontology/)
- **`projects/` folder** (project-specific code lives ONLY there)

## Project Names Rule

❌ **FORBIDDEN** in core components:
```python
# In cu/router/cortex/graphs/news_engine/...
prompt = "You are the Showrunner for Pink Pony News Agency..."  # NO!
tenant_id = "pinkpony"  # NO!
```

✅ **CORRECT**:
```python
# Use placeholders or config
prompt = "You are the Showrunner for {agency_name}..."
tenant_id = config.tenant_id  # From environment/config

# Project-specific values in projects/pinkpony/
# projects/pinkpony/config.py
AGENCY_NAME = "Pink Pony News Agency"
TENANT_ID = "pinkpony"
```

## Examples

❌ **WRONG** (in package code):
```python
class GardenerConfig:
    tenant_id: str = "traverse"  # Business-specific!

system_prompt = """
product_type = Куртка, Штани, Рюкзак  # Domain-specific examples!
"""
```

✅ **CORRECT**:
```python
class GardenerConfig:
    tenant_id: str = ""  # Must be set via config

# Load prompts from external files
prompt_path = config.paths.prompts / "ner_extraction.txt"
system_prompt = prompt_path.read_text()

# Load examples from taxonomy DB
product_types = await db.query("SELECT name FROM taxonomy WHERE domain='product_type'")
```

## Folder Boundary

Project-specific code lives ONLY in:
```
projects/
├── pinkpony/      # Pink Pony specific code
├── traverse/      # Traverse specific code
└── medical/       # Medical Analyst specific code
```

## Enforcement Checklist
1. Config classes have NO business defaults (empty string, 0, None)
2. Prompts use placeholders (`{agency_name}`) or load from files
3. Examples loaded from taxonomy/DB
4. Environment variables define deployment context
5. **Grep check**: `grep -r "ProjectName" context*` should return nothing


# ==========================================================================
# FILE: docs/architecture/project-tenant-registration.md
# ==========================================================================

# Project Identity, Tenant Scope, and Registration

Authoritative contract for **project_id**, **allowed_tenants**, federated tools, Redis persistence, and RegisterManifest.

Migration checklist: see [manifest-v1alpha8-migration.md](./manifest-v1alpha8-migration.md).

**Router layout & import rules:** [router-architecture.md](./router-architecture.md) · **Agent checklist:** [services/router/AGENTS.md](../../services/router/AGENTS.md)

## Terminology

| Concept | Meaning | Storage key |
|---------|---------|-------------|
| **project_id** | Stable identity of a consumer project (`manifest.project.id`). Owner of registration. Keys in-memory maps, graph registry, BiDi stream routing. | `router:registrations:{project_id}` |
| **allowed_tenants** | Security scope set — who may act within this project. Never a single implicit tenant when multiple are declared. | Bundle field + SDK identity |
| **tenant (security scope)** | One member of `allowed_tenants`. Used in tokens, Shield paths, Brain indexing — not for ownership. | Token `allowed_tenants` |

**Rule:** `project_id` ≠ tenant. Do not derive `project_id` from `token.allowed_tenants[0]`.

## Manifest (v1alpha8)

### Project section

```yaml
project:
  id: nszu
  name: NSZU
  allowed_tenants: [nszu, nszu-staging]   # omit for single-tenant default [project.id]
```

Resolution (`resolve_project_allowed_tenants`):

1. Non-empty `allowed_tenants` → use as-is
2. Else → `[project.id]`

### Federated tools (graph-scoped)

Federated tools are declared **per graph**, not at project bundle root:

- Each graph may define `config.federated_tools[]` with `graph_key`
- `ArtifactGenerator` emits those graph-scoped entries from explicit `federated:*` node bindings
- Router uses `config.federated_tools[]` as the BiDi stream allowlist at **RegisterManifest** time
- Platform tools are Router-side bindings and are not included in `config.federated_tools[]`
- RegisterManifest rejects root-level `bundle.tools[]`

Explicit `federated:*` bindings in node `tool_binding` / `tools` drive this list.

## SDK identity

```python
set_project_identity(
    project_id="nszu",
    allowed_tenants=("nszu", "nszu-staging"),  # full set, never [0] only
)
get_allowed_tenants()  # use for bootstrap tokens
get_tenant_id()        # legacy: first tenant only
```

Bootstrap `RegisterManifest` token MUST include **all** bundle `allowed_tenants`.

## RegisterManifest flow

1. Validate bundle; require `project_id`
2. Resolve strict non-empty `allowed_tenants`; stale bundles without it fail closed
3. Auth: `require_token_covers_allowed_tenants` — token must include every bundle tenant (or admin empty scope)
4. Auth: `authorize(..., registration_project_id=project_id)` — no single `tenant_id` pick
5. Hash idempotency: if bundle hash matches Redis → restore in-memory graph/tool state if needed and skip compile
6. Full path: validate graphs/tools → register in-memory → `router:registrations:{id}` with embedded hash
7. ToolExecutorStream uses verified gRPC token metadata plus `ready {project_id, tools}` checks

## Redis layout

### Source of truth (registration)

| Key | Content |
|-----|---------|
| `router:registrations:{project_id}` | Full registration bundle JSON |
| `router:registrations:{project_id}:hash` | SHA-256 of bundle (secrets excluded) |

Router startup: `restore_registrations()` in `service/mixins/persistence.py` rebuilds in-memory graphs/tools from `router:registrations:{project_id}` via `service/registration_redis.py` and `service/registration_projection.py`.

**Code map:** Redis I/O → `service/registration_redis.py`; projection → `service/registration_projection.py`; RegisterManifest handler → `service/mixins/registration.py`; startup restore → `service/mixins/persistence.py`; stream/execute → `service/mixins/execution/`. See [router-architecture.md](./router-architecture.md#import-boundaries) and [services/router/AGENTS.md](../../services/router/AGENTS.md).

## Tool binding

- `register_tool(..., allowed_tenants=tuple(bundle.allowed_tenants))`
- `SecureTool.bound_allowed_tenants` — token must intersect this set; on execution the context token is **attenuated** to the intersection (never widened)
- Federated executor: `project_id` from `metadata.project_config.project_id`, never from token

## Runtime tenant narrowing (secure_node / SecureTool)

When manifest declares graph/node `allowed_tenants` overrides:

1. `resolve_effective_allowed_tenants(project → graph → node)` validates each layer ⊆ parent
2. `make_secure_node` calls `TokenBuilder.attenuate(..., allowed_tenants=effective)` — the active context token inside the node carries only the narrowed set
3. Shield secret scopes are granted per effective tenant (not `allowed_tenants[0]`)
4. `SecureTool._prepare_execution` further attenuates to `intersect(token, bound_allowed_tenants)` when the tool has a binding

Admin tokens (empty `allowed_tenants`) adopt the manifest-narrowed scope; they cannot expand beyond graph/node overrides.

## Dispatcher (internal graph)

```
agent (secure_node) → security_guard_node → tools (secure_node) → agent → reflect
```

`security_guard_node` is policy-only (no tool execution). `tools` uses `tools_executor_node` inside `make_secure_node`.

## Invariants checklist

- [x] No `tenant_id or project_id` fallbacks in registration
- [x] No `owner_tenant` in new Redis records
- [x] Token carries full `allowed_tenants`
- [x] Federated tools scoped per graph in bundle
- [x] Hash-match path restores in-memory state if empty
- [x] Atomic registration Redis writes


# ==========================================================================
# FILE: docs/architecture/rescan_rule.md
# ==========================================================================

# The Rescan Rule

To prevent AI hallucination, context drift, and executing "from memory", all agents must follow the **Rescan Rule** before starting any new phase, milestone, or significant task.

## Mandatory Rescan Checklist

Before writing any code or modifying architecture, you MUST:

1. **[ ] Check the Source Authority Stack:** Review `docs/architecture/source_authority.md` to remember conflict resolution rules.
2. **[ ] Re-read Target Phase Doc:** Scan `planner/roadmap/phase-XX/phase-XX.md` and the current `milestone.md`.
3. **[ ] Re-read Active Plan:** If executing a specific plan, read the file in `planner/plans/active/` to ensure you understand the boundaries.
4. **[ ] Re-read Original Documentation:** If touching a specific service (e.g., Router, Brain), read the relevant `.agents/skills/` or `docs/` reference.
5. **[ ] Inspect the Code:** Run `mcp_lean-ctx_ctx_search` or `mcp_lean-ctx_ctx_read` on the actual target files to see their *current* state. Never assume the codebase perfectly matches the documentation without checking.

## Updating `planner/roadmap/progression.md` (The Rescan Trace)

You must leave a trace that you performed the rescan. Update the `planner/roadmap/progression.md` (or the local phase tracker) with the following block before proceeding:

```markdown
### Rescan Trace: [Task ID / Date]
- [x] Read Phase document (Phase XX)
- [x] Read Active Plan (Plan Name)
- [x] Verified Canonical Vocabulary
- [x] Inspected actual code state for: `[list of files/modules checked]`
- **Findings:** `[Any discrepancies found between docs and code]`
```


# ==========================================================================
# FILE: docs/architecture/router-architecture.md
# ==========================================================================

# Router Service Architecture

ContextRouter is the reasoning, routing, and tool coordination gateway of the ContextUnity ecosystem. It exposes gRPC and HTTP/REST endpoints to execute LangGraph agents, enforce compliance, and dispatch tools.

**Agent operations checklist:** [services/router/AGENTS.md](../../services/router/AGENTS.md) (commands, import rules, invariants).
**Registration & tenants:** [project-tenant-registration.md](./project-tenant-registration.md).
**Payload layers:** [type-boundaries.md](./type-boundaries.md).

## Directory Layout

```
services/router/src/contextunity/router/
├── langchain_boundaries.py        # LangChain/LangGraph vendor boundary (package root, not service/)
├── cortex/
│   ├── compiler/                  # ⭐ Graph Compiler Engine
│   │   ├── builder.py             # build_from_template(), build_local_graph()
│   │   ├── template_loader.py     # YAML -> TemplateDefinition Pydantic models
│   │   ├── platform_registry.py   # PlatformToolRegistry singleton
│   │   ├── node_factory.py        # Node dispatch; federated_tool_map resolution
│   │   ├── state_routing.py       # dynamic bucket I/O for node executors
│   │   ├── validation.py          # DAG validation, binding namespaces, cycles
│   │   ├── topology.py            # Edge auto-completion
│   │   ├── node_executors/        # agent, federated, llm, platform
│   │   ├── platform_tools/        # Platform tool bindings (router_*, brain_*, …)
│   │   └── templates/             # YAML templates (gardener, enricher, RAG, etc.)
│   ├── dispatcher_agent/          # Dispatcher LangGraph (security, tools, trace)
│   ├── privacy/                   # PII masking (MappingStore, anonymizer, rules)
│   ├── subagents/                 # Sub-agent execution (orchestrator, spawner)
│   ├── services/                  # GraphService, RedisCheckpointSaver, dispatcher runtime
│   │   ├── graph/                 # local + postgres graph backends
│   │   ├── dispatcher.py          # DispatcherService (import directly — not via services/__init__)
│   │   └── redis_saver.py
│   ├── checkpoint_guards.py       # LangGraph checkpoint tuple validation
│   ├── graph_boundary.py          # Narrow LangGraph Protocol surfaces
│   ├── types.py                   # GraphState, merge_graph_state_update, reducers
│   ├── tenant_scope.py
│   ├── dispatcher.py              # Built-in graph name → template mapping
│   ├── secure_node.py             # make_secure_node() wrapper
│   └── builder.py                 # Imperative/legacy graph builder
│
├── modules/
│   ├── models/                    # Model registry & LLM providers
│   ├── observability/             # Langfuse, BrainAutoTracer, astream_tracer_replay
│   ├── retrieval/rag/             # RAG pipeline implementation
│   ├── providers/storage/         # Storage providers (postgres, brain, gcs)
│   └── tools/                     # Core tool registry (brain memory, security, privacy)
│
├── service/                       # gRPC service layer (explicit submodule imports)
│   ├── registration_redis.py      # Redis SSOT read/write (:hash)
│   ├── registration_projection.py # Bundle → RegisteredProjectConfig (lossy restore)
│   ├── registration_auth.py       # Three-layer registration authentication
│   ├── dispatcher_service.py      # gRPC DispatcherService façade
│   ├── server.py                  # gRPC server entry point
│   ├── payloads.py                # gRPC request/response mappings
│   └── mixins/
│       ├── persistence.py         # restore_registrations() on startup
│       └── execution/             # StreamAgent, ExecuteAgent, dispatcher execution
│
├── api/                           # REST API layer (FastAPI)
├── core/                          # RouterConfig, plugins, graph registry
└── cli/                           # contextrouter (legacy; see cli/README.md)
```

## Import boundaries

Router has a historically tight import graph between **gRPC `service/`**, **cortex compiler**, and **checkpoint** code. Follow these rules to avoid cycles:

| Package / module | Rule |
|------------------|------|
| `service/__init__.py` | Empty barrel — import `service.dispatcher_service`, `service.mixins.execution.agent`, etc. explicitly. |
| `cortex.services` (`__init__.py`) | Exports **only** `GraphService` / `get_graph_service`. Import `DispatcherService` and `get_dispatcher_service` from `cortex.services.dispatcher`. |
| `cortex.services` | **No** `__getattr__` lazy re-exports (that hid a cycle while `redis_saver` / graph modules loaded). |
| `langchain_boundaries.py` | Lives at router package root so tools/modules never import the gRPC `service` barrel to call LangChain. |
| `import contextunity.router` | May use `__getattr__` for CLI-lightweight lazy exports (`stream_agent`, `get_dispatcher_service`, Langfuse helpers) — separate concern from `cortex.services`. |
| Platform tools | Must not import domain packages (`commerce/`, etc.). |

## Project registration & tenant scope

See **[project-tenant-registration.md](./project-tenant-registration.md)** for the authoritative contract:

- `project_id` = identity and owner; `allowed_tenants` = security scope (full set on SDK identity and bootstrap tokens)
- **IntrospectRegistrations** is project-scoped via `router:introspect:{project_id}`, `tools:register:{project_id}`, or `admin:all` — **not** via `allowed_tenants` membership
- Federated tools are graph-scoped; Redis SSOT is `router:registrations:{project_id}` (+ `:hash`)

### Registration implementation map

| Concern | Module |
|---------|--------|
| Redis persistence | `service/registration_redis.py` |
| Startup restore → in-memory registry | `service/mixins/persistence.py` |
| Compiler-ready projection | `service/registration_projection.py` (malformed tool rows skipped with **warning** — lossy restore; re-register if tool lists look incomplete) |
| Hash idempotency (H12) | Hash match → skip full re-register after restoring in-memory graph/tool state from `router:registrations:{project_id}` if needed |

### Streaming trace (View ↔ Router)

- **StreamAgent:** `graph.astream_events` v2 replayed into `BrainAutoTracer` via `modules/observability/astream_tracer_replay.py` (callbacks alone are unreliable on the stream path)
- **InvokeAgent:** LangChain callbacks on the invoke path
- **StreamDispatcher / ExecuteDispatcher:** `BrainAutoTracer` in `DispatcherService._build_config` (`cortex/services/dispatcher.py`); thread id = `session_id`
- **Progress/final SSE:** `sanitize_for_struct` in `service/mixins/execution/agent.py`

Active migration plan: `planner/plans/active/H-platform-manifest-v1alpha8-config-shape.md`

---

## Graph Compiler (MANDATORY KNOWLEDGE)

The Graph Compiler is the core engine for graph construction. All new graphs MUST use templates.

### How it works
1. **Load Template**: `load_template("name")` loads YAML from `cortex/templates/` and validates it via the `TemplateDefinition` Pydantic model.
2. **Build from Template**: `build_from_template("name", overrides={}, config={})` merges consumer overrides with template defaults, and compiles the result into a LangGraph `StateGraph`.
3. **Platform Tool Dispatch**: Each node is dispatched via `PlatformToolRegistry` based on the specified `tool_binding`.
4. **Secure Node Wrapping**: Every node function is wrapped by `make_secure_node()`, which performs token scope checking and attenuation.

### Node types
The compiler supports four distinct node types, validated at compile time:
* `llm`: One direct model call, no tool-calling loop.
* `agent`: Model call coupled with a loop for function-calling.
* `tool`: Deterministic tool execution.
* `embeddings`: Embeddings model invocation.

Node types are validated at compile time via `Literal["llm", "embeddings", "agent", "tool"]`.

**Federated execution is not a fifth node type.** Tool nodes (and agent `tools:` lists) resolve bindings through:

- `federated:` namespace in `tool_binding` (validated in `validation.py`)
- `ProjectManifest.federated_tool_map` — logical alias → concrete federated tool name (`node_factory._resolve_binding`, `_resolve_manifest_tool_name`)
- Executor: `node_executors/federated.py` (BiDi stream back to consumer project)

Federated **soft-skip** on upstream errors must return structured state via `_federated_skip_update()` — sets `_last_node`, merges `intermediate_results`, and records `__skipped__`; do not return an empty `{}`. Tool-specific required arguments are validated by the project-side federated handler. Platform nodes should publish `intermediate_results` on returns for the same traceability.

State I/O for executors uses `state_routing.read_state_input` / `write_state_output` (`dynamic` bucket plus reducer-managed top-level keys in `STATE_TOP_LEVEL_KEYS`). The helper `should_continue` in `state_routing.py` is unused by compiled templates today; routing is edge-driven.

### Template structure (v1alpha8)
```yaml
name: template_name
version: "1.0"
defaults:
  model: openai/gpt-4o
nodes:
  - name: my_node
    type: tool               # llm | agent | tool (platform via tool_binding)
    tool_binding: router_*   # registered in PlatformToolRegistry
    config:
      output_mode: direct    # executor-agnostic (NodeConfig)
      tool_config:           # tool-specific (ToolBindingConfig)
        top_k: 10
        rerank: true
edges:
  - from_node: __start__
    to_node: my_node
  - from_node: my_node
    to_node: __end__
config:
  max_retries: 2
  timeout: 120
```

### Platform Tool Categories (registered bindings)
| Category | Source Modules | Description / Bindings |
|----------|----------------|------------------------|
| **RAG pipeline** | `extract.py`, `intent.py`, `retrieve.py`, `ground.py`, `generate.py`, `reflect.py`, `suggest.py`, `formatter.py`, `synthesizer.py`, `web_search.py`, `no_results.py` | 11 bindings covering query extraction, retrieval, web search, formatting, and grounding. |
| **SQL analytics** | `sql_planner.py`, `sql_validate.py`, `sql_verifier.py`, `sql_visualizer.py` | Platform bindings for planning, syntax validation, verification, and visualization. SQL execution is a `federated:*` project tool over BiDi. |
| **Universal content** | `content.py` | 6 bindings: `router_classify`, `router_generate_content`, `router_review_content`, `router_filter_content`, `router_plan_content`, `router_match_semantic`. |
| **RLM** | `rlm.py` | 1 binding: `router_rlm_process` for massive context processing. |
| **Language** | `language.py` | 1 binding: `language_tool_check` for grammar and spelling verification. |
| **Brain** | `brain/` | 3 bindings: `brain_search`, `brain_memory_read`, `brain_memory_write`. |
| **Shield** | `shield.py` | 1 binding: `shield_scan` for real-time safety/compliance checks. |
| **Worker** | `worker.py` | 2 bindings: `worker_start_workflow`, `worker_execute_code`. |
| **Ingest** | `ingest.py` | 1 binding: `router_file_download` for retrieving external files. |

### Dispatcher Graph Routing
The `dispatcher.py` module defines the central router, mapping names to template builders via the `builtin_graphs` dictionary:
```python
builtin_graphs = {
    "rag_retrieval": lambda: build_from_template("retrieval_augmented"),
    "sql_analytics": lambda: build_from_template("retrieval_augmented"),
    "gardener": lambda: build_from_template("gardener"),
    "enricher": lambda: build_from_template("enricher"),
    "news_pipeline": lambda: build_from_template("news_pipeline"),
    "rlm_bulk_matcher": lambda: build_from_template("rlm_bulk_matcher"),
    "dispatcher": build_dispatcher_graph,
}
```

---

## Graph state, checkpoints, and typing boundaries

### State merge (`cortex/types.py`)

- `merge_graph_state_update` shallow-merges dict keys in `GRAPH_MERGE_DICT_KEYS` (`intermediate_results`, `dynamic`)
- `_steps` is last-write-wins per streamed chunk
- `is_graph_state` narrows injected dicts at platform boundaries (`is_object_dict` — honest runtime guard, not per-key TypedDict proof)
- `_merge_langgraph_messages` wraps LangGraph `add_messages` with typed `BaseMessage` lists

### Checkpoints (`cortex/checkpoint_guards.py`, `cortex/services/redis_saver.py`)

LangGraph checkpoint tuples (pending writes, metadata) are validated with structural `match` / `TypeGuard` before Redis persistence — no `cast()` at the boundary.

### SQLite / Postgres row boundaries

`fetchone()` results are `object` until validated. Examples:

- `privacy/masking/store.py` — single-column rows accept `(str(),)` for tokens or `(bytes(),)` for ciphertext
- `cortex/services/graph/postgres.py` — fact rows validated before graph hydration

### Typing policy (router `src/`)

Align with [type-boundaries.md](./type-boundaries.md) and `services/router/AGENTS.md`:

- No `cast()`, `Any`, or `# type: ignore` for boundary fixes
- gRPC execution payloads: L3 at wire; coerce once to L4 (`GraphRunConfigInput`, `RegisteredProjectConfig`) at ingress
- LangChain vendor calls centralized in `langchain_boundaries.py`; LangGraph construction surfaces in `graph_boundary.py`

---

## Federated Toolkits

Federated Toolkits (defined in `contextunity.core.sdk.toolkit`) enable client-side projects to expose local functions to remote LLMs.

### Lifecycle & Mechanics
1. **Toolkit Creation**: Subclass `FederatedToolkit` and decorate target methods with `@tool`.
2. **State Management**: If `stateful=True`, a singleton toolkit instance is cached for the duration of the gRPC session (e.g. to share database clients).
3. **Execution Context**: The current request metadata is dynamically bound to `self.ctx` (`FederatedToolCallContext`) before calling any decorated method.
4. **BiDi Resolution**: Tool invocations triggered by the Router are routed back down the bi-directional gRPC stream to be executed on the client machine.
```
Router (LLM node) → BiDi stream → Client Federated Tool → execution → returns output → Router continues
```

---

## Model Registry & Invariants

All LLM calls inside graph nodes must utilize the global `model_registry`.

### Invariants & Rules
* **No Direct Imports**: Never import concrete providers directly (e.g. `from contextunity.router.modules.models.llm.openai import OpenAILLM`).
* **No Direct Instantiations**: Do not instantiate providers manually (`OpenAILLM(...)`).
* **Always Query Registry**: Obtain model instances via the registry wrapper:
  ```python
  from contextunity.router.modules.models import model_registry
  from contextunity.router.core import get_core_config

  config = get_core_config()
  model = model_registry.get_llm_with_fallback(
      key=config.models.default_llm,
      fallback_keys=config.models.fallback_llms,
      strategy="fallback",
      config=config,
  )
  ```

### Fallback Model & Error Handling
Providers MUST convert SDK-specific errors into typed exceptions.
* `ModelQuotaExhaustedError` -> triggers immediate fallback to the next model in the fallback chain.
* `ModelRateLimitError` -> triggers fallback execution after a configured delay.

### Reasoning Models Constraints (GPT-5, O1, O3)
Reasoning models require modified parameter signatures:
* **Max Tokens**: Use `max_completion_tokens` instead of `max_tokens` (since reasoning tokens count towards completion).
* **Temperature**: Must be exactly `1.0` (reasoning models do not support arbitrary temperature overrides).

### Model Resolution (3-Level Hierarchy)
Models resolve dynamically according to the following precedence:
`per-node model override` → `graph defaults.model` → `CU_ROUTER_DEFAULT_LLM`.

```yaml
# In template YAML:
defaults:
  model: openai/gpt-4o              # Level 2: graph default
nodes:
  - name: classify
    model: vertex/gemini-2.5-flash   # Level 1: per-node override (highest priority)
  - name: generate
    # no model -> resolves to graph default (openai/gpt-4o)
```
Secret references resolve through the same chain: `node.model_secret_ref` → `config.default_model_secret_ref` → `RouterConfig`.

### Model Type Hierarchy
```
BaseModel (Identity: provider, model_name, model_key, _provider_info)
├── BaseLLM (Text generation: generate(), stream(), retry loop)
│   ├── OpenAILLM, AnthropicLLM, VertexLLM, GroqLLM, ...
│   └── FallbackModel (orchestrator: budget_usd, candidate sequencing)
└── BaseEmbeddings (Vector: embed_text(), embed_batch())
```

---

## Retry & Cost Governance

### Three-Tier Retry Hierarchy
```yaml
# contextunity.project.yaml:
policy:
  models:
    retry:                    # Tier 1: Global defaults
      max_attempts: 2
      backoff: exponential
    llm:
      retry:                  # Tier 2: Per-type override
        retry_on: [rate_limit, timeout, network, response_format]
        max_attempts: 3

# Per-node configuration inside graph templates:
nodes:
  - name: planner
    config:
      retry:                  # Tier 3: Per-node override (highest precedence)
        max_attempts: 3
        retry_on: [rate_limit, timeout, network, response_format]
```

### Error Taxonomy
| Error Exception | Retryable | Fallbackable | Trigger Mode |
|-----------------|-----------|--------------|--------------|
| `ConnectionError` / 5xx | ✅ | ✅ | `network` |
| `ModelTimeoutError` | ✅ | ✅ | `timeout` |
| `ModelRateLimitError` | ✅ | ✅ | `rate_limit` |
| `ModelResponseFormatError` | ✅ (opt-in) | ✅ | `response_format` |
| `ModelQuotaExhaustedError` | ❌ | ✅ | — |
| `ModelBudgetExceededError` | ❌ | ❌ (hard stop) | — |

### Cost Budget Guard (`budget_usd`)
Set `budget_usd` under the models policy to limit total consumption across all candidates (primary + retries + fallbacks). When the threshold is crossed, a `ModelBudgetExceededError` is raised, acting as a hard stop.
```yaml
policy:
  models:
    budget_usd: 0.50       # Hard cap per-node execution
    llm:
      default: openai/gpt-5-mini
      fallback: [vertex/gemini-2.5-flash]
```

---

## Recursive Language Models (RLM)

RLM wraps any base LLM with a REPL-like environment for processing massive contexts (50k+ items) without exhausting model context windows. The `rlm/` prefix triggers this execution wrapper. RLM is task-agnostic and is used for bulk deduplication, taxonomy matching, and large-scale sweeps.

### Direct Python API (Within Graph Nodes)
```python
model = model_registry.create_llm(
    "rlm/gpt-5-mini",
    config=config,
    environment="docker",         # local | docker | modal | prime
    verbose=True,
)

# RLM execution - data is passed as REPL variables, NOT formatted into the prompt
result = await model.generate(
    ModelRequest(
        system="You are a product matching expert...",
        parts=[TextPart(text=matching_prompt)],
        temperature=0.3,
        max_output_tokens=50000,
    ),
    custom_tools={
        "supplier_products": supplier_list,  # 50k items loaded as Python variable
        "site_products": site_list,          # 10k items loaded as Python variable
    },
)
```

### RLM Tool binding in YAML templates
```yaml
nodes:
  - name: rlm_process
    type: tool
    tool_binding: router_rlm_process
    model: rlm/gpt-5-mini
    config:
      output_mode: direct
      tool_config:
        rlm_environment: docker
        max_iterations: 15
        max_timeout: 300
```

---

## Graph Registration & Model Injection

All LangGraphs must be defined using the **Factory + Strict Config** pattern. Do not reference raw config dictionaries inside graph nodes.

1. **Pydantic Configuration**: Define a strict `BaseModel` for the graph parameters (validating provider keys, retry limits, etc.).
2. **Node Factories (Closures)**: Implement closures to inject parameters during compilation:
   ```python
   def make_enrich_node(model_key: str):
       async def enrich_node(state: State) -> dict:
           model = model_registry.create_llm(model_key)
           ...
           return {"enriched_data": ...}
       return enrich_node
   ```
3. **Compilation**: The builder accepts a configuration model, spawns the closures, and returns the compiled state machine.

---

## Plugin System

Plugins extend Router capabilities (tools, providers, connectors, transformers) dynamically without modifying core codebase files. While manifests describe *what graphs to run*, plugins define *what capabilities are available*.

### Loading Flow
1. Router scans paths listed in `[plugins].paths` settings config.
2. Parses and validates `plugin.yaml` via the `PluginManifest` schema.
3. Checks compatibility limits.
4. Initializes a `PluginContext` scoped to the declared capabilities list.
5. Loads the plugin `entry_point`, executing `on_load(ctx)`.

### Capability Enforcement
`PluginContext` checks every registration call against the declared capability permissions.
```python
# If plugin yaml declares only [tools], this will raise an error:
ctx.register_graph("my-graph", builder)  # -> PermissionError: lacks 'graphs' capability
```

### Capability Map
| Capability Name | Registration Method | Description |
|-----------------|---------------------|-------------|
| `tools` | `ctx.register_tool(instance)` | Registers function-calling tools. |
| `providers` | `ctx.register_provider(name, cls)` | Registers custom LLM providers. |
| `connectors` | `ctx.register_connector(name, cls)` | Registers external database/API connectors. |
| `transformers` | `ctx.register_transformer(name, cls)` | Registers pipeline data transformers. |
| `graphs` | `ctx.register_graph(name, builder)` | Registers custom LangGraph agents. |

---

## Security & Privacy Integration

### Token as Single Point of Truth (SPOT)
Identity variables (`user_id`, `tenant_id`) are **never** present in request payloads. The gRPC middleware extracts them exclusively from the validated `ContextToken` envelope.

### SecureNode Wrapping
Every compiled graph node is wrapped by `make_secure_node()` which executes the following steps:
1. Resolve the active `ContextToken` from the Router context.
2. Resolve node scopes, tenant scope, prompt-integrity policy, and PII policy.
3. Attenuate the node token to the minimum required permissions and tenant set.
4. Execute node logic using the attenuated token.
5. Dispatch node start/end telemetry and restore the caller token even on failure.
6. When `router.yml: memory.synapse_post_node_recording_enabled=true`, record bounded BrainSynapse execution evidence after node completion: `success`, `fault_class`, duration, content hash, graph/node identifiers, and idempotency metadata. This evidence is neutral by default; final outcome/Q reward replay belongs to the Event Journal phase.

Post-node recording is a Router side effect owned by the secure-node boundary, not a synthetic graph node. If the Brain write fails, Router writes `router.node.execution_synapse_write_failed` to DLQ-0 and preserves the original node result or exception.

### Worker Callbacks (ExecuteNode)
Temporal workers executing remote jobs can offload single node executions back to the Router over gRPC using `ExecuteNode`. To ensure security:
1. Graph manifests must explicitly expose individual safe nodes in the `router_callbacks` manifest list:
   ```yaml
   router_callbacks: ["my_node_name"]
   ```
2. The caller token must have the `router:execute_node` scope and a valid `project_id` binding.
3. The node configuration is validated against the exact compilation snapshot cached in Redis.

### Introspection (post-registration)

Listing registered projects/graphs uses **project-scoped permissions** (`router:introspect:{project_id}`, `tools:register:{project_id}`, or `admin:all`) — not membership in `allowed_tenants`. Implementation: `service/mixins/introspection.py`.

### Three-Layer Registration Security
To register a dynamic graph or tool, the caller must pass three layers:
| Layer | Verification | Execution |
|-------|--------------|-----------|
| **Layer A** | Tenant Verification | Target `project_id` must reside inside `token.allowed_tenants`. |
| **Layer B** | Scope Verification | Token must possess `tools:register:{project_id}` scope. |
| **Layer C** | Ownership Check | Redis database ownership records must match the project context. |

### SecureTool
Every registered tool is wrapped in `SecureTool` with `bound_tenant` enforcement. Tools require `tool:{name}` permission.

### Shield Pre-LLM Guard
Dispatcher calls `self._guard.check_input()` before every LLM call. Uses SPOT pattern — end-user token propagated to Shield.

---

## Configuration Settings

The Router is configured using the following environment variables (mapped to the `RouterConfig` Pydantic schema):

| Environment Variable | Default Value | Description |
|----------------------|---------------|-------------|
| `ROUTER_PORT` | `50050` | Port for the gRPC service daemon. |
| `REDIS_URL` | `redis://localhost:6379/0` | Key-value cache and service registry. |
| `CU_ROUTER_DEFAULT_LLM` | `openai/gpt-5-mini` | The default fallback LLM model. |
| `CU_ROUTER_FALLBACK_LLMS`| — | Comma-separated list of fallback models. |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | gRPC address for the Brain service. |
| `CU_SHIELD_GRPC_URL` | `localhost:50053` | gRPC address for the Shield firewall service. |

---

## Golden Paths & Runbooks

### Adding a New LLM Provider
1. Create a module under `modules/models/llm/newprovider.py` implementing `BaseLLM`.
2. Implement `_generate()` and `_stream()`. Call `super().__init__(provider="newprovider", model_name=name)` to auto-bind metadata.
3. Set `max_retries=0` in the vendor SDK (since `BaseLLM` handles retry backoff natively).
4. Map SDK exceptions to standard exceptions (`ModelRateLimitError`, `ModelQuotaExhaustedError`).
5. Register the provider class in `BUILTIN_LLMS` inside `modules/models/registry.py`.
6. Add unit tests under `tests/unit/test_newprovider_llm.py`.

### Adding a Graph Template
1. Create a YAML template file under `cortex/templates/my_template.yaml`.
2. Define nodes specifying their `type` (llm, agent, tool, or embeddings) and `tool_binding` reference.
3. Map node edges using the `from_node` and `to_node` v1alpha8 formatting rules.
4. Register the builder function mapping in the `builtin_graphs` dictionary inside `dispatcher.py`.
5. Write validation tests verifying template compilation.

### Adding a Platform Tool
1. Write the tool executor: `async def _my_executor(state: dict, config: MyConfig) -> dict`.
2. Define a frozen Pydantic config model `class MyConfig(BaseModel, frozen=True)` with `extra="forbid"`.
3. Register the tool in `platform_tools/` setting its `required_scopes=["router:execute"]`.
4. Wrap executor exceptions in `PlatformServiceError`.

### Writing a Plugin
1. Create a folder under the plugin search path.
2. Define a `plugin.yaml` specifying name, version, and the declared capabilities.
3. Write `plugin.py` exposing `def on_load(ctx: PluginContext) -> None`.
4. Register components through the context instance.

### Adding a Federated Toolkit
1. Subclass `FederatedToolkit` from `contextunity.core.sdk.toolkit`.
2. Decorate target async methods with `@tool(timeout=x, retries=y)`.
3. Access bi-directional execution context variables inside methods using `self.ctx`.
4. Hook the toolkit into `contextunity.project.yaml` under `router.toolkits`.


# ==========================================================================
# FILE: docs/architecture/security-model.md
# ==========================================================================

# ContextUnity Security Model

This document describes the design, architecture, and configuration of the ContextUnity security model, including per-project isolation, HMAC vs Shield signing, Shield secret access, and prompt integrity.

## Per-Project Signing (Always On)
Security is **always enforced** across the ecosystem. There is no toggle to disable authentication or verification.

| Mode | Configuration | Signing | Permissions |
|------|---------------|---------|-------------|
| **Open Source** | `CU_PROJECT_SECRET` | HMAC (stdlib) | Self-declared by project |
| **Enterprise** | `services.shield.enabled` in manifest + `CU_SHIELD_GRPC_URL` | Ed25519 session tokens (Shield signs) | Shield policy controls |

### Generating HMAC Secret (Open Source Mode)
To generate an HMAC secret for a project:
```bash
# Mint an HMAC secret
python -m contextunity.core.cli.mint hmac

# Add to project .env
CU_PROJECT_SECRET=<generated>
CU_ROUTER_GRPC_URL=localhost:50050
```

---

## Token Minting (Where It Lives)

ContextUnity distinguishes **three auth paths**. Do not conflate them.

| Path | Mechanism | Allowed in |
|------|-----------|------------|
| **Bootstrap project auth** | `AuthBackend.get_auth_metadata()` → `TokenBuilder.mint_root()` signed by project HMAC/Shield | SDK clients with `token=None` (extensions, Temporal activities, CLI after bootstrap) |
| **Verified caller token** | HTTP/gRPC metadata → `extract_and_verify_token_*` | Django views, authenticated API handlers |
| **Platform service identity** | `get_brain_service_token(caller)` in `core/tokens.py` (wraps cached `mint_service_token` with least-privilege map) | Router, Worker, Commerce calling Brain only |

### Removed / forbidden in project code

- **`mint_client_token`** — removed from SDK (commit `b466a5aa`). Extensions and
  commerce modules must **not** mint ad-hoc client tokens; use bootstrap auth or a
  verified request token.
- **Direct `mint_service_token` in extensions** — forbidden. CLI dev utilities
  (`packages/cli`) may mint short-lived tokens for local Router introspection only.
- **Direct `mint_service_token` in Forge** — forbidden. Forge forwards operator bearer
  (`CU_FORGE_BOOTSTRAP_BEARER` / credentials from `contextunity local auth login`).

### Outliers (tech debt — migrate to bootstrap or centralized factories)

Legacy View/Workshop call sites were removed with the `services/forge` merge. Remaining direct mint usage is limited to core/Router/Worker paths scheduled for session-token migration.

Router ``shield_client`` now fail-closes without a caller token (no ``mint_service_token`` fallback).
Router ``core/brain_token.get_brain_service_token`` requires non-empty ``allowed_tenants``.

New code must not add more direct mint call sites.

---

## Architecture: Defense in Depth
ContextUnity implements security at multiple independent layers:

```
Layer 6: ROUTER ────── Manifest-Driven Capability Stripping (Token Attenuation per-node)
Layer 5: DATABASE ───── PostgreSQL RLS (app.current_tenant per-query)
Layer 4: STORAGE ────── tenant_connection() context manager (fail-closed)
Layer 3: TOOL ──────── SecureTool.bound_tenant + required_permission
Layer 2: SERVICE ────── ServicePermissionInterceptor (gRPC boundary)
Layer 1: REGISTRATION ─ Three-Layer project ownership (token + granular perm + Redis)
```

- **Manifest-Driven Capability Stripping**: Inside ContextRouter's LangGraph, every node execution is wrapped. Before invoking the LLM, the router automatically attenuates the in-memory token to grant *only* the scopes declared for that specific node in `contextunity.project.yaml` (e.g., `shield:secrets:read:<tenant>/api_keys/SPECIFIC_KEY`), dropping all other privileges. This limits the blast radius of any prompt injection attack.
- **Fail-Closed Principle**: Each layer operates **independently**. Bypassing one does NOT bypass the others.

---

## Token Basics & Canonical Permissions
Service tokens scope identity, authorized tenants, and allowed permissions.

```python
import time
from contextunity.core.tokens import ContextToken
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.identity import get_allowed_tenants, get_project_id

token = ContextToken(
    token_id=f"{get_project_id()}-service",
    permissions=(Permissions.ROUTER_INVOKE, Permissions.DISPATCHER_EXECUTE),
    allowed_tenants=get_allowed_tenants() or (get_project_id(),),
    exp_unix=time.time() + 3600,
)
```

Registration and tenant scope: see `docs/architecture/project-tenant-registration.md`.

### Revocation vs Key Resolution

Redis-backed revocation and signing-key resolution intentionally have different
failure semantics:

- **Revocation checks fail closed.** Once either check below is needed, Redis
  must be reachable; missing Redis, missing `redis[async]`, timeouts, and
  transport errors all treat the token as revoked. The only exception is
  explicit `local_mode` without Redis, where revocation is skipped for local
  development.
- **Two independent revocation checks share the same Redis round trip**
  (`contextunity.core.security.backend_resolver.is_token_revoked`):
  1. **Explicit per-token revocation** — if a token has a `revocation_id`, its
     denylist entry (`contextunity:revoked:{revocation_id}`) is checked.
  2. **Per-project epoch (revoke-all)** — Shield session tokens carry precise
     `iat` issue time and a session-shaped `token_id`
     (`session:{project_id}:{unix_ts}`) that identifies the project; a token is
     revoked if `token.iat` is before that project's
     `contextunity:epoch:{project_id}` watermark. This gives an O(1) "revoke all
     outstanding session tokens for this project" without enumerating tokens or
     rotating keys. Bumped via the `revoke_all` action on `SyncProjectPolicy`
     (see `docs/runbooks/shield-policy-sync.md`).
  Tokens with neither a `revocation_id` nor a session `token_id` + `iat` pair are
  non-revocable by this mechanism and skip Redis entirely (no per-request cost).
- **RegisterManifest and OSS prompt integrity use `CU_PROJECT_SECRET` directly for
  open-source HMAC.** These tokens are typically not session tokens and are
  non-revocable unless they also carry a `revocation_id`.
- **Enterprise/session tokens resolve Ed25519 public keys through Shield** on
  verification/key-refresh paths.
- In production, configure Redis/Shield revocation and key lookup explicitly so
  token validation does not depend on local-only fallback behavior.
- Revoking a token or bumping a project's epoch does **not** stop a leaked HMAC
  bootstrap secret from minting new session tokens — always pair revocation
  with `reset_hmac` on the project during incident response.

### Canonical Permissions Table
| Permission | Who uses it | Grants |
|-----------|-------------|--------|
| `dispatcher:execute` | Project → Router | Call `ExecuteDispatcher` RPC |
| `tools:register:{project_id}` | Project → Router startup | Register tools for THIS project |
| `tool:execute_my_sql` | Project dispatch token | Execute specific tool by name |
| `tool:*` | ⚠️ Avoid in prod | All tools (logs warning) |
| `brain:read` | Any service reading Brain | Read knowledge/traces |
| `stream:executor` | Project stream token | Open ToolExecutorStream |

---

## Prompt Source & Integrity
Prompt handling has two explicit modes. Both compute `prompt_version` from prompt text and record `prompt:{llm_name}:{version}` in execution traces.

### Open Source Mode

1. **SDK Bootstrap** (`sign_prompt_integrity` in `sdk/bootstrap/manifest.py`): after `prompt_ref` resolution, each prompt text is hashed (`prompt_version`) and HMAC-signed (`prompt_signature`) with `CU_PROJECT_SECRET`.
2. **RegisterManifest** sends resolved prompt text plus signature to Router.
3. **SecureNode** verifies `prompt_signature` against the runtime prompt text before LLM invocation. Mismatch raises `TamperDetectedError` → `grpc.StatusCode.ABORTED`.

### Shield Mode

1. A project enables Shield explicitly with `services.shield.enabled: true` and `CU_SHIELD_GRPC_URL`.
2. SDK bootstrap publishes canonical node prompts to Shield at `{project_id}/prompts/{node_name}` for every `allowed_tenants` entry, using only coarse `shield:secrets:write`.
3. SDK strips resolved prompt text from the Router registration bundle and keeps `prompt_ref` + `prompt_version`.
4. Router attenuates execution tokens per node to the effective tenant set, project-qualified `agent_id=node:{project_id}:{node_name}`, and coarse `shield:secrets:read`.
5. Router fetches the prompt from Shield during execution using the active request tenant when present, otherwise the first resolved effective tenant. If the active tenant is outside effective scope, execution fails closed.
6. Shield permits prompt reads only when tenant scope matches, verified token `project_id` owns the prompt path, and `agent_id` matches the owning node. No prompt-specific read permission is required.
7. Router verifies the fetched prompt hash against `prompt_version` before invoking the LLM.

API-key reads remain stricter than prompt reads: Shield requires `shield:secrets:read:{tenant}/api_keys/{suffix}` for API-key paths. Bootstrap writes remain coarse (`shield:secrets:write`) so Shield project policy does not need per-path write permissions.

---

## Key Files & Key Paths
- `contextunity.core/signing.py`: AuthBackend, HmacBackend, SessionTokenBackend, get_signing_backend
- `contextunity.core/tokens.py`: ContextToken, TokenBuilder
- `contextunity.core/permissions/`: has_tool_access, Permissions constants
- `contextunity.core/token_utils/`: serialize_token, parse_token_string, verify_token_string
- `contextunity.core/security/interceptors.py`: ServicePermissionInterceptor (per-project verification)
- `contextunity.core/sdk/bootstrap/`: register_and_start, set_signing_backend, sign_prompt_integrity, Shield prompt publication
- `contextunity.core/sdk/prompt_integrity.py`: compute_prompt_version, sign_prompt, verify_prompt
- `contextunity.router/cortex/prompt_source.py`: Shield prompt fetch + `prompt_version` validation
- `contextunity.router/cortex/secure_node.py`: capability stripping, OSS prompt verification, Shield prompt token attenuation
- `contextunity.shield/service/handlers/secrets.py`: Shield secret namespace authorization


# ==========================================================================
# FILE: docs/architecture/shield-service.md
# ==========================================================================

# ContextShield Service Architecture

This document describes the design, directory layout, and contract invariants of the ContextShield service (`services/shield`).

ContextShield provides the security layer for the ContextUnity platform: AI Firewall, Policy Engine, PKI & token signing, compliance auditing, gRPC service, and secret management.

---

## Directory Layout

```
services/shield/src/contextunity/shield/
├── __main__.py              # CLI entrypoint
├── cli.py                   # contextshield CLI commands
├── config.py                # ShieldConfig (Pydantic)
├── schemas.py               # Request/response schemas
│
├── firewall/                # AI Firewall subsystem (heuristic pre-filter)
│   ├── shield.py            # Shield orchestrator + ShieldResult
│   ├── normalize.py         # Evasion-resistant input normalization
│   ├── validators.py        # InjectionValidator, JailbreakValidator
│   ├── pii.py               # PIIValidator (pattern + Presidio)
│   └── rag.py               # RAGContextValidator (poisoning detection)
│
├── signing/                 # Cryptographic backends
│   ├── __init__.py          # Ed25519Backend re-export
│   └── kms.py               # Cloud KMS/HSM backend
│
├── secrets/                 # Secret management
│   ├── backend.py           # SecretBackend protocol
│   ├── env_store.py         # Environment-based secrets (dev — in-memory, plaintext)
│   ├── sqlite_store.py      # SqliteSecretStore (persistent, Fernet-encrypted — MVP)
│   ├── factory.py           # Backend factory (env | sqlite | postgres | vault)
│   └── models.py            # Secret models
│
├── db/                      # Shield database (SQLite)
│   ├── core.py              # Connection + migrations
│   ├── models.py            # ProjectKeyRecord, ProjectPolicy
│   ├── pki.py               # PKI mixin (project create, admin tokens)
│   └── policy.py            # Policy mixin (get/update policy)
│   # NOTE: no db/revocation.py — token revocation is enforced exclusively via
│   # the Redis-backed RevocationStore below, not local SQLite. See the Token
│   # Revocation Model plan.
│
├── service/                 # gRPC service
│   ├── server.py            # gRPC server setup
│   ├── shield_service.py    # ShieldServiceServicer
│   ├── interceptors.py      # ShieldPermissionInterceptor
│   └── handlers/
│       ├── pki.py           # PKI gRPC handler (project-create, admin tokens)
│       └── secrets.py       # PutSecret/GetSecret handler
│
├── policy.py                # PolicyEngine, declarative ABAC
├── delegation.py            # DelegationChain, attenuation
├── revocation.py            # RevocationStore (Redis O(1) lookup)
├── middleware.py            # ShieldMiddleware (Router pre-LLM guard)
├── admin.py                 # AdminClient (remote gRPC policy mgmt)
├── audit.py                 # AuditTrail (JSON-lines events)
├── compliance.py            # SOC 2 / GDPR / HIPAA / PCI DSS
├── telemetry.py             # OpenTelemetry integration
└── tls.py                   # gRPC TLS helpers
```

---

## gRPC Service RPCs

> **On the AI Firewall.** `Scan` is a fast, deterministic **heuristic pre-filter**
> (<2ms, no ML, no network): pattern-based injection/jailbreak/PII detection with
> Unicode normalization (`normalize.py`) to resist zero-width, homoglyph, full-width,
> and single-char-spacing evasions. It raises the cost of the cheapest attacks and
> catches known patterns — it is **not** a complete injection defense and must not
> be treated as a guarantee. Semantic / paraphrase / non-English coverage is the
> ML-classifier track (`R-shield-firewall-ml-classifier.md`); high-assurance flows
> should layer human review and least-privilege tool scoping on top.

| RPC | Description |
|-----|-------------|
| `Scan` | Firewall heuristic pre-filter (injection/jailbreak/PII) |
| `GetStats` | Service statistics |
| `SyncProjectPolicy` | Admin-authenticated policy management |
| `IssueSessionToken` | Project auth → Shield-signed session token |
| `GetProjectPublicKey` | Fetch project Ed25519 public key |
| `RotateProjectKey` | Rotate Ed25519 keypair for project |
| `PutSecret` | Store project secret (API keys) |
| `GetSecret` | Retrieve project secret |
| `ListSecrets` | List stored secrets |
| `RotateSecret` | Rotate a secret |
| `Encrypt` | Planned data encryption RPC — currently `UNIMPLEMENTED` |
| `Decrypt` | Planned data decryption RPC — currently `UNIMPLEMENTED` |

> **Unimplemented RPCs**: `Encrypt`, `Decrypt`, `EvaluatePolicy`, `CheckCompliance`, `RecordAudit`, `MintToken`, `VerifyToken`, `RevokeToken` are defined in `shield.proto` but have **no implementation** — gRPC returns `UNIMPLEMENTED`. See `docs/plans/shield/low_future_enterprise_rpcs.md`.
>
> **Token revocation IS implemented**, just not as the `RevokeToken` proto stub above: it is exposed as `revoke_token`/`revoke_all` actions on the existing `SyncProjectPolicy` RPC (admin-token gated), backed by `contextunity.shield.revocation.RevocationStore` (Redis). See `docs/runbooks/shield-policy-sync.md` § Incident: Revoking a Compromised Session Token.
>
> **Security note**: `_validate_tenant_access()` is **fail-closed** and MUST be awaited. Missing token → `UNAUTHENTICATED`; missing or unauthorized `tenant_id` → `PERMISSION_DENIED`.

---

## Secrets Access Control

Shield Secrets use coarse operation permissions plus protected namespace rules inside `service/handlers/secrets.py`.

| Namespace | Write/List Contract | Read Contract |
|-----------|---------------------|---------------|
| `{tenant}/api_keys/{suffix}` | `shield:secrets:write` + tenant scope | `shield:secrets:read` + tenant scope + exact `shield:secrets:read:{tenant}/api_keys/{suffix}` |
| `{project}/prompts/{node}` | `shield:secrets:write` + tenant scope | `shield:secrets:read` + tenant scope + verified `project_id == project` + `agent_id == node:{project}:{node}` |
| Other paths | `shield:secrets:{operation}` + tenant scope | `shield:secrets:read` + tenant scope |

Prompt access intentionally has no prompt-specific read or write permission. The permission to invoke an LLM node grants use of that node's Shield-backed prompt through Router token attenuation; Shield then validates the project-qualified node identity and tenant scope. Do not introduce per-path prompt scopes such as `shield:secrets:read:{project}/prompts/{node}` or per-path write scopes for bootstrap.

---

## Admin Token Architecture
Admin tokens decouple project operations from `SHIELD_MASTER_KEY` by proving that the client is authorized to perform operations (like updating policy settings) on a specific project or domain.

---

## Configuration Settings

ContextShield reads settings via `ShieldConfig` mapped to the following environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_MASTER_KEY` | — | Fernet key — encrypts private keys at rest |
| `SHIELD_DB_PATH` | `data/shield.db` | SQLite PKI database path |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store |
| `SHIELD_SECRET_BACKEND` | `env` | Secret backend: `env` (dev, in-memory), `sqlite` (persistent, Fernet-encrypted — MVP), `postgres`/`vault` (not yet implemented, see the Secrets Vault plan) |
| `SHIELD_AUDIT_LOG_PATH` | — | JSON-lines audit log path |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | gRPC service address |

Production deployments prioritize `systemd-creds` via `_read_credential()`, which checks `CREDENTIALS_DIRECTORY` before falling back to `.env` or system environment variables.

---

## Golden Paths & Runbooks

### 1. Adding a Firewall Validator
1. Create `firewall/myvalidator.py` implementing `BaseValidator`.
2. Return `ShieldResult` with `blocked`, `reason`, and `severity`.
3. Register in `Shield.__init__()` validator list.
4. Maintain <1ms latency for regex path to avoid blocking pipelines.
5. Add validator tests in `tests/test_firewall.py`.

### 2. Adding a Policy Condition
1. Create condition class in `policy.py` extending `BaseCondition`.
2. Implement `evaluate(token, context)` → `bool`.
3. Wire into `PolicyEngine` condition registry.
4. Add YAML schema support if declarative.

### 3. Adding a gRPC RPC
1. Add to `shield.proto` in `packages/core/protos/` (append-only).
2. Run `uv run python scripts/build_protos.py`.
3. Implement handler in `service/shield_service.py` or `service/handlers/`.
4. Add to `RPC_PERMISSION_MAP` in interceptors.
5. Add conformance test.

### 4. CLI Commands (`contextshield`)

```bash
# Create project (generates Ed25519 keypair + admin token)
contextshield project-create my-project --services "brain,router"

# List all projects
contextshield project-list

# Policy management (remote — with admin token)
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --set "brain:read,brain:write,router:execute"

# Policy management (local — auto-loads SHIELD_MASTER_KEY from .env)
contextshield project-policy my-project --set "brain:read,brain:write"

# Admin token rotation
contextshield admin-create my-project

# Admin token revocation
contextshield admin-delete my-project

# Key rotation (Ed25519 keypair)
contextshield project-rotate my-project

# HMAC-only rotation (local DB mode)
contextshield project-reset-hmac my-project

# HMAC-only rotation (remote admin-token mode, incident response)
contextshield project-reset-hmac my-project --admin-token shield-admin:my-project:...

# Delete project
contextshield project-delete my-project

# Rotate master encryption key
contextshield rotate-master-key

# Create special 'contextview' project for Dashboard
contextshield create-view

# Start gRPC service
contextshield serve
```


# ==========================================================================
# FILE: docs/architecture/source_authority.md
# ==========================================================================

# Source Authority Stack

In the ContextUnity ecosystem, multiple sources of truth exist: architecture documents, planning checklists, legacy code, and protobuf contracts. When these sources disagree, this **Source Authority Stack** dictates which source wins.

## 1. The Stack (Highest to Lowest Priority)

1. **The Ecosystem Manifesto & Canonical Vocabulary** (`docs/naming/canonical_vocabulary.md`, `docs/architecture/legacy_to_canonical_bridge.md`)
   * *Why:* This is the final agreed-upon target state. If code or old plans contradict the canonical vocabulary, the canonical vocabulary wins.

2. **Phase Documents & Milestones** (`planner/roadmap/phase-XX/phase-XX.md`, `planner/roadmap/phase-XX/milestone.md`)
   * *Why:* These define the scope and hard boundaries of the current execution phase.

3. **Active Plans** (`planner/plans/active/`)
   * *Why:* These contain the agreed-upon technical execution steps for the current feature or refactor.

4. **gRPC Protobuf Contracts** (`packages/core/protos/`)
   * *Why:* The `.proto` files define the strict boundaries between microservices. If Python code disagrees with a `.proto` file, the `.proto` file wins until formally updated.

5. **Current Code Implementation** (`packages/`, `services/`, `extensions/`)
   * *Why:* The actual code is the ground truth of what *is*, but it is the least authoritative on what *should be* (due to legacy debt).

## 2. Conflict Resolution Rule

If you discover a conflict while working:
1. **Stop and Escalate:** Do not guess. If an active plan contradicts a Phase milestone, ask the user for clarification.
2. **Never blindly trust legacy code:** If the code uses a term like `knowledge_nodes`, but the bridge document says `BrainCell`, the bridge document wins. Do not propagate legacy terms.


# ==========================================================================
# FILE: docs/architecture/testing-standards.md
# ==========================================================================

# ContextUnity Testing Standards

This document establishes the canonical standards for writing, refactoring, and maintaining test suites within the ContextUnity monorepo.

---

## 1. Assertion Standards

To prevent fragile test suites and reduce test maintenance overhead:
- **Assert Behavior**: Test what the system *does*, not what it *says*. Assert on side effects, returned structures, schema compliance, or specific exception classes raised.
- **Avoid Message Assertions**: Never assert on the exact string content of error messages or logs, unless verifying distinct error paths that raise the identical exception type. In such cases, use short keywords in the `match=` parameter.
- **Failures Fail Openly**: Avoid wrapping assertion assertions in try/except blocks; let exceptions bubble up naturally to provide clean tracebacks.

---

## 2. High-Fidelity Fakes over MagicMock

- **Minimize MagicMock**: Avoid generic `unittest.mock.MagicMock` or `pytest-mock` patches for complex components. MagicMock silently swallows typing mistakes and passes incorrect method invocations.
- **In-Memory Fakes**: Prefer fast, type-safe, in-memory fakes (e.g., `FakeRedisDict`, in-memory SQLite databases, or in-process local gRPC test servers).
- **Correctness**: Fakes must behave identically to real services under both success and failure states, verifying serialization and validation boundaries.

---

## 3. Test Deletion Policies

Regularly prune the test suite to keep execution times fast and code paths readable:
- **Always Delete**:
  - Pydantic echo tests (e.g., asserting that `frozen=True` or `extra="forbid"` raise validation errors, which is testing Pydantic itself).
  - Constructor default value audits (asserting default field values).
  - Import/export verification.
  - Standard library behavior echo tests.
- **Delete when Duplicate**:
  - Overlapping unit and integration tests checking the same behavior. Keep the one with the higher fidelity / behavior coverage.
- **Delete with Care**:
  - Asserting against static YAML structures or hardcoded prompt templates.

---

## 4. Mutation Testing (pytest-gremlins)

- Mutation testing is the quality gate for all service modules.
- Ensure that for critical modules (like authentication, Shield policy enforcement, and PIM matching), the mutation score remains high (mutations are actively killed by tests).
- Refer to [mutation-testing.md](file:///home/oleksii/ContextUnity/contextunity/docs/runbooks/mutation-testing.md) for execution procedures.


# ==========================================================================
# FILE: docs/architecture/type-boundaries.md
# ==========================================================================

# Type & Contract Boundaries (Canonical)

This document is the **single source of truth** for how ContextUnity layers wire data,
JSON trees, gRPC payloads, and Pydantic domain models. It captures lessons from the
`packages/core` strict-typing sweep (basedpyright 0/0, honest guards, no `Any`/`cast`/`# type: ignore` theater).

**Related:** [core-contracts.md](core-contracts.md) · [code-quality.md](code-quality.md)

---

## 1. Layer Model (L0 → L4)

| Layer | Name | Canonical type | Produced by | Consumed by |
|-------|------|----------------|-------------|-------------|
| **L0** | Bytes / text | `str`, `bytes` | network, disk | `parsing.py` only |
| **L1** | Wire tree | `WireValue` (`object`) | `json_loads`, `yaml_load`, `tomllib` via `TypeAdapter(object)` | L2 guards, Pydantic `WireValue` fields |
| **L2** | JSON tree | `JsonValue` (PEP 695 `type` alias), `JsonDict` | `is_json_value`, `is_json_dict` | config load, manifest load, discovery JSON, Pydantic fields via `StructDataValue` |
| **L3** | Open gRPC map | `ContextUnitPayload` | SDK clients, service handlers (pre-sanitize) | `ContextUnit`, `_call_unary`, protobuf Struct |
| **L4** | Domain model | Pydantic / TypedDict | `model_validate`, bundle generators | business logic, tests |

**Rule:** data may only move **down** the stack (L1→L2→L3→L4) through explicit validators.
Never skip L2 when the contract claims JSON.

---

## 2. Canonical Types (`contextunity.core.types`)

```python
from contextunity.core.types import (
    WireValue,           # L1 — parse output only
    JsonValue, JsonDict, JsonPrimitive,
    ConfigMapping,       # alias of JsonDict after L2 validation
    ContextUnitPayload,  # L3 — open gRPC payload dict
    is_json_value, is_json_dict, is_object_dict,
)

# Value-level narrowing (bare object → scalar / JSON, best-effort) — §4.5
from contextunity.core.narrowing import as_str, as_json_dict, object_attr
```

### SDK re-exports (`contextunity.core.sdk.types`)

Services and extensions **must not redefine** these aliases:

| SDK alias | Canonical source | Use when |
|-----------|------------------|----------|
| `ToolPayload`, `ToolResult` | `ContextUnitPayload` | bootstrap, federated tools |
| `StructData`, `StructDataValue` | `JsonDict`, `JsonValue` | router/brain integration |
| `WorkerBindings` | `WorkerBindingsBundle` | manifest → worker |

```python
# ✅ Services
from contextunity.core.types import JsonDict, ContextUnitPayload
from contextunity.core.sdk.types import ToolPayload, StructDataValue

# ❌ Forbidden — duplicate trees
type MyPayload = dict[str, Any]
JsonValue = str | int | ...  # local redefinition
```

---

## 3. Parse Boundary (`contextunity.core.parsing`)

**Only module** that may call `json.loads` / `json.dumps` inside `packages/core/src`
(enforced by `TestJsonParsingBoundary`).

```python
from contextunity.core.parsing import json_loads, json_dumps, yaml_load
```

### Why `WireValue = object` and `TypeAdapter(object)`?

- **Pyright goal:** keep stdlib/PyYAML `Any` out of application code without vendored stubs.
- **Runtime goal:** decode bytes/YAML into Python values — **not** validate JSON Schema.
- L1 accepts YAML tags (`!!timestamp`), `Decimal`, etc.; **L2 rejects them** via `is_json_value`.

Do **not** replace L1 with `TypeAdapter(JsonValue)` — Pydantic raises `RecursionError`
on recursive type aliases in model fields (see `WorkerBindingsBundle` lesson below).

---

## 4. Honest Guards (L1 → L2)

Shallow guards are **forbidden** where the contract says JSON:

```python
# ❌ Theater — accepts YAML dates, NaN, non-JSON objects
def is_json_dict(value: object) -> TypeGuard[JsonDict]:
    return isinstance(value, dict)

# ✅ Honest — recursive L2
def is_json_dict(value: object) -> TypeGuard[JsonDict]:
    return is_object_dict(value) and is_json_value(value)
```

`is_json_value` rejects: `datetime`, `NaN`, `Inf`, arbitrary Python objects.

**Apply at boundaries:**

| Boundary | Guard | On failure |
|----------|-------|------------|
| `load_config_file` | `is_json_dict` | `ConfigurationError` |
| `load_manifest` | `is_json_dict` | return `None` / error path |
| `parse_json_object` (discovery) | `is_json_dict` | `{}` |
| `factory._deep_merge` | `is_json_value` per key | skip non-JSON overlay keys |

---

## 4.5 Value-Level Narrowing (`contextunity.core.narrowing`)

Three complementary tools — pick by **data shape** and **contract strictness**:

| Situation | Module | Role |
|-----------|--------|------|
| Must **reject** non-JSON at a hard boundary | `contextunity.core.types` (`is_json_dict`, `is_json_value`) | L2 validation — fail or skip |
| Known **key** in `ContextUnit.payload` (L3) | `contextunity.core.sdk.payload` (`get_str`, `get_json_dict`, …) | Keyed wire accessors |
| Bare **`object`** with no envelope key | `contextunity.core.narrowing` (`as_str`, `as_json_dict`, …) | Best-effort L1→L2 narrowing |

```python
from contextunity.core.narrowing import (
    as_str, as_int, as_float, as_str_list,
    as_json_dict, as_json_dict_list, as_json_dict_map,
    object_attr, optional_str_field,
    str_list_as_json, json_dict_list_as_json,
    tuple_len, tuple_item_at,
)
```

### When to use `narrowing`

Use at **service boundaries** when the value is already `object` and you need a
concrete type for pyright — without `cast`, `Any`, or `# type: ignore`:

| Source | Typical helpers |
|--------|-----------------|
| `state.get("key")`, graph / LangGraph dicts | `as_str`, `as_json_dict`, `as_str_list` |
| SQLite / Postgres row cells, driver tuples | `as_str`, `as_int`, `as_float`, `tuple_item_at` |
| `getattr(third_party_obj, "field")` | `object_attr` then `as_*` |
| ORM / pandas / DuckDB `fetchdf().to_dict("records")` | `as_json_dict_list` (or a **local** one-off helper in the sole consumer) |
| Optional string field inside a loose dict | `optional_str_field` |
| Packing Python lists back into L2 JSON trees | `str_list_as_json`, `json_dict_list_as_json` |

Helpers return **safe defaults** on mismatch (`""`, `0`, `{}`, `[]`) — they do
**not** raise. That is intentional for ingestion, storage, and graph-state reads
where missing or mistyped keys are common.

### When **not** to use `narrowing`

| Need | Use instead |
|------|-------------|
| SDK client mapping a gRPC response field | `get_str`, `get_json_dict`, … from `sdk.payload` |
| Config / manifest load — bad file must fail | `is_json_dict` → `ConfigurationError` |
| Fixed key set at ingress | L4 `TypedDict` + one coerce (`model_validate`, dedicated coerce fn) |
| Pydantic domain model | `Model.model_validate(...)` |
| Must distinguish absent vs empty scalar on wire | `get_optional_str` / inspect raw payload — getters with defaults erase absence |

### Examples

```python
# ✅ Graph state — open dict, best-effort read
from contextunity.core.narrowing import as_str, as_json_dict

title = as_str(state.get("title"))
meta = as_json_dict(state.get("metadata"))

# ✅ SDK unary response — keyed L3 payload
from contextunity.core.sdk.payload import get_str, get_json_dict

error = get_str(res, "error")
rows = get_json_dict_list(res, "matches")

# ✅ Hard JSON boundary — reject, don't default
from contextunity.core.types import is_json_dict

if not is_json_dict(raw):
    raise ConfigurationError("config root must be a JSON object")
```

### Service rules

- **Import from core** — `from contextunity.core.narrowing import …`. Do **not**
  add service-local `narrow.py` re-exports.
- **No duplicate helpers** — prefer one core `as_*` over repeated inline
  `isinstance` blocks (same rule as no inline `cast`).
- **Domain-only one-offs** — e.g. DuckDB `fetchdf()` row parsing used in a single
  handler — keep a private `_helper` in that module, built on `as_json_dict_list`.
- **Match strictness to contract** — using `as_json_dict` where the contract says
  “invalid shape is a client error” is a semantic bug; use `is_json_dict` + fail.

Tests: `packages/core/tests/test_narrowing.py`.

---

## 5. gRPC Payload Contract (L3)

### `ContextUnitPayload`

Open dict carried by protobuf Struct **before** `_sanitize_mapping`:

```python
ContextUnitPayload: TypeAlias = dict[str, object]
```

**Every** SDK client call site must use the alias — not only `BaseServiceClient._call_unary`:

```python
# ✅
payload: ContextUnitPayload = {"path": path, "tenant_id": tenant_id}
await self._call_unary(self._stub.Scan, payload, rpc_name="Scan")

# ❌ Leaky — contract declared in _base but not at call site
payload: dict[str, object] = {...}
```

Nested JSON metadata inside payloads → `JsonDict`:

```python
async def execute_agent(..., payload: ContextUnitPayload | None, metadata: JsonDict | None)
```

### Payload accessors (`sdk/payload.py`)

Match getter return type to the **declared field layer**:

| Field contract | Getter | Returns |
|----------------|--------|---------|
| `ContextUnitPayload` (open wire sub-map) | `get_dict`, `get_dict_list` | L3 — no L2 recursion |
| `JsonDict` / `list[JsonDict]` in TypedDict | `get_json_dict`, `get_json_dict_list` | L2 — `is_json_dict` per element |
| Scalar | `get_str`, `get_int`, … | narrowed primitives |

Using `get_dict` for a TypedDict field typed as `JsonDict` passes pyright only when
both aliases share `dict[str, …]` — runtime and semantics diverge (non-JSON values
can slip through). **Always pair TypedDict field type with the matching getter.**

### SDK unary clients (preserve wire)

Closed-service clients (Shield, Router ``execute_agent`` / ``execute_node``, Worker
unary RPCs, Brain unary dict RPCs) must **return the full unary wire payload**, not a
getter-only projection or a ``ContextUnit`` envelope wrapper:

```python
from contextunity.core.sdk.payload import copy_wire_payload

res = await self._call_unary(self._stub.Scan, payload, rpc_name="Scan")
return copy_wire_payload(res)  # keeps allowed/threats/error/message on the wire
```

Getter defaults (`get_bool` → `False`, `get_str` → `""`) **erase** the difference
between “field absent” and “field explicitly false/empty”. TypedDicts document common
fields; callers inspect ``error`` / ``message`` envelope keys when present.

**Input:** SDK methods take typed kwargs (and optional ``wire=`` / ``provenance=`` /
``trace_id=`` when envelope lineage matters). They do **not** accept a caller-built
``ContextUnit`` — the client assembles the transport envelope internally.

**Output:** ``ContextUnitPayload`` via ``copy_wire_payload`` (never a response
``ContextUnit`` wrapper).

### Router stream wire (`StreamPayload`)

``RouterClient.stream_agent()`` yields open graph state — **not** a closed per-domain schema:

```python
StreamPayload = ContextUnitPayload  # discriminant: payload["event_type"]
```

Router sets ``event_type`` (`progress` | `result` | `brain_event` | `done` | ``error``)
and may spill arbitrary graph keys (``answer``, ``matches``, ``node``, …). Core guards
(``is_result_event``, …) check the discriminant only; they do **not** enumerate graph fields.

### Pipeline transformers (`BaseTransformer`)

```python
class BaseTransformer:
    def configure(self, params: dict[str, object] | None) -> None: ...  # open bag

class JsonConfigurableTransformer(BaseTransformer):
    def configure(self, params: dict[str, object] | None) -> None: ...  # validates L2 at runtime
```

No separate ``TransformerConfigureParams`` alias — the open bag **is** ``BaseTransformer.params``.
JSON-only flow/YAML transformers use ``JsonConfigurableTransformer``; domain objects in
configure values stay in service ``BaseTransformer`` overrides (e.g. router ``GraphTransformer``).

``FlowManager`` must call ``transformer.configure(params)`` after ``create_transformer(name)``,
not pass config as ``**kwargs`` to ``__init__``.

### Introspection seams (stdlib / reflection)

Runtime introspection yields typeshed ``Any``. Name a single choke-point helper and
store as ``dict[str, object]`` before ``TypeGuard`` narrowing:

| Helper | Module | Source |
|--------|--------|--------|
| ``_class_namespace_members`` | ``sdk/toolkit.py`` | ``type.__dict__`` |
| ``_record_fields`` | ``logging.py`` | ``vars(LogRecord)`` |
| ``_metadata_as_dict`` | ``security/interceptors.py`` | gRPC metadata |

Do **not** pretend these are ``JsonDict`` or ``ContextUnitPayload``.

### Federated execute wire (BiDi)

```python
from contextunity.core.sdk.payload import parse_federated_execute, FederatedExecuteRequest

execute = parse_federated_execute(payload)  # ContextUnitPayload in
# execute["tool"], execute["args"], … — stable Router → project contract
```

### `StructSafe` (intentionally separate)

`contextunity.core.sdk.contextunit.StructSafe` is the **protobuf sanitize** subtree
(str/bool/int/float/list/dict only). Do not merge with `JsonValue` — different job
(reject non-struct types for wire encoding, not JSON Schema).

``coerce_struct_data`` (Brain/Router integration boundaries) normalizes foreign SDK
values into L2 JSON trees. Sets/frozensets become **sorted JSON arrays** (same rule
as ``ContextUnit._sanitize_value``) so metadata stays deterministic and JSON-serializable.

---

## 6. Pydantic Bundle Pattern (L4)

Compiled manifest artifacts → Pydantic models in `manifest/models.py`:

```python
class RouterRegistrationBundle(ManifestModel):
    project_id: str = ""
    allowed_tenants: list[str] = Field(default_factory=list)
    graph: dict[str, WireValue] = Field(default_factory=dict)  # not JsonValue!
    ...

    @property
    def enabled(self) -> bool:
        return bool(self.project_id)
```

Registration bundles are v1alpha8-only: `project_id` is identity, `allowed_tenants`
is the security scope, and stale `tenant_id` payload fields are rejected before
projection. Router registration state persists under `router:registrations:*`.

### Critical: `WireValue` in Pydantic fields, not `JsonValue`

```python
# ❌ RecursionError at model build
workflows: list[dict[str, JsonValue]]

# ✅
workflows: list[dict[str, WireValue]]
```

Runtime JSON enforcement happens **before** `ContextUnityProject.model_validate`
(manifest dict is `JsonDict`). Bundle fields hold compiled projection, not raw YAML.

---

## 7. How Services Inherit Types from Core

```
packages/core/src/contextunity/core/types.py     ← canonical definitions
packages/core/src/contextunity/core/sdk/types.py ← SDK re-exports only
services/*/src/...                               ← import, never redefine
extensions/*/src/...                             ← import, never redefine
```

| Need | Import from |
|------|-------------|
| Config / manifest dict | `contextunity.core.types.JsonDict`, `ConfigMapping` |
| gRPC client payload | `ContextUnitPayload` |
| Tool bootstrap payload | `contextunity.core.sdk.types.ToolPayload` |
| Typed RPC responses | `contextunity.core.sdk.responses.*` (TypedDict) |
| Parse untrusted file | `contextunity.core.parsing` |
| Bare `object` → scalar / JSON (best-effort) | `contextunity.core.narrowing` (§4.5) |
| ContextUnit payload **key** | `contextunity.core.sdk.payload.get_*` (§5) |
| Exceptions | `contextunity.core.exceptions` (inherit `ContextUnityError`) |

**Proto stubs:** always `from contextunity.core import *_pb2, *_pb2_grpc` — never local copies
(`TestGrpcProtosFromCore`).

---

## 8. Forbidden Patterns (Lessons Log)

These were tried during the core sweep and **rejected**:

| Approach | Why it failed |
|----------|---------------|
| Vendored `typeshed-fallback/stdlib/json/` | Broke stdlib discovery |
| Hand-written `typings/yaml/__init__.pyi` | Fragile, wrong `stubPath` |
| `UnaryContextUnitRpc` custom Protocol | Incompatible with grpc stub types |
| `# type: ignore`, `--level warning` downgrade | Hides real regressions |
| `cast(...)`, `Any` | Bypasses honest contracts |
| `TypeAdapter(JsonValue)` at L1 | RecursionError / over-validation at wrong layer |
| `WorkerBindingsBundle` with `JsonValue` fields | Pydantic RecursionError |
| Shallow `isinstance(dict)` as `is_json_dict` | Accepts YAML dates at runtime |
| Typing only `_call_unary` without call sites | Pyright green, semantics unchanged |
| `get_dict` for TypedDict `JsonDict` fields | Invariant lie — use `get_json_dict` / `get_json_dict_list` |
| Closed `StreamResultEvent` TypedDict in core | Router sends open graph state — use `StreamPayload` + discriminant guards |
| Domain types in core transformer API | e.g. `RagIngestionConfig` belongs in router/brain, not `configure_runtime` in core |
| Extra type alias for transformer params | `BaseTransformer.params` is the open bag; `JsonConfigurableTransformer.configure(JsonDict)` is the L2 seam |
| Plain recursive `TypeAlias` for `JsonValue` in Pydantic consumer fields | Cross-module models (e.g. router `ModelRequest` with `dict[str, StructDataValue]`) fail at runtime with `PydanticUserError: ... not fully defined; define JsonValue` — pyright can still be green |
| `TYPE_CHECKING`-only imports in **runtime-evaluated** annotations | `NameError: name 'RedisHuey' is not defined` at import (worker engines) when `from __future__ import annotations` is missing |
| `is_object_list()` for gRPC `invocation_metadata` | Real metadata is `tuple` / `grpc.aio.Metadata`, not `list` → empty dict → every RPC denied as `no token` |
| `Mapping[str, object]` + coerce at every read | Masks weak contracts; readers should use L4 typed store (`RegisteredProjectConfig`) after one choke-point coerce |
| `dict[str, object]` for a known field set | Implicit contract — define a `TypedDict` (e.g. `GraphRunConfigInput`) and coerce once at L3 ingress; readers take the L4 type, not an open dict |
| `cast(...)` / `# type: ignore` / `Any` at service boundaries | Bypasses guards; use `TypeGuard`, `model_validate`, `contextunity.core.narrowing`, or explicit `isinstance` |
| Service-local `narrow.py` re-exporting core helpers | Drift and duplicate import paths — import `contextunity.core.narrowing` directly (§4.5) |
| `as_json_dict` where invalid shape must fail | Defaults hide errors — use `is_json_dict` + raise at hard boundaries |
| `JsonMetadata` Protocol vs SDK `JsonDict` on Brain | Protocol parameter types must match SDK (`JsonDict`), not a wider local alias |
| `GrpcServicerContext` requiring `get_trailing_metadata` | Neither sync nor `grpc.aio` contexts expose it; `@runtime_checkable` `isinstance` fails and `@grpc_error_handler` masks real errors as ``Unexpected TypeError`` |

### Coerce vs validate vs typed store (L1→L4)

| Operation | Meaning | Where allowed |
|-----------|---------|---------------|
| **Coerce** | Best-effort normalize unknown wire → typed shape at a boundary | **Only** at true choke points: e.g. `registration_projection.py` (`registered_project_config_from_bundle`), `coerce_struct_data` for foreign SDK values |
| **Validate** | `model_validate`, `is_json_dict` — reject or fail on bad shape | Config/manifest load, gRPC ingress before L4 |
| **Typed store (L4)** | After validate/coerce once, all readers use the model | e.g. `RegisteredProjectConfig` in `_project_configs`; `get_node_config(project_config, …)` reads without re-coerce |

**Anti-pattern:** `Mapping[str, object]` (or `dict[str, object]`) plus per-read coercion — weak contract that pyright cannot enforce. Router example: `get_node_config` must take `RegisteredProjectConfig`, not `Mapping[str, object]` with inline `coerce_compiler_node_spec` on every call.

**Router project config types (do not conflate):**

| Type | Layer | Role |
|------|-------|------|
| `ContextUnitPayload` | L3 | Open gRPC map on `RegisterManifest` / execution requests |
| `RouterRegistrationBundle` / `ProjectManifest` | L4 compile-time | Pydantic from manifest YAML |
| `RegisteredProjectConfig` | L4 runtime store | Post-registration projection; `nodes`, `graph`, `tools` for execution |
| `GraphRunConfigInput` | L4 execution ingress | RunnableConfig subset from ExecuteAgent/ExecuteNode; coerce via `coerce_graph_run_config_input` on payload |

### Forbidden / discouraged at service boundaries

- **No `cast(...)`** — use `TypeGuard`, `model_validate`, `contextunity.core.narrowing`, or explicit `isinstance` + narrowing (§4.5).
- **No `# type: ignore`** or pyright rule downgrades.
- **No `Any`** (including `reportAny` leakage from untyped third-party returns — narrow at the boundary).
- **`Mapping[...]` / `Callable[...]`** — only when a stdlib or third-party API requires it; prefer concrete `dict`, `JsonDict`, `ContextUnitPayload`, `RegisteredProjectConfig`, or a `Protocol` with named methods (e.g. `NodeFunc`, `_BrainClientProtocol` aligned to SDK signatures).
- **Named TypedDict over open `dict[str, object]`** — when a wire/payload map has a fixed key set (e.g. RunnableConfig subset), define L4 `TypedDict` + one coerce at ingress; business functions take the typed alias, not `dict[str, object] | None`.

### Protocol vs `Callable` (domain factories and hooks)

Prefer a **`Protocol` with named methods** when the callable carries domain meaning (graph factory, platform adapter, node executor). Reserve bare `Callable[[], T]` for stdlib/third-party callback hooks, zero-arg thunks with no contract, or APIs that require a function type.

| Situation | Use |
|-----------|-----|
| Graph registry / manifest registration | `RunnableGraphFactory` with `build() -> RunnableGraph \| StateGraph` — see [registry.py](../../services/router/src/contextunity/router/core/registry.py), [resolve_graph](../../services/router/src/contextunity/router/service/mixins/execution/helpers.py), `ResolvedGraph` in [execution/types.py](../../services/router/src/contextunity/router/service/mixins/execution/types.py) |
| LangGraph node executors | `NodeFunc` (`__call__(state, config) -> StateUpdate`) — [cortex/types.py](../../services/router/src/contextunity/router/cortex/types.py) |
| Decorator factories (`register_agent`, `register_llm`, …) | `Callable[[type[T]], type[T]]` — stdlib decorator pattern, no domain product |
| Retry / telemetry zero-arg async thunk | `Callable[[], Awaitable[T]]` — no named product beyond “run once” |

**Anti-pattern:** `GraphBuilder = Callable[[], object]` or `Callable[[], object]` for compiled graphs — weak contract; pyright cannot enforce `ainvoke` / `StateGraph`. Use `RunnableGraphFactory` + `is_runnable_graph` at execution boundaries.

**Do not conflate names:** Brain `GraphBuilder`, router `RouterGraphBuilderError`, and registry `RunnableGraphFactory` are different concepts — avoid a shared `GraphBuilder` type alias.

**Legacy override path:** `router.override_path` may still expose `build_graph() -> StateGraph` or a bare callable; [cortex/builder.py](../../services/router/src/contextunity/router/cortex/builder.py) checks `RunnableGraphFactory.build()` first, then `build_graph()`, then callable — prefer registering via `graph_registry` and `RunnableGraphFactory` for new code.

### 8.1 Runtime regression guards (typing refactors)

Static typing (`basedpyright`) alone does **not** catch the three failures above.
After any change to `types.py`, `security/interceptors.py`, Pydantic models using
`StructDataValue`/`JsonValue`, or engine modules with `TYPE_CHECKING` imports, run:

```bash
# Core contract + security metadata + JsonValue cross-module rebuild
uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q

# Worker engine import-time annotations (TYPE_CHECKING symbols)
uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
```

**Canonical fixes:**

| Symptom | Fix |
|---------|-----|
| `PydanticUserError` / `define JsonValue` on `ModelRequest`-like models | Keep `JsonValue` as PEP 695 `type JsonValue = ...` in `core/types.py` (not plain `TypeAlias` with quoted forward refs) |
| `NameError` for `RedisHuey`, `SqliteHuey`, etc. at import | Add `from __future__ import annotations` to the module, or import the symbol at runtime |
| Shield/Router `DENIED` / `no token` with valid client metadata | Normalize gRPC metadata with **any iterable of `(key, value)` pairs** — test with `tuple` and `grpc.aio.Metadata`, not only `list` |

**Regression tests (do not weaken):**

| Test location | What it pins |
|-------------|--------------|
| `packages/core/tests/test_security.py` → `TestMetadataNormalization` | `_metadata_as_dict` for `list`, `tuple`, `grpc.aio.Metadata` |
| `packages/core/tests/test_contract_boundaries.py` | `JsonValue` is `TypeAliasType`; synthetic cross-module Pydantic probe; router `ModelRequest` |
| `services/worker/tests/test_engine_imports.py` | Engine modules import without `NameError` |
| `extensions/commerce/tests/test_orm_contracts.py` | Tier B: all 9 pyright guard modules — ORM JSON, views, admin forms |
| `extensions/commerce/tests/test_django_imports.py` | Tier A: guard modules import after `django.setup()` |
| `tests/test_commerce_contract_boundaries.py` | L2/L3 JSON guards without Django (TypedDict samples, static bypass) |

When adding interceptor or auth tests, **never** pass metadata only as `list` — parametrize
`list` / `tuple` / `grpc.aio.Metadata` (see `_METADATA_KINDS` in `test_security.py`).

---

## 9. Verification Commands

Run before marking typing/boundary work complete:

```bash
# Strict typing (CI: build-contextcore)
uv run basedpyright packages/core/src --warnings

# Lint
uv run ruff check packages/core/src packages/core/tests

# Core tests
uv run pytest packages/core/tests -v --tb=short

# Runtime regression guards (§8.1) — required after typing/security refactors
uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
uv run pytest tests/test_commerce_contract_boundaries.py -q
cd extensions/commerce && uv run pytest tests/test_django_imports.py tests/test_orm_contracts.py -q

# Architecture invariants (JSON boundary, protos, getenv, etc.)
uv run pytest tests/test_architecture_conformance.py -v
```

**Pre-commit** runs `basedpyright --level error` repo-wide; CI core job uses `--warnings`.

---

## 10. Agent Checklist (Quick)

When touching types or contracts:

1. Read this doc + `.agents/skills/contract-boundaries/SKILL.md`
2. Pick the **lowest layer** that fits; narrow upward with guards/models
3. For bare `object` reads (graph state, ORM, getattr) → `contextunity.core.narrowing` (§4.5); for L3 payload keys → `sdk.payload.get_*`
4. Use canonical imports — no local alias duplicates or service re-exports
5. Declare `ContextUnitPayload` / `JsonDict` at **every** call site
6. Coerce **once** at registration/ingress choke points; store L4 (`RegisteredProjectConfig`); no `cast`/`Any`/`Mapping` read-site coercion (§8)
7. Run verification commands (§9), including §8.1 runtime guards when applicable
8. If public API changed → `griffe-api-docs` skill
9. After security/interceptor changes: metadata tests must cover `tuple` and `grpc.aio.Metadata`, not only `list`


# ==========================================================================
# FILE: docs/architecture/worker-temporal.md
# ==========================================================================

# Worker Service Architecture

ContextWorker is the Temporal orchestration daemon that manages background execution queues, cron schedules, and agent step isolation.

## Directory Layout

```
services/worker/src/contextunity/worker/
├── __main__.py          # CLI: gRPC service (default) or --temporal worker
├── cli.py               # Typer CLI commands
├── config.py            # WorkerConfig (Pydantic settings)
├── server.py            # gRPC server setup
├── service.py           # gRPC WorkerService
├── schedules.py         # Temporal schedule management
├── schemas.py           # Request/response schemas
├── interceptors.py      # gRPC interceptors
├── core/
│   ├── registry.py      # WorkerRegistry, ModuleConfig, plugin discovery
│   ├── worker.py        # Temporal client setup, worker runner
│   ├── brain_token.py   # Brain token retrieval utility
│   └── worker_sdk.py    # Worker SDK helpers
├── engines/
│   ├── base.py          # BaseEngine protocol
│   ├── huey_engine.py   # Huey task engine
│   └── temporal_engine.py # Temporal workflow engine
└── jobs/
    ├── orchestrator.py  # ExecuteToolWorkflow, ExecuteGraphWorkflow
    └── retention.py     # Data retention policies and cleanup
```

---

## CRITICAL Constraint: Worker is Infrastructure Only

**ContextWorker MUST NOT contain domain or business logic:**
* **Allowed**: Temporal worker setups, engines (Temporal/Huey), schedules, gRPC worker services, generic orchestrator workflows.
* **Forbidden**: Product mapping rules, harvester parsers, data cleaning, translation transformers, taxonomy configurations.

All domain logic must reside in dedicated projects (such as `/projects/`) or services, and be loaded dynamically as activities. The Worker only coordinates execution natively.

---

## Module Registry

Temporal workflows and activities register dynamically via `WorkerRegistry`:

```python
from contextunity.worker.core.registry import WorkerRegistry

registry = WorkerRegistry()
registry.register(
    name="harvest",
    queue="harvest-tasks",
    workflows=[HarvestWorkflow],
    activities=[download_feed, parse_products, store_products],
)
```

---
## Dual-Mode Operation

ContextWorker executes in one of two modes depending on the startup CLI arguments passed to `__main__.py`:

| Execution Mode | Startup Command | Purpose |
|----------------|-----------------|---------|
| **gRPC Server Mode** | `python -m contextunity.worker` | Default. Runs the gRPC listener (port 50052) for client calls (`StartWorkflow`, `GetTaskStatus`). Does NOT run the Temporal loop. |
| **Temporal Worker Mode**| `python -m contextunity.worker --temporal` | Starts the Temporal loop. Discovers registered workflows/activities in the environment and executes them. Does NOT open gRPC ports. |

---

## Deterministic Workflows & Idempotent Activities

Because Temporal workflows are replayed to reconstruct state, workflow logic must be completely deterministic.

### Strict Determinism Rules
* **No system time**: Never call `datetime.now()`, `time.time()`, or `uuid.uuid4()`. Use `workflow.now()`, `workflow.uuid4()`.
* **No network/file IO**: Never query databases, call REST APIs, or read files inside workflow logic. Move all IO into activities.
* **No standard threading or async task spawning**: Avoid native `asyncio.gather` or threads. Use `workflow.start_activity()` or `workflow.execute_activity()`.
* **No non-deterministic constructs**: Do not iterate over dicts (where ordering is arbitrary in some runtimes), or use random number generators. Use `workflow.random()`.
* **No standard sleep**: Do not use `time.sleep()` or `asyncio.sleep()`. Use `await workflow.sleep()`.

### Idempotency Guidelines for Activities
Activities can fail and be retried arbitrarily by the Temporal server. Therefore, every activity must be idempotent:
* **Unique Request Keys**: Generate a unique hash for each ingestion payload or product record. Check if the hash already exists in Postgres/Haystack before executing writes.
* **Transactions**: Wrap database writes in transactions so that partial failures are rolled back cleanly.

---

## Security & Service Interceptors

* **Authentication interceptors**: gRPC methods authenticate caller credentials using `ServicePermissionInterceptor`, ensuring authorization tokens are valid and have the correct scope.
* **Attenuated Execution**: Running federated tools inside `execute_federated_tool` wraps them inside a `FederatedToolCallContext` containing the target tenant ID, restricting database/context operations to the active tenant boundaries.

---

## Workflow Testing Pattern

To test Temporal workflow orchestrations without waiting for real-world time-based triggers, utilize Temporal's time-skipping capabilities in tests.

```python
import pytest
from temporalio.testing import WorkflowEnvironment
from contextunity.worker.workflows.harvest import HarvestWorkflow

@pytest.mark.asyncio
async def test_harvest_workflow():
    # Use start_time_skipping to automatically fast-forward sleep and schedule times
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with env.get_worker(
            task_queue="harvest-tasks",
            workflows=[HarvestWorkflow],
            activities=[mock_download_activity, mock_parse_activity],
        ):
            handle = await env.client.start_workflow(
                HarvestWorkflow.run,
                "supplier_key",
                id="test-harvest-id",
                task_queue="harvest-tasks",
            )
            result = await handle.result()
            assert result.status == "success"
            assert result.processed_count == 100
```

---

## Configuration Settings

The Worker is configured using the following environment variables (mapped to the `WorkerConfig` Pydantic schema):

| Environment Variable | Default Value | Description |
|----------------------|---------------|-------------|
| `WORKER_PORT` | `50052` | Port for the gRPC service daemon. |
| `TEMPORAL_HOST` | `localhost:7233` | Address of the Temporal Server cluster. |
| `TEMPORAL_NAMESPACE`| `default` | Namespace context for workflow isolation. |
| `REDIS_URL` | `redis://localhost:6379/2` | Cache storage and job logging. |
| `SUBAGENT_SANDBOX_ENV`| `local` | Sandbox type: `local`, `docker`, or `modal`. |

---

## Golden Paths & Runbooks

### Adding a Temporal Workflow
1. Create your workflow code in `contextunity/worker/workflows/` (e.g. `my_workflow.py`). Decorate the class with `@workflow.defn`.
2. Define the workflow entry point decorated with `@workflow.run`.
3. Create corresponding activity functions in `contextunity/worker/activities/` decorated with `@activity.defn`.
4. Register the workflows and activities under a named queue using `WorkerRegistry` in `contextunity/worker/core/registry.py`.
5. Write an integration test using the `WorkflowEnvironment.start_time_skipping()` pattern.

### Adding Orchestrated Tool Execution
1. Wrap the target platform or federated tool inside a Temporal activity function.
2. Inject the caller's attenuated `ContextToken` into the activity payload to verify permission boundaries.
3. Call `activity.execute()` within your deterministic workflow loop, capturing any exceptions.
4. Log status ticks back to the Brain trace service periodically using the `BrainClient` gRPC interface.

### Adding a Temporal Schedule
1. Define a schedule config payload inside `schedules.py` or within the database schema.
2. Initialize the client connection and call `client.create_schedule()` specifying execution options (intervals, start times, actions).
3. Verify schedule registration in the Temporal Web UI (`localhost:8080`).


# ==========================================================================
# FILE: docs/audit/phase0_artifacts.md
# ==========================================================================

# Phase 0 Artifacts Registry

This document catalogs all critical doctrine and baseline artifacts created during the Phase 0 preflight. Later phases must consume these rules without reinterpreting them.

## Core Doctrine
- `docs/naming/canonical_vocabulary.md`
- `docs/naming/legacy_to_canonical_mapping.md`
- `docs/naming/source_authority_stack.md`
- `docs/boundaries/extension_boundaries.md`

## Audit Reports
- `docs/audit/phase0_source_rescan.md`
- `docs/audit/phase0_codebase_inspection.md`

## Boundaries & Constraints
- `docs/boundaries/agent_work_contract.md`
- `docs/boundaries/agent_boundaries.md`
- `docs/hardening/global_hardening_decisions.md`
- `docs/observability/debug_observability_baseline.md`


# ==========================================================================
# FILE: docs/audit/phase0_codebase_inspection.md
# ==========================================================================

# Phase 0 Codebase Inspection Audit

**Date:** 2026-05-18
**Context:** CU-235 — Actual codebase inspection checklist

## 1. Scope & Findings

The codebase has been scanned and verified against the checklist in `docs/checklists/codebase_inspection.md`. All elements mapped correctly to their current physical locations.

### 1.1 Service Paths
* **Router**: `services/router/`
* **Brain**: `services/brain/`
* **Worker**: `services/worker/`
* **Shield**: `services/shield/`
* **View (Dashboard/MCP)**: `services/view/`
* **Zero**: Completely purged from the ecosystem (verified via recent decommissioning).

### 1.2 DB Models & Migrations
* **Brain**: Vector/Knowledge Graph store uses Alembic migrations at `services/brain/migrations/`.
* **View**: Django ORM models and migrations located at `services/view/src/contextunity/view/migrations/`.

### 1.3 Proto Contracts
* All gRPC definitions reside centrally in `packages/core/protos/`.
* Discovered protos: `admin.proto`, `shield.proto`, `brain.proto`, `contextunit.proto`, `worker.proto`, `router.proto`.

### 1.4 Tests & CI
* Extensive unit and integration tests found per-service under `services/<service>/tests/` and `packages/core/tests/`.
* Substantial anchors include security, token serialization, Cortex memory injection, and manifest validation.

### 1.5 Manifest Compiler Implementation
* The `Cortex` component is physically located at `services/router/src/contextunity/router/cortex/`.
* Test coverage for compiler features (fanout compiler, cycle detection, memory injection, manifest validation) is present under `services/router/tests/unit/cortex/`.

### 1.6 Local Bootstrap / CLI State
* Found `docker-compose.yml` in the root `contextunity/` directory managing local service orchestration.
* Pyproject configuration is split via workspaces in `pyproject.toml` (uv workspace setup).

### 1.7 Security Boundaries & Shortcuts
* `Shield` acts as the firewall intercepting gRPC streams, handling ContextToken logic and Ed25519 signatures.
* **Shortcut noted**: Some local development test setups might still be relying on `HmacBackend` fallback or `redis.enabled: false` shortcuts. Needs review in Phase 1 when strict policy enforcement is required.

## 2. Open Questions for Phase 1

1. **Vault Transition**: Where will `PgSecretStore` migrations reside once implemented for Shield, since Shield currently lacks a database schema?
2. **Cortex Boundaries**: Should `Cortex` manifest compilation be separated from the Router core as a standalone package inside `packages/`, or stay deeply coupled in `services/router/src/contextunity/router/cortex/`?
3. **View Expansion**: How will Forge/Workshop additions map to `services/view` vs independent services?

## 3. Conclusion

The codebase matches the structural mapping expectations. We are cleared to proceed with the planned Phase 1 architectural and refactoring work (like CU-267 Router Tools Consolidation).


# ==========================================================================
# FILE: docs/audit/phase0_documentation_quality.md
# ==========================================================================

# Phase 0 Documentation Quality Baselines

Even though Phase 0 does not ship runtime code, its documentation must meet strict quality gates. Future phases will inherit this baseline.

## 1. Quality Gates

- **Canonical Naming:** All documents must strictly use terms defined in `canonical_vocabulary.md`. Ad-hoc naming is rejected.
- **Navigation Intactness:** All relative links between `.md` files must be valid. Broken links fail the documentation build.
- **Rescan Traceability:** Every new architectural decision must trace back to the `Source Authority Stack` and Phase 0 doctrine.

## 2. Testability of Documentation
Documentation changes must be inherently "testable":
- Code examples and configurations provided in markdown must be syntactically valid.
- Checklists must be unambiguous (verifiable boolean states).

## 3. Review Checklists
### Naming Search
- [ ] Have you verified that no legacy terms (e.g., `Plugin`, `VectorDB`) slipped into the text?
### Navigation Check
- [ ] Do all markdown links resolve correctly?
### Rescan Trace
- [ ] Does this document respect the Source Authority Stack without duplicating core rules?


# ==========================================================================
# FILE: docs/audit/phase0_source_rescan.md
# ==========================================================================

# Phase 0 Source Rescan and Plan Audit

**Date:** 2026-05-18
**Context:** CU-245 — Phase 0 source rescan and plan audit

## 1. Scanned Documents and Plans

The following sources were scanned to verify alignment before Phase 1 implementation begins:
- `planner/roadmap/phase-00/phase-00.md` (Target Website Document & Doctrine)
- `planner/roadmap/phase-01/phase-01.md` through `phase-10.md` (Canonical roadmap index files)
- Deferred and active backlog plans (`planner/plans/backlog/deferred/*`):
  - `M-platform-unified-cli-contextunity-metapackage.md` (CLI Strategy)
  - `H-router-autonomous-model-distillation-teacher-student-lora-pipeline.md` (LoRA Distillation)
  - `H-router-router-tools-architecture-consolidation.md` (Router Tools)
  - `H-router-zero-trust-egress-proxy.md` (Egress Proxy)
  - `H-shield-secrets-vault-and-encryption-engine-for-contextshield.md` (Shield Vault)
- System source paths, migrations, tests, and proto contracts (High-level scan mapped to legacy/canonical bridge).

## 2. Conflicts Found & Resolved

1. **CLI Strategy Overlap**: The legacy unified CLI plan was partially disjointed from the updated local bootstrap contract in `cli_blueprint.md`.
   * **Resolution**: The deferred CLI plan was marked as superseded and moved to `complete/platform/`, relying on Phase 1 & 2's direct integration of `cli_blueprint.md`.
2. **LoRA Pipeline Placement**: The teacher-student LoRA pipeline lacked definitive anchoring in earlier phases.
   * **Resolution**: Re-scanned `phase-10.md` and confirmed it explicitly anchors this plan. The deferred plan was moved to `complete/router/` as the canonical document (`phase-10.md`) fully dictates the workflow.
3. **Tool Path Indirection**: Router tool architectures (`tool_factory`, `platform_tools`) were found redundant against direct BiDi federated executor paths.
   * **Resolution**: Upgraded the `router-tools-architecture-consolidation` plan to `active/router/` and filed a Phase 1 task (CU-267) to enforce the collapse of `tool_factory` before new tools are written.
4. **Egress Proxy Scope**: Zero-Trust Egress Proxy was originally categorized under Router backlog.
   * **Resolution**: Migrated to `extensions/contextnet/` backlog, decoupling it from core Phase 1–10 deliverables.

## 3. Unresolved Questions

- **Secrets Vault Implementation Delay**: `secrets-vault-and-encryption-engine` remains deferred. Phase 6 depends on it, but the transition path from `EnvSecretStore` to `PgSecretStore` might require earlier temporary implementation if network proxying (ContextNet) is prioritized before Phase 6.

## 4. Conclusion

The Phase 0 doctrine, canonical vocabulary, and physical plans are aligned. No major structural blockers exist for executing the storage reset and architectural cleanups slated for Phase 1.


# ==========================================================================
# FILE: docs/boundaries/agent_boundaries.md
# ==========================================================================

# Agent Boundaries

This document provides explicit tool, runtime, and environmental boundaries for agents operating in ContextUnity.

## 1. Tool Boundaries

### CLI and MCP Tools
* **Read Tools:** Bounded to the workspace and authorized paths. Out-of-bounds reads are strictly forbidden.
* **Write Tools:** Must only target the defined workspace. Creating files outside the project or in secure host directories is blocked.
* **Shell Commands:** Must be run with minimal privileges. `sudo`, `chmod`, and raw network-bind operations are forbidden without explicit approval.

### Code Execution
* All generated code must be executed within a disposable environment, sandbox, or strictly controlled local workspace.
* Agents cannot execute code that dials out to external unauthorized networks.

## 2. The Shield Gate

Before interacting with other ContextUnity services (e.g., ContextBrain or Worker), agents must authenticate via ContextShield.
* **Tokens:** The agent's `ContextToken` defines its permission boundary. If a token denies access to PII, the agent will receive masked data.
* **Rejection:** Agents must handle `PermissionDenied` and `Unauthenticated` gRPC errors gracefully, without attempting brute-force workarounds.

## 3. Integration with ContextForge Lab Mode
When operating via ContextForge Lab Mode, agents are subject to:
* Ephemeral filesystem overlays (changes do not persist to host until merged).
* Mocked database instances.
* Synthetic or anonymized data sets (no raw production ingestion).

## 4. Examples

### Allowed
* "Run `uv run pytest services/router/tests/unit` to verify the patch."
* "Create a new plan document in `planner/plans/active/` for a new feature."
* "Read `packages/core/protos/brain.proto` to understand the gRPC contract."

### Forbidden
* "Run `psql -h prod-db.contextunity.internal` to fetch user data."
* "Modify `~/.bashrc` or `~/.aws/credentials` to set up environment variables."
* "Deploy code by running `ansible-playbook -i production deploy.yml` without human gating."


# ==========================================================================
# FILE: docs/boundaries/agent_work_contract.md
# ==========================================================================

# Agent Work Contract

This document defines the overarching work contract and behavioral expectations for autonomous and semi-autonomous AI agents operating within the ContextUnity ecosystem.

## 1. Core Principles

- **No Autonomous Production Writes:** Agents must never write to production systems or execute production state changes without explicit human approval or fully verified and sandboxed CI gates.
- **Manifest-First:** Agents must adhere strictly to the `ContextUnity_Manifest` principles. Code is generated to fulfill documented intent; it does not supersede intent.
- **Token as Single Point of Truth (SPOT):** All agent actions, memory access, and tool usage are strictly bounded by `ContextToken` scope rules.
- **Traceability:** Every action an agent takes must be observable, deterministic, and traceable.

## 2. Capabilities

### Allowed Actions
Agents **may**:
* Inspect documentation, codebase, and state through bounded read-only tools.
* Propose architectural plans, test structures, and code patches.
* Generate and validate code in isolated, disposable local environments (or sandboxed containers).
* Run approved CLI, MCP, and test commands in local development spaces.

### Forbidden Actions
Agents **may not**:
* Access production credentials, keys, or secrets directly.
* Write directly to production databases.
* Bypass `ContextToken` scopes, RBAC, or Shield security policies.
* Execute generated code on host machines without an isolated sandbox or disposable worktree.
* Modify production API paths or infrastructure boundaries autonomously before the required testability gates exist.


# ==========================================================================
# FILE: docs/boundaries/pi_coding_agent_boundary.md
# ==========================================================================

# pi-coding-agent SDK Adapter Boundary

## 1. Role and Evaluation Boundary
The `@mariozechner/pi-coding-agent` SDK is evaluated **strictly as a bounded adapter candidate**. It is NOT a replacement for the ContextUnity runtime contracts, Dispatcher rules, or ContextUnit execution pipelines.

Its primary purpose is to act as an external coding-agent adapter that can interface with ContextUnity components, provided it operates entirely within the constraints defined in `docs/boundaries/agent_boundaries.md`.

## 2. Capability Matrix

| Feature | Allowed | Forbidden | Notes |
|---------|---------|-----------|-------|
| Code Generation | Yes | No | Restricted to local workspace. |
| Host Execution | No | Yes | Cannot execute code directly on the host without a sandbox. |
| Token Scope Bypass | No | Yes | Must respect ContextToken. |
| Direct DB Write | No | Yes | Cannot connect to live DBs. |

## 3. Tool Exposure List

### Allowed Tools
* Workspace file reads (bounded).
* Workspace file writes (bounded).
* Isolated test runners (`pytest`, `npm test` inside the workspace).
* `git` commands restricted to local branches (no direct pushes to `main`).

### Forbidden Tools
* Shell tools capable of arbitrary network egress outside the workspace logic.
* Secrets and environment variable dumpers.
* Raw production database connection tools.

## 4. Evaluation Decision
**Decision: Deferred to Phase 5 (Testability & Infrastructure)**

The SDK adapter cannot be treated as an architectural dependency for Phase 1. Its integration will only be explored once the Shield policy gates, Worker queues, and TestMan sandboxes are fully operational (expected around Phase 5). Any future evaluation will require strict safety, tracing, and observability constraints.


# ==========================================================================
# FILE: docs/development/release.md
# ==========================================================================

# Release & mirror workflow

ContextUnity is developed in the **monorepo** (`contextunity`). Open-source packages are mirrored to standalone GitHub repositories and published to PyPI **per service**, with independent versions.

## Two layers

| Layer | Trigger | What happens |
|-------|---------|--------------|
| **Sync** | `push` → `main` | Mirror changed packages to public repos with **path-filtered** commit messages |
| **Release** | per-service tag | Verify version, run CI gate, publish to PyPI, create GitHub Release in mirror repo |

Sync and release are intentionally separate. A merge commit may touch several services; you release only the ones that are ready.

## Mirror mapping

| Monorepo path | Mirror repo | PyPI package | Release tag prefix |
|---------------|-------------|--------------|-------------------|
| `packages/core/` | `ContextUnity/contextcore` | `contextunity-core` | `contextcore-v` |
| `services/brain/` | `ContextUnity/contextbrain` | `contextunity-brain` | `contextbrain-v` |
| `services/router/` | `ContextUnity/contextrouter` | `contextunity-router` | `contextrouter-v` |
| `services/worker/` | `ContextUnity/contextworker` | `contextunity-worker` | `contextworker-v` |
| `packages/cli/` | — (no mirror) | `contextunity-cli` | `contextunity-cli-v` |

Services that depend on core include `packages/core/**` in their path filters. Mirror commit messages list commits that touched **both** the service directory and `packages/core/`.

`contextshield`, `contextview`, and `contextworkshop` are **not** mirrored or published by CI.

## Commit messages in mirror repos

On each `main` push, CI builds a per-service message from:

```bash
git log "${BEFORE}..${AFTER}" --format='%s' -- <service-paths...>
```

Example mirror commit in `contextrouter`:

```
Sync contextrouter

- fix(router): structured federated skip payload
- fix(core): token scope validation

Synced from https://github.com/ContextUnity/contextunity/commit/abc123
```

Use **conventional commits with scope** (`fix(router):`, `feat(brain):`, `fix(core):`) so multi-service merges produce readable per-repo history.

## Releasing one service

1. Bump `version` in the package `pyproject.toml`.
2. Merge to `main` (mirror sync runs automatically after CI).
3. Create and push a **service-specific** tag on the release commit:

```bash
# Router only
git tag -a contextrouter-v0.20.1 -m "fix(router): federated skip handling"
git push origin contextrouter-v0.20.1
```

4. CI verifies that `contextrouter-v0.20.1` matches `services/router/pyproject.toml`, runs lint/typecheck/integration, publishes `contextunity-router` to PyPI, and creates `v0.20.1` GitHub Release in `ContextUnity/contextrouter`.

### Multi-service merge, staggered releases

Same merge SHA, different tags when each service is ready:

```bash
git tag -a contextrouter-v0.20.1 -m "fix(router): ..."
git push origin contextrouter-v0.20.1

# later, same commit
git tag -a contextbrain-v0.15.3 -m "feat(brain): ingestion stage"
git push origin contextbrain-v0.15.3
```

## Tag rules

| Rule | Example |
|------|---------|
| Format | `<prefix>-v<semver>` |
| Prefix | `contextcore`, `contextbrain`, `contextrouter`, `contextworker`, `contextunity-cli` |
| Version | Must equal `version` in that package's `pyproject.toml` |
| Annotated tags | Recommended — message becomes PyPI mirror release notes |

Legacy monorepo tag `v*` is **no longer** used for PyPI publish.

## Local publish

```bash
./infrastructure/scripts/publish-pypi.sh router          # services/router
./infrastructure/scripts/publish-pypi.sh core --test   # packages/core via script alias
```

CI publish uses `uv publish` with PyPI trusted publishing (OIDC).

## CI reference

Workflow: [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)

Scripts:

- [`.github/scripts/mirror-commit-message.sh`](../../.github/scripts/mirror-commit-message.sh)
- [`.github/scripts/verify-release-tag.sh`](../../.github/scripts/verify-release-tag.sh)
- [`.github/scripts/release-notes.sh`](../../.github/scripts/release-notes.sh)


# ==========================================================================
# FILE: docs/environment.md
# ==========================================================================

# ContextUnity Environment & Tooling Setup

This document outlines the essential tools required to develop, search, and manage the ContextUnity workspace. Installing and configuring these utilities ensures optimal AI assistant performance, token-efficient file operations, and precise structural code manipulation.

---

## Required Tooling Summary

| Tool | Core Purpose | Scope | Primary Execution |
| :--- | :--- | :--- | :--- |
| **`ast-grep`** (`sg`) | Structural, AST-based code search & rewrite | Local CLI | `sg -p "my_pattern"` |
| **`lean-ctx`** | Token-efficient context engineering & caching | MCP Server | Integrated in agent system |
| **`mempalace`** | Persistent vector memory, agent diaries, and ADR search | MCP Server + Local CLI | `mempalace mine <dir>` |
| **`griffe`** | Python API extraction from AST/docstrings | Local CLI | `uv tool install griffe` |

---

## Detailed Installation Guide

### 1. ast-grep (`sg`)
`ast-grep` is a modern, high-performance tool built on Tree-sitter for structural searches (e.g., finding actual call hierarchies, decorator layouts, or enforcing architectural boundaries) instead of regex.

#### Installation
*   **Via Homebrew (Linux/macOS)**:
    ```bash
    brew install ast-grep
    ```
*   **Via Cargo (Rust)**:
    ```bash
    cargo install ast-grep --locked
    ```
*   **Via npm**:
    ```bash
    npm install -g @ast-grep/cli
    ```

#### Typical Usage for Agents
```bash
# Find all occurrences of a function with a specific argument pattern
sg -p "$X.validate_token($Y)"
```

---

### 2. lean-ctx
`lean-ctx` acts as the context engineering layer. It intercepts read operations to compress files, cache unchanged contents (~13 tokens for repeat reads), and structure directory trees.

#### Installation
`lean-ctx` is typically provisioned as an MCP server.
```bash
npm install -g lean-ctx
```
Configure it in your AI assistant's configuration file (e.g., `~/.config/Claude/config.json` or equivalent) as an MCP server.

#### Advanced CLI Usage (Direct Commands)
If the `lean-ctx` CLI is installed and running, you can execute direct session or knowledge commands in the terminal:
*   `lean-ctx overview` — Get summary of current files and compression metrics.
*   `lean-ctx session status` — View the active session ID, token metrics, and tasks.
*   `lean-ctx knowledge recall "query"` — Lookup local facts or architectural designs.
*   `lean-ctx gain` — View overall token savings and optimization statistics.

---

### 3. MemPalace
`mempalace` is a local-first semantic memory system that stores agent diaries, architectural documentation, and historical context verbatim without losing detail.

#### Installation
Install via `pip` or `pipx`:
```bash
pip install mempalace
# or using pipx
pipx install mempalace
```

#### Database Mining
To populate the vector database with repository context, run:
```bash
mempalace mine /path/to/repository
```
*Note: Make sure `.mempalaceignore` is defined in the target directories to avoid indexing virtual environments or build outputs.*

---

### 4. Griffe
`griffe` extracts Python API structure from AST and docstrings. ContextUnity uses it to regenerate the canonical API reference and compact agent repository map.

#### Installation
Install with `uv`:

```bash
uv tool install griffe
```

#### Generate Repository Map
To generate or update `docs/repo_map.txt`, `docs/reference/api/*`, and the planner JSON index:
```bash
# Run from the root of the contextunity repository
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```


# ==========================================================================
# FILE: docs/handoff/forgelibrarian_docs_seed.md
# ==========================================================================

# ForgeLibrarian Docs Seed — Phase 1 → Phase 8 Handoff

Status: seed proven, ForgeLibrarian product behavior not started
Target phase: Phase 8 (ContextForge / ForgeLibrarian / observability)
Source: `planner/roadmap/phase-01/phase-01.md` §1.9, §12 "Documentation and ForgeLibrarian handoff"

## What Phase 1 proves

Documentation fragments can be stored and queried as BrainCells through the canonical `cells` path,
using the Phase 3 BrainCell/documentation ingestion API — there is no separate "docs storage model."

- **Fixture and tests**: `services/brain/tests/unit/test_docs_as_memory.py`. Inserts a real documentation
  fragment (the PassByRef section of `planner/roadmap/phase-01/phase-01.md` §1.5, milestone 09) through
  `contextunity.brain.docs_ingest.ingest_documentation_cell()`, which writes a canonical documentation
  BrainCell via `upsert_cell`, then retrieves it via `query_cells`. Proven against both SQLite (default)
  and live Postgres (`BRAIN_TEST_DSN`-gated).
- **Metadata convention**: documentation-specific fields (`doc_type`, `source_path`, `source_hash`, `symbol`, `section`) live in
  the existing `metadata` JSONB column — no dedicated `phase`/`doc_type` schema columns were added or are
  needed. Any future ForgeLibrarian indexing metadata should follow the same pattern.
- **`_doc` tenant**: reserved in Phase 0 (`planner/roadmap/00_OVERVIEW.md`, `phase-00.md` Decision #1) as
  the canonical documentation tenant. It is an ordinary `tenant_id` string as far as storage/RLS is
  concerned — nothing in `schema.py` or the RLS policies special-cases it. `TestDocTenantIsolation` in the
  fixture above proves `_doc` gets exactly the same cross-tenant isolation as any project tenant, in both
  directions (doc content invisible from other tenants, other tenants' content invisible from `_doc`).
  **This means `_doc` is enabled**, not pending — the milestone 11 checklist's fallback condition ("use a
  project tenant and mark `_doc` pending" if auth/RLS didn't prove safe) did not need to be exercised.
- **Existing Forge docs surface**: `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py` already
  registers `search_docs`/`get_doc`/`list_docs`/`doc_stats` MCP tools, defaulting to the `_doc` tenant
  (`services/forge/src/contextunity/forge/config.py`'s `brain_tenant` field) and calling
  `BrainClient.search()` — which goes through the real `Search` RPC → `hybrid_search()` → `cells`, not a
  separate docs index. `services/forge/src/contextunity/forge/lab/mcp/tools/ingestion.py`'s
  `_discover_docs()` scans `AGENTS.md` files on disk and ingests them via the same `Upsert` RPC path
  (`IngestionService.ingest_document()`). Both predate this milestone and were verified, not built, here.

## What Phase 8 (ForgeLibrarian) still needs to add

Phase 1 seeds the storage substrate only — it does not productize a docs UI/MCP workflow beyond the
existing raw `search_docs`/`get_doc`/`list_docs`/`doc_stats` tools. ForgeLibrarian is expected to add:

- Richer docs ingestion: auto-discovery beyond `AGENTS.md` (e.g. `docs/**/*.md`, `planner/**/*.md`),
  incremental re-indexing on change, and structured chunking tuned for documentation (vs. the generic
  chunking `IngestionService` already does for other content types).
- A dedicated docs browsing/search UI inside ContextForge Forge Mode (today's MCP tools are agent-facing
  only, no dashboard page).
- Staleness/freshness tracking beyond the existing `check_staleness`/`cleanup_stale` MCP tool stubs
  referenced in `docs/runbooks/view-operations.md`.
- Any `_doc`-tenant-specific access policy beyond ordinary RLS, if Phase 8 decides docs need different
  visibility rules than a normal project tenant (nothing in Phase 1 requires this — `_doc` today behaves
  like any other tenant).

## Do not reopen

- The `_doc` tenant name and its "ordinary tenant, no special-casing" RLS posture — proven safe in Phase 1,
  changing it later should be a deliberate Phase 8 decision, not an incidental one.
- The `metadata` JSONB convention for documentation fields — do not add dedicated columns for `doc_type`/
  `section`/etc. without an explicit reason (query performance at a scale Phase 1 doesn't need to plan for).
- The canonical docs ingestion/query primitives (`ingest_documentation_cell` / `upsert_cell` / `query_cells`
  via `cells`) — Phase 8 should build richer ingestion/UI on top of these, not replace them with a parallel
  docs-specific storage path or write documentation BrainCells through `upsert_graph`.


# ==========================================================================
# FILE: docs/handoff/phase1_ready_gate.md
# ==========================================================================

# Phase 1 Readiness Gate

Status: ready for Phase 1 kickoff
Owner issue: CU-253
Target phase: Phase 1

## Decision

Phase 0 handoff conditions are complete. Phase 1 may start as implementation
work, beginning with CP-1a storage and Blackboard parity.

This does not mean Phase 1 is complete. It means Phase 0 has supplied the
doctrine, naming bridge, local/agent boundary, and starter backlog required for
Phase 1 to begin without reopening Phase 0 decisions.

## Six Handoff Conditions

| # | Blueprint condition | Status | Proof |
| --- | --- | --- | --- |
| 1 | Canonical vocabulary is accepted for the document set. | Complete | `contextunity/docs/naming/canonical_vocabulary.md`, `contextunity/docs/naming/rejected_terms.md`, CU-231, CU-233, CU-243. |
| 2 | Current codebase bridge paths are listed. | Complete | `contextunity/docs/architecture/legacy_to_canonical_bridge.md`, CU-232, CU-235. |
| 3 | Router compiler invariants are recognized as existing foundation. | Complete | `planner/roadmap/CURRENT_REALITY.md`, `planner/roadmap/phase-01/phase-01.md`, drift check. |
| 4 | Flat Memory bridge names are mapped to canonical targets. | Complete | `contextunity/docs/phase1_storage_reset_handoff.md`, CU-241. |
| 5 | Local development mode is treated as core developer/agent enablement path. | Complete | `contextunity/docs/architecture/cli-architecture.md`, `contextunity/docs/reference/operator-auth.md`, CU-244, CU-248. |
| 6 | Agents have bounded CLI/MCP/test access rules. | Complete | `contextunity/docs/boundaries/agent_work_contract.md`, `contextunity/docs/boundaries/agent_boundaries.md`, CU-236, CU-249. |

## Expanded Milestone Mapping

| Linear milestone | Handoff role | Status |
| --- | --- | --- |
| 01 - Canonical vocabulary accepted | Conditions 1 and 4 vocabulary base | Complete |
| 02 - Rejected and legacy terms mapped | Conditions 1 and 4 legacy boundary | Complete |
| 03 - Legacy-to-canonical codebase bridge exists | Conditions 2 and 4 | Complete |
| 04 - Actual plans checked | Source authority for all conditions | Complete |
| 05 - Actual code checked | Conditions 2 and 3 | Complete |
| 06 - Agent boundary defined | Condition 6 | Complete |
| 07 - Testability contract defined | Phase gate discipline | Complete |
| 08 - Tenant policy defined | Phase 1 RLS/security input | Complete |
| 09 - Extension boundary defined | Scope protection for Phase 1 | Complete |
| 10 - Docs-as-memory canonicalized | Phase 1/3/8 docs memory input | Complete |
| 11 - Phase 1 kickoff package exists | Conditions 4 and 5, starter backlog | Complete |

## Phase 1 Start Boundary

Phase 1 must start with CP-1a:

1. storage reset migration;
2. Blackboard storage/SDK/Router parity;
3. Router compiler invariant regression;
4. tenant isolation proof;
5. BrainCell canonical namespace proof.

CP-1b local mode, CLI, PassByRef, DLQ-0, docs seed, and provenance may proceed
in parallel but cannot close Phase 1 before CP-1a passes.

## Current Caveats

- `planner/roadmap/check_drift.py` passed on 2026-07-03 with 0 warnings after stale later-phase path references were corrected.

## Required Next Action

Create the first Phase 1 implementation issues from `contextunity/docs/phase1_kickoff_backlog.md`.


# ==========================================================================
# FILE: docs/handoff/phase3_ready_gate.md
# ==========================================================================

# Phase 3 readiness gate (from Phase 2 / CP-2)

**Status:** CLOSED — Phase 2 CP-2 passed 2026-07-08
**Planner source:** `planner/roadmap/phase-02/tasks/phase-3-readiness-handoff.md`, `phase-02.md` §14
**Code root:** `contextunity/`

## What Phase 3 may safely assume

| # | Assumption | Evidence |
|---|------------|----------|
| 1 | BrainSynapse is queryable through canonical SDK and Router tool names | SDK: `packages/core/src/contextunity/core/sdk/clients/brain/synapses.py` (`record_synapse`, `query_synapses`, `update_synapse_q`). Proto: `RecordSynapse` / `QuerySynapses` / `UpdateSynapseQ`. Router tools: `brain_synapse_query`, `brain_synapse_record`, `brain_synapse_update_q`. |
| 2 | Q-values are deterministic and safe from infra/upstream poisoning | `packages/core/src/contextunity/core/faults.py` — only `agent_fault` in `Q_PENALIZING_FAULT_CLASSES`. `UpdateSynapseQPayload` requires `review_id` for non-agent fault Q changes. `reward_policy.py` applies reward sources with node-role scope. |
| 3 | Tenant isolation re-proven for Synapse records | Live: `tests/integration_inproc/test_brain_synapses_rls_tenant_isolation_live.py` (Postgres RLS + real service). Unit/storage isolation in storage parity. |
| 4 | Memory injection can include bounded Synapse summaries without N+1 Brain calls | `memory_injection.py` injects `_memory_synapse_query` for deep/research; per-run cache in `brain_synapse_query` executor (`state["dynamic"]["_synapse_query_cache"]`). Residual public-config naming is Phase 3 M04. |
| 5 | `_doc` documentation references are BrainCells with metadata/visibility | `brain/docs_ingest.py`, `test_docs_as_memory.py`. Phase 3 M03 expanded proto/config/`[DOC:type]` extractors. |
| 6 | `_test` fixtures excluded from production learning/export by default | `reward_policy._TRAINING_EXCLUDED_TENANTS = frozenset({"_test", "_doc"})` |
| 7 | DebugBus-ready typed events and DLQ-0 for Synapse failures | `core/faults.py` fault_event composition + DLQ-0 tests in `packages/core/tests/test_faults.py` |
| 8 | Local and production backends share the same public contract | SQLite + Postgres implement `BrainStorageProtocol` synapse methods; `test_storage_parity.py` |

## Feature flags Phase 3 inherits

| Flag | Default | Notes |
|------|---------|-------|
| `brain.yml: synapses.enabled` | `false` | Handlers raise when off |
| `router.yml: memory.synapse_lookup.enabled` | `false` | Compiler injection gate |
| Env | `CU_BRAIN_SYNAPSES_ENABLED`, `CU_ROUTER_MEMORY_SYNAPSE_LOOKUP_ENABLED` | See config env contracts |

## What Phase 3 must still build (not in CP-2)

| Item | Phase 3 owner |
|------|----------------|
| Auto-extract conversations → BrainCells | M02 (done 2026-07-08) |
| Full docs ingestion under `_doc` | M03 (done 2026-07-08) |
| Memory injection public config + residual rename (`experience_*` → synapse) | **M04** |
| CheapestViable + RouterConductor + Synapse Q model selection | M05 |
| Memory Synthesis Workflow foundation | M06 |
| Formal tenant/docs/test policy pack | M07 |
| CLI docs/model-pool surface | M08 |
| CP-3 benchmarks + Phase 4 handoff | M10 |
| `decay_synapses` activation (if still feature-flagged off) | Confirm in storage adapter / M06 or later |

## Performance baselines Phase 3 reuses

From `services/brain/tests/unit/test_synapse_performance_benchmarks.py` (local Postgres, isolation run):

| Op | Target | Measured | Status |
|----|--------|----------|--------|
| Record Synapse | p95 ≤ 5 ms | ~13 ms | Accepted mitigation: WAL fsync floor |
| Update Q | p95 ≤ 5 ms | ~8.5 ms | Same fsync mitigation |
| Query 10k | p95 ≤ 15 ms | ~13.7 ms | **Met** after `synapses_tenant_q_composite_idx` |
| DLQ-0 write | p95 ≤ 2 ms | ~0.24 ms | Met |

## Closure rule

Phase 3 kickoff and M05+ work must cite this document (or `planner/roadmap/phase-02/milestone.md` CP-2 section) for "current Synapse state" claims — do not re-litigate CP-2 scope inside Phase 3 tasks.


# ==========================================================================
# FILE: docs/naming/canonical_vocabulary.md
# ==========================================================================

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


# ==========================================================================
# FILE: docs/naming/rejected_terms.md
# ==========================================================================

# Rejected and Legacy Terms

This document lists legacy terms that are no longer allowed in public documentation, new code, or PRs. Use the canonical targets instead.

Legacy names are allowed ONLY when documenting verified current implementation paths.

| Legacy / Current Term | Canonical Target |
| -- | -- |
| ContextZero | RouterShadower |
| ContextView | ContextForge Forge Mode |
| ContextWorkshop | ContextForge Lab Mode + Forge shared |
| `knowledge_nodes` | `cells` / BrainCell |
| `taxonomy_path` | `scope_path` |
| `agent_experiences` | `synapses` / BrainSynapse |
| `knowledge_edges` | `cell_edges` |
| `agent_traces` | `event_journal` |

> Note: For detailed definitions of the canonical targets, see the [Canonical Vocabulary](./canonical_vocabulary.md).


# ==========================================================================
# FILE: docs/phase1_kickoff_backlog.md
# ==========================================================================

# Phase 1 Kickoff Backlog

Status: Phase 0 handoff complete
Owner issue: CU-242
Target phase: Phase 1

## Purpose

This is the starter backlog for Phase 1. It packages the first implementation
tasks without starting implementation from Phase 0.

Phase 1 has two gates:

- CP-1a: storage and Blackboard parity chain; this unblocks Phase 2.
- CP-1b: local mode, CLI, and docs seed; this closes Phase 1.

## Starter Linear Issues To Create For Phase 1

| Suggested issue | Gate | Scope |
| --- | --- | --- |
| CP-1 storage reset migration | CP-1a | Apply canonical storage rename/drop policy and rollback proof. |
| Brain Blackboard storage baseline | CP-1a | TTL, prune, batch read, invalid scope handling, metrics. |
| Brain SDK Blackboard parity | CP-1a | Add `BrainClient.write_blackboard` and `BrainClient.read_blackboard`. |
| Router Blackboard tool integration | CP-1a | Prove Router platform tools call real SDK/service behavior. |
| Router compiler invariants regression | CP-1a | Preserve manifest-driven compile, secure wrapping, tool result telemetry. |
| RLS tenant isolation proof | CP-1a | Prove cross-tenant read/write isolation for Blackboard/cells. |
| BrainCell canonical namespace proof | CP-1a | Ensure `cells` and `scope_path` are canonical after preflight. |
| Phase 2 BrainSynapse handoff | CP-1a | Document existing `synapses` schema/payload status and missing public RPCs. |
| PassByRef baseline | CP-1b | Add reference convention, resolve path, and typed reference errors. |
| DLQ-0 baseline | CP-1b | Persist DebugBus-unavailable reference/tool failures for replay. |
| ContextUnit provenance baseline | CP-1b | Preserve trace IDs, parent unit IDs, and no-change/error provenance. |
| Local bootstrap smoke | CP-1b | `contextunity local up` runs Brain/Router/Worker + lightweight Shield (HMAC seam) posture. |
| Docs-as-memory fixture | CP-1b | Seed/search docs through BrainCell-compatible `cells` path. |
| CLI/test bootstrap parity | CP-1b | Keep CLI commands contract-bound and validate via SDK/gRPC APIs. |

## Dependencies

1. CP-1a storage reset must happen before new public memory APIs teach canonical names.
2. Brain SDK Blackboard parity must precede Router no-mock integration.
3. RLS proof must run after canonical schema exists.
4. Phase 2 may start only after CP-1a passes.
5. CP-1b may proceed in parallel but cannot close before CP-1a passes.

## Non-Goals

- Do not implement Phase 1 in this handoff.
- Do not create full BrainSynapse public RPCs in Phase 1 kickoff.
- Do not claim ShieldSigner/Ed25519/AOT production hardening before Phase 6.
- Do not productize full docs ingestion before later ForgeLibrarian phases.

## Source Links

- `contextunity/docs/phase1_storage_reset_handoff.md`
- `planner/roadmap/phase-01/phase-01.md`
- `planner/roadmap/phase-00/phase-00.md`


# ==========================================================================
# FILE: docs/phase1_storage_reset_handoff.md
# ==========================================================================

# Phase 1 Storage Reset Handoff

Status: Phase 0 handoff complete
Owner issue: CU-241
Target phase: Phase 1 / CP-1a

## Purpose

Phase 1 starts from a recorded breaking storage reset. This document hands the
storage naming decision to Phase 1 without implementing the migration in Phase 0.

The policy is fixed: durable Brain memory is still pre-production, so Phase 1
proves a breaking rename/drop reset instead of carrying long-lived compatibility
views or dual public names.

## Canonical Map

| Legacy identifier | Canonical Phase 1 target | Phase 1 handling |
| --- | --- | --- |
| `blackboard_records` | `blackboard` | Rename/drop before new Blackboard work lands. |
| `knowledge_nodes` | `cells` | Rename/drop before BrainCell public work lands. |
| `taxonomy_path` | `scope_path` | Rename column after `knowledge_nodes -> cells`. |
| `agent_experiences` | `synapses` | Rename/drop; public BrainSynapse RPCs remain Phase 2. |
| `knowledge_edges` | `cell_edges` | Rename/drop; CellEdges retrieval remains later phase work. |
| `agent_traces` | `event_journal` | Rename/drop; Event Journal v0 columns land in the same preflight (storage only — public Event Journal RPCs/SDK remain Phase 4). |

Future terms `engrams` and `engram_view` are reserved canonical names. Phase 1
must not implement full BrainEngram behavior unless explicitly scoped by a later
phase gate.

## Migration Assumptions

- Phase 1 owns the actual Alembic/DDL migration.
- The reset is allowed to be breaking before CP-1 acceptance.
- Fresh local and service-backed databases must expose canonical names after the preflight.
- Existing legacy names may appear only in migration, audit, or bridge documents.
- New SDK methods, Router platform tools, manifests, public docs, examples, and tests must use canonical names after the preflight.

## Compatibility Policy

Long-lived compatibility views are rejected for public contracts.

Short-lived local recovery aliases are allowed only when all of these are true:

- They are quarantined in migration/recovery code.
- They are not referenced by public SDK, Router tool, manifest, or docs examples.
- They have a removal point before CP-1 acceptance.
- They are covered by a code scan proving no new public dependency exists.

## Rollback Boundary

Before CP-1 acceptance, rollback may restore from a preflight backup and return
to legacy physical names.

After CP-1 acceptance, legacy names are not supported rollback targets. Failures
must be fixed forward against canonical storage.

## Phase 1 Proof Required

Phase 1 must prove:

- canonical schema names are live;
- handlers, SDK, Router tools, tests, and docs use canonical names;
- RLS/tenant policies exist for selected Brain memory and event surfaces;
- legacy names are absent from public surfaces except explicit migration notes;
- rollback instructions are recorded before data is promoted.

## Source Links

- `contextunity/docs/architecture/legacy_to_canonical_bridge.md`
- `planner/roadmap/phase-01/phase-01.md` section `1.0 - Prove canonical Brain storage policy`


# ==========================================================================
# FILE: docs/policy/docs_as_memory.md
# ==========================================================================

# Docs-as-Memory Canonical Policy

This document defines the constraints and lifecycle rules for treating ContextUnity documentation as standardized memory within the platform. Documentation is not simply static text; it is stored as graph nodes (`BrainCells`) under the specific `_doc` system tenant.

## 1. Core Principle

**Docs are Memory**. All generated references, runbooks, architectural decision records (ADRs), phase notes, and operational blueprints must be treated as standard `BrainCell` records. This ensures that the documentation is queryable, versioned, and retrievable via the exact same RAG pipelines used by product tenants.

## 2. The `_doc` Tenant Visibility Rules

The `_doc` tenant is the authoritative owner of platform documentation. However, existing in the `_doc` tenant does **not** grant automatic public access.

- **No Blanket Read**: There is absolutely no `USING true` Row-Level Security (RLS) bypass for the `_doc` tenant.
- **Metadata-Driven Access**: Visibility is strictly controlled by documentation metadata. A project tenant requesting documentation must have a `ContextToken` that explicitly permits reading from the requested visibility tier.
- **Read-Only Constraint**: Project tenants and their agents may only *read* from `_doc`. Only authorized pipeline processes (e.g., the CI documentation builder) can write to `_doc`.

## 3. Documentation Metadata Fields

Every documentation `BrainCell` must contain the following specific metadata payload:

- `cell_type` / `source_type`: Must be set to `"documentation"` for all docs-as-memory records.
- `doc_type`: The category of the document. Canonical values: `api`, `config_ref`, `architecture`, `runbook`, `adr`, `phase_plan`, `tutorial`, `changelog`.
- `visibility`: Access tier controlling RLS visibility (e.g., `public`, `internal_platform`, `restricted`).
- `lifecycle_state`: Current operational state of the document (see Section 4).
- `version_bound`: Target software version or phase (e.g., `phase-1.0`, `v0.5.0`) to prevent RAG engines from fetching outdated context.

## 4. Lifecycle States

Documentation must traverse a strict state machine to ensure agents and users do not ingest stale or experimental context:

1. **Draft**: Work in progress. Invisible to standard RAG queries. Used during active development.
2. **Review**: Under editorial or PR review. Visible only to reviewers with explicit access.
3. **Published**: The current, canonical truth for the running platform. Visible according to `visibility` metadata.
4. **Deprecated**: Still readable for legacy support, but triggers a warning during agent retrieval indicating that the pattern is no longer recommended.
5. **Archived**: Soft-deleted. Removed from the primary vector search space, accessible only via explicit ID lookups for historical audits.

## 5. Ingestion Constraints

To maintain index integrity and ensure proper metadata enrichment, the following ingestion constraints apply:

- **Approved APIs Only**: Future documentation ingestion (e.g., CLI tools parsing markdown) **must** use the approved `ContextBrain` gRPC APIs (`StoreBrainCells`).
- **No Direct SQL**: Scripts or agents must never perform raw `INSERT` or `COPY` operations directly into the Postgres tables to bypass the memory pipeline.
- **Provenance Verification**: Ingestion clients must provide provenance data (e.g., source file path, commit hash) alongside the `BrainCell` payload to ensure auditability.

## 6. Code Comment Extraction Standard

Starting from Phase 3, code comments tagged with `[DOC:type]` are automatically extracted into documentation BrainCells. The required format is:

```python
# [DOC:api] POST /api/v1/tenants — Create a new tenant
# [DOC:config] brain.yml blackboard_ttl_seconds — TTL for Blackboard records
# [DOC:architecture] PassByRef — ContextUnit carries memory_ref UUID instead of full payload
# [DOC:runbook] Blackboard TTL Exceeded — Verify pg_cron prune job
# [DOC:adr] ADR-001: RLS over schema-per-tenant — Tenant isolation decision
```

Non-conforming comments are warnings and are excluded from ingestion until fixed.


# ==========================================================================
# FILE: docs/policy/extensions_boundary.md
# ==========================================================================

# ContextUnity Extension Boundaries

This document defines the strict architectural and operational boundaries between the **ContextUnity Core** and its **Extensions**.

The primary goal of this boundary mapping is to ensure that domain-specific product features do not block, couple with, or destabilize the fundamental platform bootstrapping, specifically Phase 1 (Core Storage & RLS) and Phase 2 (ContextRouter).

## 1. Core vs. Extension Philosophy

- **Core** is generic. It provides identity, storage (`ContextBrain`), execution (`ContextWorker`), security (`ContextShield`), and reasoning orchestration (`ContextRouter`). It does not know what a "Product", "Map", "News Article", or "Desktop Interface" is.
- **Extensions** are domain-specific. They implement vertical logic on top of the Core. An extension may fail, require heavy dependencies, or undergo rapid prototyping without affecting the stability of the Core.

## 2. Boundary Definitions

### 2.1 Spatial Extension
- **Domain**: Maps, geospatial intelligence, 3D/VR indexing, voice-to-location parsing, and spatial UI products.
- **Core Boundary**: The core platform only provides the `scope_path` (using PostgreSQL `ltree`) to define hierarchical memory scopes, and `CellEdges` for typed semantic relationships. The core **does not** handle coordinates, geofencing, or 3D rendering.
- **Dependency Rule**: Spatial extensions consume `ContextBrain` for storage but must not inject spatial constraints into the base `BrainCell` schema.

### 2.2 Network Extension
- **Domain**: P2P communication, DNS/mDNS resolution, WireGuard/Tailscale VPN overlays, and edge node synchronization.
- **Core Boundary**: The core maintains local, in-process service registries, abstract `ContextNet` hooks, and typed network faults for failure classification.
- **Dependency Rule**: Core startup must not block waiting for a P2P mesh network to form. Network capabilities are strictly additive.

### 2.3 Desktop & Voice Extension
- **Domain**: Wayland protocols, desktop shell integration, system tray agents, native audio capturing, and live dialogue engines.
- **Core Boundary**: The core exposes standard CLI, MCP (Model Context Protocol), structured tool contracts, and `PassByRef` media references for large payloads.
- **Dependency Rule**: Core services must run identically as background daemons without requiring a graphical display or audio hardware.

### 2.4 Domain Extensions (Commerce, News, RAG)
- **Domain**: Product Information Management (PIM), news aggregation (Pink Pony), advanced Langchain RAG implementations.
- **Core Boundary**: The core provides the general LangGraph state machine execution environment (`ContextRouter`).
- **Dependency Rule**: Custom graphs, prompts, and scrapers belong to the extensions. Core regression tests must pass without these extension graphs being present.

## 3. Deferred Extension Plans

To protect the focus of Core Phase 1 and 2, several extensive design plans have been intentionally deferred. They are explicitly mapped as Extension logic and will be re-integrated in future phases based on product roadmaps:

- `H-extension-spatial-voice-ai-livekit-telephony-and-session-envelope.md`
- `H-extension-spatial-google-voice-engine-personal-rag-assistant-postgres-kg.md`
- `M-extension-spatial-plan-spatial-indexing-and-3d-mapping.md`
- `M-extension-news-news-engine.md`
- `M-extension-commerce-demand-intelligence-ai-analytics-engine.md`
- `H-extension-rag-implementation-plan-ag-ui-object-level-authorization-bypass-vuln-0003.md`

These plans remain in `planner/plans/backlog/deferred/` until the Core platform provides the necessary stability (TestMan, WorkerSandman, RLS) to support them.


# ==========================================================================
# FILE: docs/policy/tenant_policy.md
# ==========================================================================

# ContextUnity Tenant Policy

This document defines the strict tenant isolation policies enforced within the ContextUnity ecosystem. It serves as the baseline for Row-Level Security (RLS) implementation in Phase 1 and defines the operational boundaries for both system and project tenants.

## 1. Core Principles

1. **Token as Single Point of Truth (SPOT)**: Every gRPC request and database interaction must be accompanied by a cryptographically signed `ContextToken` containing the `tenant_id`.
2. **Default Deny**: Cross-tenant data access is strictly prohibited at the database level using Postgres RLS. There is no `admin` override that bypasses RLS in standard application queries.
3. **Data Residency**: Tenant data cannot leak into system metrics, global search indexes, or shared training loops without explicit cryptographic consent.

## 2. System Tenants

The platform reserves specific human-readable `tenant_id` strings for internal subsystems. These system tenants have hardcoded, immutable isolation rules.

### `_system`
- **Purpose**: Internal platform records, global telemetry, configuration, and infrastructure state.
- **Invariants**:
  - Project tenants cannot read from `_system` directly.
  - Platform APIs may expose filtered, aggregated views of `_system` metrics to authorized users.
  - `_system` never contains user PII or project-specific payload data.

### `_doc`
- **Purpose**: Storage of canonical ContextUnity documentation as BrainCells in ContextBrain.
- **Invariants**:
  - `_doc` is globally readable by project tenants **only** for approved documentation retrieval (e.g., RAG for developers).
  - No blanket `USING true` RLS policy is allowed. Access must be managed via explicit visibility metadata.
  - Read-only for all agents except the designated Documentation Builder role.

### `_test`
- **Purpose**: Test fixtures, golden cases, and ACDD validation traces.
- **Invariants**:
  - Strictly isolated for test execution runs.
  - **Zero Training Exception**: Data within `_test` is explicitly excluded from all learning, distillation, and model training (Dream Cycles).
  - Cross-tenant queries between `_test` and project tenants are physically impossible by design to prevent test pollution in production logic.

### `_audit`
- **Purpose**: Derived audit artifacts — signed findings, audit run manifests, compliance indexes, anomaly summaries, auditor checkpoints, and redacted tenant-facing reports.
- **Invariants**:
  - `_audit` stores **derived audit artifacts only**. Raw tenant evidence remains under the original tenant in Event Journal / DLQ-0.
  - Every `_audit` artifact must carry: `subject_tenant_id`, evidence IDs/hashes, redaction status, and explicit visibility metadata.
  - Append-only. Readable only by the `shield` service (`WorkerAuditor`) and compliance administrators.
  - No blanket visibility or `USING true` RLS policies.

### `_workshop`
- **Purpose**: Transitional docs/tooling tenant. Used for ForgeLibrarian indexing during the View/Workshop → ContextForge migration. Also stores Visual Builder (IDE) state and workspace authoring metadata.
- **Invariants**: Isolated from production traffic. Will be consolidated under ContextForge once the merger is complete.

## 3. Project Tenants

Project tenants represent individual organizations or decoupled applications (e.g., `contextmed`, `pinkpony`).

- **Isolation**: Strictly compartmentalized. Project A can **never** query data belonging to Project B.
- **Cross-Tenant Sharing**: Permitted only via explicit Platform API boundaries (e.g., a shared `Provider` mode connected via ContextRouter), never via direct database reads.

## 4. Implementation Guidelines (Phase 1 Foundation)

### Expected RLS (Row-Level Security) Behavior
In Phase 1, Postgres RLS will be implemented on all operational tables.
- **Rule**: `tenant_id = current_setting('contextunity.current_tenant')`
- Every database transaction must set the local variable `contextunity.current_tenant` prior to execution.
- If the variable is not set, the query must fail or return zero rows.

### Application-Level Isolation
- **ContextRouter**: LangGraph states and agent memories are strictly partitioned by `tenant_id`. The router must validate the `ContextToken` before dispatching any workflow.
- **ContextBrain**: Vector storage and Knowledge Graph entities are physically or logically partitioned by tenant. Retrieval engines must append `tenant_id` to every underlying query filter.


# ==========================================================================
# FILE: docs/reference/api/index.md
# ==========================================================================

# API Reference

Generated from Python AST and docstrings with Griffe.

Generated: `2026-07-08T10:34:25Z`

- [ContextUnity Core](packages-core.md) - 167 modules, 581 public classes/functions/methods
- [ContextUnity CLI](packages-cli.md) - 38 modules, 115 public classes/functions/methods
- [ContextBrain](services-brain.md) - 226 modules, 648 public classes/functions/methods
- [ContextRouter](services-router.md) - 379 modules, 1028 public classes/functions/methods
- [ContextShield](services-shield.md) - 74 modules, 190 public classes/functions/methods
- [ContextForge](services-forge.md) - 66 modules, 199 public classes/functions/methods
- [ContextWorker](services-worker.md) - 34 modules, 70 public classes/functions/methods


# ==========================================================================
# FILE: docs/reference/api/packages-cli.md
# ==========================================================================

# ContextUnity CLI

Generated from Python AST and docstrings with Griffe.

Component: `packages-cli`
Package: `contextunity.cli`
Code path: `packages/cli`
Role: Unified local platform CLI, config commands, local supervisor, operational entrypoints.

Modules: `38`
Public classes/functions/methods: `115`

## `contextunity.cli`

Path: `packages/cli/src/contextunity/cli/__init__.py`

ContextUnity CLI — unified local development interface.

## `contextunity.cli.auth`

Path: `packages/cli/src/contextunity/cli/auth.py`

Operator auth — local credentials (core) and Shield session (remote).

### Function `mint_shield_session_token`

```python
mint_shield_session_token(*, project_id: str, project_secret: str, shield_url: str) -> tuple[str, float]
```

Stage B — Shield IssueSessionToken with admin:read attenuation.

### Function `verify_stored_token`

```python
verify_stored_token(token_str: str) -> ContextToken
```

## `contextunity.cli.client`

Path: `packages/cli/src/contextunity/cli/client.py`

Thin CLI client — token resolution and SDK BrainClient factory.

### Class `CLIClient`

```python
class CLIClient
```

Operator-side client for umbrella CLI commands (remote-capable).

## `contextunity.cli.client.CLIClient`

Path: `packages/cli/src/contextunity/cli/client.py`

### Function `brain`

```python
brain() -> BrainClient
```

Return a BrainClient carrying the resolved operator token.

### Function `forge`

```python
forge() -> None
```

### Function `resolve_brain_url`

```python
resolve_brain_url() -> str
```

### Function `resolve_router_url`

```python
resolve_router_url() -> str
```

### Function `resolve_token`

```python
resolve_token() -> ContextToken
```

Return the verified, decoded operator ``ContextToken``.

### Function `router`

```python
router() -> RouterClient
```

Return a RouterClient carrying the resolved operator token.

### Function `shield`

```python
shield() -> None
```

### Function `worker`

```python
worker() -> None
```

## `contextunity.cli.command_contracts`

Path: `packages/cli/src/contextunity/cli/command_contracts.py`

Reusable CLI command contract schema and registry.

### Class `CommandContract`

```python
class CommandContract
```

Typed contract for one CLI command behavior.

### Function `find_command_contract`

```python
find_command_contract(command: str) -> CommandContract | None
```

Find one command contract by exact command text.

### Function `list_command_contracts`

```python
list_command_contracts() -> tuple[CommandContract, ...]
```

Return immutable list of known CLI command contracts.

### Function `render_contracts_markdown`

```python
render_contracts_markdown(contracts: tuple[CommandContract, ...]) -> str
```

Render command contracts as a markdown table.

## `contextunity.cli.commands`

Path: `packages/cli/src/contextunity/cli/commands/__init__.py`

CLI commands module.

## `contextunity.cli.commands.agent`

Path: `packages/cli/src/contextunity/cli/commands/agent.py`

contextunity agent — run and inspect agent executions.

### Function `agent_run`

```python
agent_run(graph: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}, 'name': 'help', 'value': '"Registered graph/agent name, e.g. \'coder\'."'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}], tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, input_text: Annotated[str | None, {'arguments': ["'--input'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Execute a registered agent graph through ContextRouter.

### Function `agent_traces`

```python
agent_traces(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, agent_id: Annotated[str | None, {'arguments': ["'--agent-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 50, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Search agent execution traces through ContextBrain admin observability.

## `contextunity.cli.commands.auth`

Path: `packages/cli/src/contextunity/cli/commands/auth.py`

contextunity auth — remote Shield operator login.

### Function `auth_login`

```python
auth_login(profile: Annotated[str, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Credentials profile name (default: remote).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_REMOTE_PROFILE'}, url: Annotated[str | None, {'arguments': ["'--url'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Shield gRPC URL override.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Login via Shield IssueSessionToken and store credentials.

### Function `auth_logout`

```python
auth_logout(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_logout', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_REMOTE_PROFILE'}) -> None
```

Remove stored operator credentials.

### Function `auth_status`

```python
auth_status(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_REMOTE_PROFILE'}, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show stored operator credential status.

## `contextunity.cli.commands.config`

Path: `packages/cli/src/contextunity/cli/commands/config.py`

Configuration management commands for ContextUnity CLI.

### Function `config_init`

```python
config_init(yes: Annotated[bool, {'arguments': ["'--yes'", "'-y'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_init', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-confirm overwrite prompts for existing config/env files.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_init', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Create local config skeleton in CU_CONFIG_DIR or ~/.contextunity.

### Function `config_show`

```python
config_show(json: Annotated[bool, {'arguments': ["'--json'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output in JSON format.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, show_secrets: Annotated[bool, {'arguments': ["'--show-secrets'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Show full secret values (default: masked in output).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show resolved profiles and configuration status.

## `contextunity.cli.commands.forge`

Path: `packages/cli/src/contextunity/cli/commands/forge.py`

contextunity forge — umbrella admin commands via SDK BrainAdminMixin.

### Function `forge_events`

```python
forge_events(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, session: Annotated[str | None, {'arguments': ["'--session'", "'-s'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 50, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Search episodic events.

### Function `forge_memory`

```python
forge_memory(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Memory layer statistics.

### Function `forge_status`

```python
forge_status(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List tenants and analytics summary.

### Function `forge_traces`

```python
forge_traces(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, session: Annotated[str | None, {'arguments': ["'--session'", "'-s'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 50, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Search traces or list session traces.

## `contextunity.cli.commands.local_auth`

Path: `packages/cli/src/contextunity/cli/commands/local_auth.py`

contextunity local auth — operator login for the local stack.

### Function `local_auth_login`

```python
local_auth_login(tenant: Annotated[list[str], {'arguments': ["'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Project-dev scope: admin:read + allowed_tenants. Omit for local platform admin:all.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprList', 'elements': []}, profile: Annotated[str, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Credentials profile name (default: local).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}) -> None
```

Mint local HMAC operator token and store in credentials.json.

### Function `local_auth_logout`

```python
local_auth_logout(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_logout', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}) -> None
```

Remove stored local operator credentials.

### Function `local_auth_profiles`

```python
local_auth_profiles(as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_profiles', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List stored credential profile names.

### Function `local_auth_status`

```python
local_auth_status(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show stored local operator credential status.

### Function `run_local_auth_login`

```python
run_local_auth_login(*, tenants: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}, profile: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}) -> CredentialProfile
```

Mint and persist a local operator credential profile.

## `contextunity.cli.commands.memory`

Path: `packages/cli/src/contextunity/cli/commands/memory.py`

contextunity memory synapses — canonical BrainSynapse record/query/update-q commands.

### Function `synapses_query`

```python
synapses_query(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, action_type: Annotated[str | None, {'arguments': ["'--action-type'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, agent_id: Annotated[str | None, {'arguments': ["'--agent-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, node_role: Annotated[str | None, {'arguments': ["'--node-role'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, status: Annotated[str | None, {'arguments': ["'--status'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, scope_path: Annotated[str | None, {'arguments': ["'--scope-path'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, min_q: Annotated[float, {'arguments': ["'--min-q'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 0.6, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 5, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Query BrainSynapses ranked by q_composite.

### Function `synapses_record`

```python
synapses_record(agent_id: Annotated[str, {'arguments': ['...', "'--agent-id'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Agent/actor/node owner.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], action_type: Annotated[str, {'arguments': ['...', "'--action-type'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': '"e.g. \'plan\', \'tool_call\', \'route\'."'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, action_data: Annotated[str | None, {'arguments': ["'--action-data'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'JSON object string.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, node_role: Annotated[str, {'arguments': ["'--node-role'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'worker', status: Annotated[str, {'arguments': ["'--status'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'active', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Record one BrainSynapse learning trace.

### Function `synapses_update_q`

```python
synapses_update_q(synapse_id: Annotated[str, {'arguments': ['...', "'--synapse-id'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Target Synapse ID.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', q_action: Annotated[float | None, {'arguments': ["'--q-action'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, q_hypothesis: Annotated[float | None, {'arguments': ["'--q-hypothesis'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, q_relevance: Annotated[float | None, {'arguments': ["'--q-relevance'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, fault_class: Annotated[str | None, {'arguments': ["'--fault-class'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, review_id: Annotated[str | None, {'arguments': ["'--review-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, event_id: Annotated[str | None, {'arguments': ["'--event-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Update Q-values/fault/status on one tenant-owned BrainSynapse.

## `contextunity.cli.commands.tenant`

Path: `packages/cli/src/contextunity/cli/commands/tenant.py`

contextunity tenant — read-only tenant admin commands via SDK BrainAdminMixin.

### Function `tenant_list`

```python
tenant_list(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List tenants the caller may administer.

### Function `tenant_stats`

```python
tenant_stats(tenant: Annotated[str, {'arguments': ['...', "'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant to report stats for.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Analytics and memory-layer stats for one tenant.

## `contextunity.cli.config`

Path: `packages/cli/src/contextunity/cli/config.py`

CLI configuration for ContextUnity.

### Class `CliConfig`

```python
class CliConfig
```

CLI configuration loaded from ``contextunity.yml``.

### Class `CliSection`

```python
class CliSection
```

CLI-specific settings from ``contextunity.yml → cli:`` section.

### Class `ExternalServiceSection`

```python
class ExternalServiceSection
```

Optional external service connectivity for local CLI runtime.

### Class `ForgeSection`

```python
class ForgeSection
```

ContextForge local runtime options from ``contextunity.yml → forge:``.

### Class `TuiSection`

```python
class TuiSection
```

TUI-specific settings from ``contextunity.yml → cli.tui:`` section.

### Function `cli_fallback_dirs`

```python
cli_fallback_dirs() -> list[Path]
```

### Function `get_cli_config`

```python
get_cli_config() -> CliConfig
```

Get the cached CliConfig singleton, creating on first call.

### Function `get_project_root`

```python
get_project_root() -> Path
```

Monorepo root (``pyproject.toml`` + ``services/``), from cwd or package path.

### Function `reset_cli_config`

```python
reset_cli_config() -> None
```

Reset the cached singleton (for tests only).

## `contextunity.cli.introspection_client`

Path: `packages/cli/src/contextunity/cli/introspection_client.py`

CLI gRPC client for router ``IntrospectRegistrations``.

### Function `extract_introspection_projects`

```python
extract_introspection_projects(payload: Mapping[str, object]) -> list[IntrospectionProjectWire]
```

Extract projects from introspection response payload.

### Function `fetch_introspection_registrations`

```python
fetch_introspection_registrations(*, router_url: str, token: str | ContextToken, project_id: str | None = None, timeout_s: float = 3) -> list[IntrospectionProjectWire]
```

Call ``IntrospectRegistrations`` and return parsed project contracts.

### Function `parse_introspection_project`

```python
parse_introspection_project(raw: Mapping[str, object]) -> IntrospectionProjectWire
```

Narrow one project wire dict (L2 JSON) into typed view for CLI/TUI.

## `contextunity.cli.io_stdio`

Path: `packages/cli/src/contextunity/cli/io_stdio.py`

Binary stdio helpers for subprocess log streaming.

### Function `read_binary_line`

```python
read_binary_line(stream: IO[bytes]) -> bytes
```

Read a single line from a binary stdout stream.

## `contextunity.cli.local`

Path: `packages/cli/src/contextunity/cli/local/__init__.py`

Local platform package — supervisor, service commands, and network utilities.

## `contextunity.cli.local.credentials_gate`

Path: `packages/cli/src/contextunity/cli/local/credentials_gate.py`

Fail-closed gate for local platform startup when operator credentials are missing.

### Function `ensure_local_operator_credentials`

```python
ensure_local_operator_credentials(*, profile: str | None = None) -> None
```

Exit non-zero when no active local operator profile is available.

## `contextunity.cli.local.dev_mode`

Path: `packages/cli/src/contextunity/cli/local/dev_mode.py`

DEV_MODE gate for CLI hot-reload and dev-only subprocess behavior.

### Function `dev_mode_enabled`

```python
dev_mode_enabled() -> bool
```

Return True when ``DEV_MODE`` env or loaded config enables developer mode.

## `contextunity.cli.local.env`

Path: `packages/cli/src/contextunity/cli/local/env.py`

Local platform utilities — service commands, env, and network probes.

### Function `build_service_command`

```python
build_service_command(name: str) -> tuple[list[str], str | None]
```

Return (cmd, cwd) for launching a managed service as a subprocess.

### Function `build_service_env`

```python
build_service_env() -> dict[str, str]
```

Build canonical subprocess environment for managed services.

### Function `check_endpoint_reachable`

```python
check_endpoint_reachable(endpoint: str, *, timeout_s: float = 0.8) -> tuple[bool, str]
```

Best-effort TCP reachability probe for external service endpoint.

### Function `is_forge_available`

```python
is_forge_available() -> bool
```

### Function `managed_services`

```python
managed_services() -> tuple[str, ...]
```

### Function `redact_endpoint_for_display`

```python
redact_endpoint_for_display(endpoint: str) -> str
```

Redact credentials from endpoint-like values while preserving host:port.

### Function `restart_targets_for_change`

```python
restart_targets_for_change(service: str, managed: tuple[str, ...]) -> tuple[str, ...]
```

Map file-watcher tokens to subprocess names that should restart.

### Function `setup_cli_logging`

```python
setup_cli_logging() -> None
```

Configure colored CLI logs once per process.

## `contextunity.cli.local.forge`

Path: `packages/cli/src/contextunity/cli/local/forge.py`

ContextForge dashboard + optional MCP subprocess lifecycle.

### Function `build_forge_subprocess_env`

```python
build_forge_subprocess_env(*, mode: str = 'subprocess', env_overrides: dict[str, str] | None = None) -> dict[str, str]
```

Public env builder for Forge HTTP + MCP subprocesses (incl. hot-reload restarts).

### Function `start_forge_mcp_service`

```python
start_forge_mcp_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, [bytes]], reader_tasks: dict[str, [None]], stream_output_fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'bytes'}}]}, Awaitable[None]]) -> None
```

Spawn Forge MCP (HTTP on loopback) when ``forge.mcp_enabled`` is true.

### Function `start_forge_service`

```python
start_forge_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, [bytes]], reader_tasks: dict[str, [None]], stream_output_fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'bytes'}}]}, Awaitable[None]]) -> None
```

Spawn the ContextForge HTTP dashboard (uvicorn) as a subprocess.

## `contextunity.cli.local.runtime_env`

Path: `packages/cli/src/contextunity/cli/local/runtime_env.py`

Runtime environment overrides for local CLI and subprocess launches.

### Function `apply_runtime_env_overrides`

```python
apply_runtime_env_overrides() -> None
```

Apply runtime overrides to the current process environment.

### Function `build_runtime_env_overrides`

```python
build_runtime_env_overrides() -> dict[str, str]
```

Build canonical runtime env overrides from CliConfig.

## `contextunity.cli.local.supervisor`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

LocalSupervisor — manages lifecycle of gracefully degraded local services.

### Class `LocalSupervisor`

```python
class LocalSupervisor
```

Manages the lifecycle of gracefully degraded local services.

### Class `ManagedGrpcServer`

```python
class ManagedGrpcServer
```

Lifecycle subset used by LocalSupervisor.

## `contextunity.cli.local.supervisor.LocalSupervisor`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

### Function `get_external_services_status`

```python
get_external_services_status() -> list[tuple[str, str, bool, str]]
```

Return probe status for configured external services.

### Function `print_external_services_status`

```python
print_external_services_status() -> None
```

Print external service reachability summary.

### Function `run_forever`

```python
run_forever()
```

Run all services until interrupted.

### Function `shutdown`

```python
shutdown()
```

Gracefully stop all managed services.

### Function `start_grpc_servers`

```python
start_grpc_servers(mode: str = 'embedded')
```

Initialize and start the lightweight gRPC servers.

## `contextunity.cli.local.supervisor.ManagedGrpcServer`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

### Function `start`

```python
start() -> Awaitable[object]
```

### Function `stop`

```python
stop(grace: float | None) -> Awaitable[object]
```

## `contextunity.cli.main`

Path: `packages/cli/src/contextunity/cli/main.py`

ContextUnity CLI — unified entry point.

### Class `CliContext`

```python
class CliContext
```

Mutable state shared across Typer subcommands.

### Function `contracts`

```python
contracts(json: Annotated[bool, {'arguments': ["'--json'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output contracts in JSON format.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, out: Annotated[str | None, {'arguments': ["'--out'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Write contracts export to a manual file path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, format: Annotated[str, {'arguments': ["'--format'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Export format for --out: markdown or json.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'markdown') -> None
```

Show typed command behavior contracts for implemented CLI commands.

### Function `local_blackboard_smoke`

```python
local_blackboard_smoke(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant to write/read the smoke record under.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local-smoke', url: Annotated[str | None, {'arguments': ["'--url'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Brain gRPC endpoint (defaults to the configured local backend).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Blackboard write/read smoke test.

### Function `local_brain_export`

```python
local_brain_export(output: Annotated[str, {'arguments': ["'--output'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output directory for the portable archive.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = './brain-export-v1', tenant: Annotated[list[str] | None, {'arguments': ["'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant IDs to export (repeatable).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, db_path: Annotated[str, {'arguments': ["'--db-path'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to local SQLite brain database.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '~/.contextunity/brain_local.sqlite3') -> None
```

Export local Brain data to a portable archive (v1).

### Function `local_brain_validate`

```python
local_brain_validate(archive: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}, 'name': 'help', 'value': "'Path to the portable archive directory.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}]) -> None
```

Validate a portable Brain archive before import.

### Function `local_create_forge_admin`

```python
local_create_forge_admin() -> None
```

Deprecated alias — ContextForge uses token auth, not Django superusers.

### Function `local_create_view_admin`

```python
local_create_view_admin() -> None
```

Deprecated: View was replaced by ContextForge.

### Function `local_init_command`

```python
local_init_command(yes: Annotated[bool, {'arguments': ["'--yes'", "'-y'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-confirm config overwrite prompts.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, skip_auth: Annotated[bool, {'arguments': ["'--skip-auth'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Skip operator login (not recommended).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Bootstrap local development: config skeleton + operator login.

### Function `local_up_command`

```python
local_up_command(tui: Annotated[bool, {'arguments': ["'--tui'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Launch TUI with per-service log tabs.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Start the fully local, gracefully degraded platform.

### Function `main_callback`

```python
main_callback(_ctx, config_dir: Annotated[str | None, {'arguments': ["'--config-dir'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main_callback', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to the directory containing configuration files.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main_callback', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Global callback — passes CLI-level options to subcommands via context.

### Function `status`

```python
status() -> None
```

Check running services and external integrations.

### Function `up`

```python
up(ctx, tui: Annotated[bool, {'arguments': ["'--tui'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'up', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Launch TUI with per-service log tabs.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'up', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Start local platform with config-driven Redis/Shield wiring.

### Function `version`

```python
version() -> None
```

Show ContextUnity version.

## `contextunity.cli.operator_policy`

Path: `packages/cli/src/contextunity/cli/operator_policy.py`

Shared operator credential validation for CLI token resolution.

### Function `validate_profile_for_use`

```python
validate_profile_for_use(profile: CredentialProfile, *, brain_url: str) -> None
```

Ensure a stored profile matches the Brain endpoint the CLI will call.

## `contextunity.cli.project_registry_schema`

Path: `packages/cli/src/contextunity/cli/project_registry_schema.py`

Backward-compatible re-exports — prefer ``contextunity.cli.introspection_client``.

## `contextunity.cli.tui`

Path: `packages/cli/src/contextunity/cli/tui/__init__.py`

TUI package — Textual-based supervisor dashboard.

### Function `run_tui`

```python
run_tui(*, dev_mode: bool = False) -> None
```

## `contextunity.cli.tui.app`

Path: `packages/cli/src/contextunity/cli/tui/app.py`

TUI mode for LocalSupervisor — Textual app with per-service log tabs.

### Class `SupervisorTUI`

```python
class SupervisorTUI
```

ContextUnity Local Platform — TUI.

## `contextunity.cli.tui.app.SupervisorTUI`

Path: `packages/cli/src/contextunity/cli/tui/app.py`

### Function `action_restart_all`

```python
action_restart_all() -> None
```

### Function `action_show_projects`

```python
action_show_projects() -> None
```

Switch to Projects tab and refresh.

### Function `action_switch_tab`

```python
action_switch_tab(tab_id: str) -> None
```

### Function `compose`

```python
compose() -> ComposeResult
```

### Function `on_mount`

```python
on_mount() -> None
```

### Function `on_tabbed_content_tab_activated`

```python
on_tabbed_content_tab_activated(event) -> None
```

Refresh projects whenever the Projects tab is activated.

### Function `on_unmount`

```python
on_unmount() -> None
```

## `contextunity.cli.tui.config`

Path: `packages/cli/src/contextunity/cli/tui/config.py`

TUI Config tab renderer — extracted from tui.py for modularity.

### Function `render_config_tab`

```python
render_config_tab(log: RichLog) -> None
```

Render configuration details into the Config tab RichLog widget.

## `contextunity.cli.tui.projects`

Path: `packages/cli/src/contextunity/cli/tui/projects.py`

Project-card UI helpers for CLI TUI.

### Class `ProjectCard`

```python
class ProjectCard
```

Single project column in the Projects tab.

### Function `introspect_registrations`

```python
introspect_registrations() -> list[IntrospectionProjectWire]
```

Call IntrospectRegistrations on the local Router via gRPC.

### Function `render_project_content`

```python
render_project_content(project_id: str, data: IntrospectionProjectWire) -> str
```

Render one project card body.

## `contextunity.cli.tui.services`

Path: `packages/cli/src/contextunity/cli/tui/services.py`

TUI subprocess lifecycle — start, stop, restart managed services.

### Class `ServiceProcessManager`

```python
class ServiceProcessManager
```

Owns subprocess lifecycle for TUI-managed services.

## `contextunity.cli.tui.services.ServiceProcessManager`

Path: `packages/cli/src/contextunity/cli/tui/services.py`

### Function `clear_killed`

```python
clear_killed() -> None
```

### Function `close_pipes`

```python
close_pipes() -> None
```

Close stdout pipes to unblock any threads blocked on readline().

### Function `is_intentionally_killed`

```python
is_intentionally_killed(pid: int) -> bool
```

Check if a PID was killed by us (suppress crash log).

### Function `kill_all`

```python
kill_all() -> None
```

Send SIGTERM to all process groups without blocking waits.

### Function `restart_one`

```python
restart_one(name: str) -> [bytes]
```

Stop then start a single service.  Returns the new Popen.

### Function `start_all`

```python
start_all(services: tuple[str, ...]) -> dict[str, [bytes]]
```

Start every service.  Returns {name: proc} map for reader setup.

### Function `start_one`

```python
start_one(name: str) -> [bytes]
```

Start a single service and return the Popen handle.

### Function `stop_all`

```python
stop_all() -> None
```

Two-phase bulk shutdown: SIGTERM all, then wait with SIGKILL fallback.

### Function `stop_one`

```python
stop_one(name: str) -> None
```

Stop a single service subprocess.

## `contextunity.cli.tui.widgets`

Path: `packages/cli/src/contextunity/cli/tui/widgets.py`

BufferedRichLog — RichLog with ring buffer and automatic reflow on resize.

### Class `BufferedRichLog`

```python
class BufferedRichLog
```

RichLog that stores raw lines and re-renders on terminal resize.

## `contextunity.cli.tui.widgets.BufferedRichLog`

Path: `packages/cli/src/contextunity/cli/tui/widgets.py`

### Function `iter_buffer_lines`

```python
iter_buffer_lines() -> tuple[str, ...]
```

Return a snapshot of buffered raw log lines (newest retained).

### Function `on_resize`

```python
on_resize(event: Resize) -> None
```

Reflow content when widget width changes.

### Function `write`

```python
write(content: object, width: int | None = None, expand: bool = False, shrink: bool = True, scroll_end: bool | None = None, animate: bool = False) -> Self
```

Write content and store raw text in ring buffer.

## `contextunity.cli.watcher`

Path: `packages/cli/src/contextunity/cli/watcher.py`

File watcher utility for contextunity CLI.

### Function `watch_and_reload`

```python
watch_and_reload(on_change: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'watch_and_reload', 'name': 'str'}]}, None], debounce_ms: int = 500, project_root: Path | None = None) -> None
```

Watch service paths and call on_change(service_name) when files change.


# ==========================================================================
# FILE: docs/reference/api/packages-core.md
# ==========================================================================

# ContextUnity Core

Generated from Python AST and docstrings with Griffe.

Component: `packages-core`
Package: `contextunity.core`
Code path: `packages/core`
Role: Kernel, SDK, ContextUnit, auth, config, discovery, manifest contracts.

Modules: `167`
Public classes/functions/methods: `581`

## `contextunity.core`

Path: `packages/core/src/contextunity/core/__init__.py`

ContextUnity Core — shared kernel for the service mesh.

## `contextunity.core.authz`

Path: `packages/core/src/contextunity/core/authz/__init__.py`

Unified authorization for ContextUnity.

## `contextunity.core.authz.access_manager`

Path: `packages/core/src/contextunity/core/authz/access_manager.py`

Canonical AccessManager — unified authorization gate for providers/sinks.

### Class `AccessManager`

```python
class AccessManager
```

Canonical authorization gate for providers/sinks.

## `contextunity.core.authz.access_manager.AccessManager`

Path: `packages/core/src/contextunity/core/authz/access_manager.py`

### Function `verify_read`

```python
verify_read(token: ContextToken, *, permission: str | None = None) -> None
```

Verify read permission.

### Function `verify_unit_read`

```python
verify_unit_read(unit: ContextUnit, token: ContextToken) -> None
```

Verify that a token is authorized to read the given ContextUnit.

### Function `verify_unit_write`

```python
verify_unit_write(unit: ContextUnit, token: ContextToken) -> None
```

Verify that a token is authorized to write to the given ContextUnit.

### Function `verify_write`

```python
verify_write(token: ContextToken, *, permission: str | None = None) -> None
```

Verify write permission.

## `contextunity.core.authz.context`

Path: `packages/core/src/contextunity/core/authz/context.py`

Verified auth context — canonical runtime identity after interceptor verification.

### Class `VerifiedAuthContext`

```python
class VerifiedAuthContext
```

Verified caller identity after interceptor token verification.

### Function `get_auth_context`

```python
get_auth_context() -> VerifiedAuthContext | None
```

Get the verified auth context for the current async task.

### Function `require_auth_context`

```python
require_auth_context() -> VerifiedAuthContext
```

Get the verified auth context or raise.

### Function `reset_auth_context`

```python
reset_auth_context() -> None
```

Reset the auth context (for testing).

### Function `set_auth_context`

```python
set_auth_context(ctx: VerifiedAuthContext) -> None
```

Set the verified auth context for the current async task.

## `contextunity.core.authz.context.VerifiedAuthContext`

Path: `packages/core/src/contextunity/core/authz/context.py`

### Function `can_access_tenant`

```python
can_access_tenant(tenant_id: str) -> bool
```

Check if this context authorizes access to a tenant.

### Function `from_token`

```python
from_token(cls, token: ContextToken, token_string: str, *, project_id: str | None = None, caller_kind: Literal['project', 'service', 'user', 'admin'] | None = None, active_tenant: str | None = None) -> VerifiedAuthContext
```

Create from a verified ContextToken.

### Function `has_permission`

```python
has_permission(permission: str) -> bool
```

Check if this context has a permission (expansion-aware).

## `contextunity.core.authz.engine`

Path: `packages/core/src/contextunity/core/authz/engine.py`

Unified authorization engine for ContextUnity.

### Class `AuthzDecision`

```python
class AuthzDecision
```

Result of an authorization check.

### Function `authorize`

```python
authorize(auth: VerifiedAuthContext | ContextToken, *, permission: str | None = None, tenant_id: str | None = None, tool_name: str | None = None, tool_scope: str | None = None, tool_policy: ToolPolicy | None = None, graph_name: str | None = None, registration_project_id: str | None = None, service: str = '', rpc_name: str = '') -> AuthzDecision
```

Unified authorization decision.

## `contextunity.core.authz.engine.AuthzDecision`

Path: `packages/core/src/contextunity/core/authz/engine.py`

### Function `require`

```python
require() -> None
```

Raise PermissionError if authorization was denied.

## `contextunity.core.cli`

Path: `packages/core/src/contextunity/core/cli/__init__.py`

CLI package -- ``cu`` command-line tool for token minting, validation, and manifest inspection.

## `contextunity.core.cli.main`

Path: `packages/core/src/contextunity/core/cli/main.py`

ContextUnity Core CLI.

### Function `main`

```python
main(argv: list[str] | None = None) -> None
```

Entry point for the contextunity-core CLI application.

### Function `mint_hmac`

```python
mint_hmac()
```

Generate a new CU_PROJECT_SECRET for project integration.

### Function `mint_redis`

```python
mint_redis()
```

Print a deprecation notice for REDIS_SECRET_KEY minting.

### Function `mint_shield`

```python
mint_shield()
```

Generate a new SHIELD_MASTER_KEY for contextunity.shield Enterprise.

### Function `validate_manifest`

```python
validate_manifest(manifest_path: str)
```

Validate a contextunity.project.yaml File against the core Pydantic schemas.

## `contextunity.core.cli.mint`

Path: `packages/core/src/contextunity/core/cli/mint.py`

### Function `generate_hmac_secret`

```python
generate_hmac_secret(urlsafe: bool = False) -> str
```

Generate a new 32-byte secure random secret for HMAC or Fernet.

### Function `mint_hmac`

```python
mint_hmac() -> None
```

Handle the 'hmac' subcommand.

### Function `mint_redis`

```python
mint_redis() -> None
```

Handle the deprecated 'redis' subcommand.

### Function `mint_shield`

```python
mint_shield() -> None
```

Handle the 'shield' subcommand.

## `contextunity.core.cli.validate`

Path: `packages/core/src/contextunity/core/cli/validate.py`

CLI script to validate ContextUnity Project manifests.

### Function `cmd_validate`

```python
cmd_validate(args) -> int
```

Execute the manifest validation routine.

### Function `main`

```python
main(argv: list[str] | None = None) -> int
```

Entry point for the manifest validation CLI script.

## `contextunity.core.config`

Path: `packages/core/src/contextunity/core/config/__init__.py`

Shared configuration contract for ContextUnity services.

## `contextunity.core.config.env`

Path: `packages/core/src/contextunity/core/config/env.py`

Environment variable helpers and systemd-creds secret reader.

### Function `get_bool_env`

```python
get_bool_env(name: str, default: bool | None = None) -> bool | None
```

Read a boolean environment variable (true/false/yes/no/1/0/on/off).

### Function `get_env`

```python
get_env(name: str, default: str | None = None) -> str | None
```

Read a stripped environment variable, returning default when empty or absent.

### Function `read_credential`

```python
read_credential(cred_name: str, fallback_value: str | None = None) -> str
```

Read a secret: systemd-creds first, then env var, then explicit fallback.

### Function `set_env_default`

```python
set_env_default(name: str, value: str) -> None
```

Set an environment variable default value if not already present.

## `contextunity.core.config.factory`

Path: `packages/core/src/contextunity/core/config/factory.py`

Config factory — builds SharedConfig and ServiceConfig from YAML + env/creds.

### Class `ServiceConfigRegistry`

```python
class ServiceConfigRegistry
```

Centralised singleton manager for ServiceConfig subclasses.

### Function `get_core_config`

```python
get_core_config() -> SharedConfig
```

Get or instantiate the global cached SharedConfig singleton.

### Function `load_service_config`

```python
load_service_config(cls: type[_T], service_name: str, *, extra_env: ConfigMapping | None = None, env_mappings: dict[str, str] | None = None, config_path: str | Path | None = None, fallback_dirs: list[Path] | None = None) -> _T
```

Build a service config from YAML file + env/creds overrides.

### Function `reset_core_config`

```python
reset_core_config() -> None
```

Reset the cached singleton so the next ``get_core_config()`` re-reads env.

## `contextunity.core.config.factory.ServiceConfigRegistry`

Path: `packages/core/src/contextunity/core/config/factory.py`

### Function `get`

```python
get() -> _T
```

### Function `reset`

```python
reset() -> None
```

### Function `set`

```python
set(config: _T) -> None
```

## `contextunity.core.config.loader`

Path: `packages/core/src/contextunity/core/config/loader.py`

Config file discovery and loading — YAML and TOML.

### Function `load_config_file`

```python
load_config_file(path: Path) -> ConfigMapping
```

Load a YAML or TOML file and return its top-level dict.

### Function `read_service_file`

```python
read_service_file(service_name: str, *, fallback_dirs: list[Path] | None = None) -> ConfigMapping
```

Load config file for a service (YAML or TOML).

## `contextunity.core.config.models`

Path: `packages/core/src/contextunity/core/config/models.py`

Configuration models — Pydantic schemas for ContextUnity config.

### Class `LogLevel`

```python
class LogLevel
```

Standard log levels for all services.

### Class `RedisConfig`

```python
class RedisConfig
```

Redis connection and connectivity configuration.

### Class `ServiceConfig`

```python
class ServiceConfig
```

Base configuration for ContextUnity services.

### Class `SharedConfig`

```python
class SharedConfig
```

Shared configuration contract for all ContextUnity services.

### Class `SharedSecurityConfig`

```python
class SharedSecurityConfig
```

Security configuration for all ContextUnity services.

## `contextunity.core.config.models.RedisConfig`

Path: `packages/core/src/contextunity/core/config/models.py`

### Function `validate_url`

```python
validate_url(cls, v: str) -> str
```

Validate that the Redis connection URL uses an allowed scheme.

## `contextunity.core.config.models.SharedConfig`

Path: `packages/core/src/contextunity/core/config/models.py`

### Function `model_post_init`

```python
model_post_init(__context: object) -> None
```

Enforce configuration constraints after model initialization.

### Function `validate_log_level`

```python
validate_log_level(cls, v: object) -> LogLevel
```

Convert a string representation of a log level to the LogLevel enum.

## `contextunity.core.config.paths`

Path: `packages/core/src/contextunity/core/config/paths.py`

Operator state paths — shared config directory and credentials file resolution.

### Function `default_operator_fallback_dirs`

```python
default_operator_fallback_dirs() -> tuple[Path, ...]
```

Config search dirs when ``CU_CONFIG_DIR`` is unset (cwd first).

### Function `resolve_config_dir`

```python
resolve_config_dir(*, fallback_dirs: Sequence[Path] | None = None) -> Path
```

Return the effective ContextUnity config/state directory.

### Function `resolve_credentials_path`

```python
resolve_credentials_path(*, fallback_dirs: Sequence[Path] | None = None) -> Path
```

Return the operator credentials file path.

### Function `resolve_operator_profile`

```python
resolve_operator_profile(*, default: str = 'local') -> str
```

Active credentials profile name (``local`` when unset).

## `contextunity.core.discovery`

Path: `packages/core/src/contextunity/core/discovery/__init__.py`

Service discovery for ContextUnity services.

## `contextunity.core.discovery.client`

Path: `packages/core/src/contextunity/core/discovery/client.py`

Typed Redis client adapter for discovery operations.

### Class `SyncRedisClient`

```python
class SyncRedisClient
```

Typed sync Redis client with ``decode_responses=True``.

## `contextunity.core.discovery.client.SyncRedisClient`

Path: `packages/core/src/contextunity/core/discovery/client.py`

### Function `close`

```python
close() -> None
```

Close the underlying Redis client connection pool.

### Function `delete`

```python
delete(key: str) -> None
```

Remove a key and its value from the Redis store.

### Function `get`

```python
get(key: str) -> str | None
```

Retrieve the string value associated with a key.

### Function `keys`

```python
keys(pattern: str) -> list[str]
```

Find all keys matching the given pattern.

### Function `scan`

```python
scan(*, cursor: int = 0, match: str | None = None, count: int | None = None) -> tuple[int, list[str]]
```

Iterate Redis keys via ``SCAN`` with typed cursor/key batch results.

### Function `set`

```python
set(key: str, value: str) -> None
```

Store a string value in Redis.

### Function `setex`

```python
setex(key: str, ttl: int, value: str) -> None
```

Store a string value in Redis with a specified time-to-live expiration.

## `contextunity.core.discovery.config`

Path: `packages/core/src/contextunity/core/discovery/config.py`

Shared configuration helpers for service discovery.

## `contextunity.core.discovery.resolve`

Path: `packages/core/src/contextunity/core/discovery/resolve.py`

Service endpoint resolution with 3-tier fallback strategy.

### Function `resolve_service_endpoint`

```python
resolve_service_endpoint(service_type: str, *, configured_host: str = '', default_host: str = '', tenant_id: str | None = None) -> str
```

Resolve a service endpoint using a 3-tier strategy.

## `contextunity.core.discovery.services`

Path: `packages/core/src/contextunity/core/discovery/services.py`

Service registration, heartbeat, and discovery via Redis.

### Class `ServiceInfo`

```python
class ServiceInfo
```

Information about a running service instance.

### Function `deregister_service`

```python
deregister_service(service: str, instance: str, redis_url: str | None = None) -> None
```

Explicitly deregister a service instance.

### Function `discover_endpoints`

```python
discover_endpoints(service_type: str, tenant_id: str | None = None, redis_url: str | None = None) -> dict[str, str]
```

Discover endpoints for a service type, returning a mapping of instance names to endpoints.

### Function `discover_services`

```python
discover_services(service_type: str | None = None, tenant_id: str | None = None, redis_url: str | None = None) -> list[ServiceInfo]
```

Discover running service instances matching criteria from Redis.

### Function `register_service`

```python
register_service(service: str, instance: str, endpoint: str, redis_url: str | None = None, tenants: list[str] | None = None, metadata: JsonDict | None = None) -> [None] | None
```

Register a service instance in Redis and start the heartbeat loop.

## `contextunity.core.discovery.services.ServiceInfo`

Path: `packages/core/src/contextunity/core/discovery/services.py`

### Function `serves_tenant`

```python
serves_tenant(tenant_id: str) -> bool
```

Check if this service instance serves the given tenant.

## `contextunity.core.dlq`

Path: `packages/core/src/contextunity/core/dlq.py`

Minimal dead-letter queue primitives for replayable diagnostic events.

### Class `DlqWriter`

```python
class DlqWriter
```

Minimal DLQ-0 interface: append an event, replay everything written.

### Class `LocalFileDlqWriter`

```python
class LocalFileDlqWriter
```

Append-only JSONL DLQ writer; replay reads one event per line in order.

## `contextunity.core.dlq.DlqWriter`

Path: `packages/core/src/contextunity/core/dlq.py`

### Function `replay`

```python
replay() -> AsyncIterator[JsonDict]
```

### Function `write`

```python
write(event: JsonDict) -> None
```

## `contextunity.core.dlq.LocalFileDlqWriter`

Path: `packages/core/src/contextunity/core/dlq.py`

### Function `clear`

```python
clear() -> None
```

Remove all replayed/acknowledged events — call after a successful replay.

### Function `replay`

```python
replay() -> AsyncIterator[JsonDict]
```

### Function `write`

```python
write(event: JsonDict) -> None
```

## `contextunity.core.ed25519`

Path: `packages/core/src/contextunity/core/ed25519.py`

Ed25519 asymmetric signing backend.

### Class `Ed25519Backend`

```python
class Ed25519Backend
```

Ed25519 asymmetric signing backend.

## `contextunity.core.ed25519.Ed25519Backend`

Path: `packages/core/src/contextunity/core/ed25519.py`

### Function `generate_keypair`

```python
generate_keypair(private_key_path: str, public_key_path: str) -> None
```

Generate a new Ed25519 keypair and save to PEM files.

### Function `sign`

```python
sign(payload: bytes) -> SignedPayload
```

Sign payload with Ed25519 private key.

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify Ed25519 signature and return payload.

## `contextunity.core.exceptions`

Path: `packages/core/src/contextunity/core/exceptions.py`

Unified exception hierarchy for ContextUnity.

### Class `ConfigurationError`

```python
class ConfigurationError
```

Invalid or missing configuration.

### Class `ContextUnityError`

```python
class ContextUnityError
```

Base exception for all ContextUnity services.

### Class `DatabaseConnectionError`

```python
class DatabaseConnectionError
```

Failed to connect to the database.

### Class `ErrorDetails`

```python
class ErrorDetails
```

Well-known optional keys in ``ContextUnityError.details``.

### Class `ErrorRegistry`

```python
class ErrorRegistry
```

Registry for mapping internal error codes to concrete exception classes.

### Class `PlatformServiceError`

```python
class PlatformServiceError
```

Platform service (Brain/Shield/Zero/Worker) call failure.

### Class `ProviderError`

```python
class ProviderError
```

Storage/Provider layer failure.

### Class `RedisConnectionError`

```python
class RedisConnectionError
```

Redis connection failure (timeout, TLS mismatch, auth error).

### Class `RedisNotAvailable`

```python
class RedisNotAvailable
```

Redis package is not installed in this environment.

### Class `ResourceFetchError`

```python
class ResourceFetchError
```

Failed to fetch an external resource (transport, timeout, or non-2xx status).

### Class `SecurityError`

```python
class SecurityError
```

Authorization/security failure (token missing/invalid/expired).

### Class `ServiceStartupError`

```python
class ServiceStartupError
```

A service failed to start during local platform bootstrap.

### Class `ShieldDecryptionError`

```python
class ShieldDecryptionError
```

Shield database decryption failed due to invalid master key or mismatched secrets.

### Class `StorageError`

```python
class StorageError
```

Specific error for database or storage operations.

### Class `TamperDetectedError`

```python
class TamperDetectedError
```

Prompt integrity violation — signature does not match content.

### Class `register_error`

```python
class register_error
```

Class decorator that registers an exception subclass under a stable code.

## `contextunity.core.exceptions.ErrorRegistry`

Path: `packages/core/src/contextunity/core/exceptions.py`

### Function `all_codes`

```python
all_codes(cls) -> list[str]
```

Get all registered error codes.

### Function `from_code`

```python
from_code(cls, code: str, message: str = '', details: object = {}) -> ContextUnityError
```

Instantiate a ContextUnityError subclass using its registered error code.

### Function `get`

```python
get(cls, code: str) -> type[ContextUnityError] | None
```

Retrieve the exception class mapped to the given error code.

### Function `register`

```python
register(cls, code: str, error_class: type[ContextUnityError]) -> None
```

Register an error code mapping to an exception class.

## `contextunity.core.faults`

Path: `packages/core/src/contextunity/core/faults.py`

Shared fault taxonomy.

### Class `FaultEvent`

```python
class FaultEvent
```

DebugBus-ready typed event envelope — the DLQ-0 record body used

### Function `classify_exception`

```python
classify_exception(exc: BaseException) -> FaultClass
```

Best-effort classification of a raised exception into a fault class.

### Function `fault_event`

```python
fault_event(exc: BaseException, *, event_type: str, error_code: str, tenant_id: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, synapse_id: str | None = None, ref_kind: str | None = None, ref_id: str | None = None, content_hash: str | None = None, retryable: bool = False, provenance: list[str] | None = None, fault_class: FaultClass | None = None, service: str | None = None, component: str | None = None, phase: int | None = None, metadata: JsonDict | None = None) -> JsonDict
```

Shape any exception as a DebugBus-ready event envelope.

### Function `is_fault_class`

```python
is_fault_class(value: object) -> TypeGuard[FaultClass]
```

Narrow an arbitrary value to ``FaultClass`` if it's one of the five.

### Function `penalizes_agent_q`

```python
penalizes_agent_q(fault_class: FaultClass | None) -> bool
```

Whether this fault class is allowed to automatically degrade Q-values.

## `contextunity.core.grpc_client_errors`

Path: `packages/core/src/contextunity/core/grpc_client_errors.py`

Client-side gRPC error humanization for SDK callers.

### Function `humanize_grpc_client_error`

```python
humanize_grpc_client_error(exc: Exception, *, service: str, rpc_name: str) -> str
```

Extract a clean, one-line error message from a gRPC client exception.

### Function `wrap_client_error`

```python
wrap_client_error(service: str, rpc_name: str) -> [None]
```

Context manager to intercept gRPC client errors and raise a humanized PlatformServiceError.

## `contextunity.core.grpc_errors`

Path: `packages/core/src/contextunity/core/grpc_errors.py`

gRPC error handling decorators for ContextUnity services.

### Function `get_grpc_status_code`

```python
get_grpc_status_code(error: ContextUnityError)
```

Map a ContextUnityError to its corresponding gRPC StatusCode.

### Function `grpc_error_handler`

```python
grpc_error_handler(method: Callable[P, Coroutine[object, object, R]] | None = None, *, response_factory: GrpcUnaryErrorResponseFactory[R] | None = None) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'R'}], 'implicit': True}}], 'implicit': True}}]}, Callable[P, Coroutine[object, object, R]]] | Callable[P, Coroutine[object, object, R]]
```

Decorator for unary gRPC service methods to handle exceptions cleanly.

### Function `grpc_stream_error_handler`

```python
grpc_stream_error_handler(method: Callable[P, AsyncIterator[StreamItem]] | None = None, *, response_factory: GrpcStreamErrorResponseFactory[StreamItem] | None = None) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'AsyncIterator'}, 'slice': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'StreamItem'}}], 'implicit': True}}]}, Callable[P, AsyncIterator[StreamItem]]] | Callable[P, AsyncIterator[StreamItem]]
```

Decorator for streaming gRPC service methods to handle exceptions cleanly.

### Function `grpc_sync_error_handler`

```python
grpc_sync_error_handler(method: Callable[P, R] | None = None, *, response_factory: GrpcUnaryErrorResponseFactory[R] | None = None) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'P'}, {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'R'}], 'implicit': True}}]}, Callable[P, R | None]] | Callable[P, R | None]
```

Decorator for synchronous unary gRPC service methods to handle exceptions cleanly.

## `contextunity.core.grpc_metadata`

Path: `packages/core/src/contextunity/core/grpc_metadata.py`

gRPC invocation metadata normalization (L0 wire boundary).

### Class `GrpcInvocationContext`

```python
class GrpcInvocationContext
```

Minimal gRPC context surface for reading ``invocation_metadata``.

### Function `extract_bearer_token`

```python
extract_bearer_token(context: GrpcInvocationContext) -> str
```

Return the Bearer token string from ``authorization`` metadata, or ``""``.

### Function `invocation_metadata_as_dict`

```python
invocation_metadata_as_dict(raw_metadata: object) -> dict[str, str | bytes]
```

Normalize gRPC invocation metadata to a string-keyed mapping.

### Function `invocation_metadata_from_context`

```python
invocation_metadata_from_context(context: GrpcInvocationContext) -> dict[str, str | bytes]
```

Read and normalize ``context.invocation_metadata()``.

## `contextunity.core.grpc_metadata.GrpcInvocationContext`

Path: `packages/core/src/contextunity/core/grpc_metadata.py`

### Function `invocation_metadata`

```python
invocation_metadata() -> object
```

## `contextunity.core.grpc_utils`

Path: `packages/core/src/contextunity/core/grpc_utils.py`

TLS-aware gRPC channel and server credential factories.

### Function `bind_server_port`

```python
bind_server_port(server, port: int | str, service_name: str = 'service', *, host: str = '0.0.0.0', instance_name: str = '', config: SharedConfig | None = None) -> None
```

Bind gRPC server to port with TLS if configured, log security status.

### Function `create_channel`

```python
create_channel(target: str, config: SharedConfig | None = None)
```

Create an async gRPC channel — TLS if configured, insecure otherwise.

### Function `create_channel_sync`

```python
create_channel_sync(target: str, config: SharedConfig | None = None)
```

Create a synchronous gRPC channel, applying TLS credentials if configured.

### Function `create_server_credentials`

```python
create_server_credentials(config: SharedConfig | None = None) -> | None
```

Create gRPC server TLS credentials based on current configuration.

### Function `graceful_shutdown`

```python
graceful_shutdown(server, service_name: str = 'service', *, heartbeat_task: [None] | None = None, before_stop: AsyncShutdownHook | None = None, grace: float = 2) -> None
```

Wait for SIGINT/SIGTERM, then gracefully stop the gRPC server.

### Function `start_grpc_server`

```python
start_grpc_server(server, service_type: str, port: int | str, *, host: str = '', instance_name: str = '', tenants: list[str] | None = None, redis_url: str | None = None, config: SharedConfig | None = None)
```

Bind port, start server, register in Redis for discovery.

### Function `tls_enabled`

```python
tls_enabled(config: SharedConfig | None = None) -> bool
```

Check if TLS transport is enabled in the provided/effective configuration.

## `contextunity.core.logging`

Path: `packages/core/src/contextunity/core/logging.py`

Centralized logging utilities for ContextUnity services.

### Class `ContextUnitFormatter`

```python
class ContextUnitFormatter
```

Custom formatter that includes trace_id and structured JSON output.

### Class `ContextUnitLoggerAdapter`

```python
class ContextUnitLoggerAdapter
```

Logger adapter that automatically adds trace_id and unit_id to log records.

### Function `get_contextunit_logger`

```python
get_contextunit_logger(name: str | None = None, trace_id: UUID | str | None = None, unit_id: UUID | str | None = None) -> ContextUnitLoggerAdapter
```

### Function `redact_secrets`

```python
redact_secrets(text: str, replacement: str = '[REDACTED]') -> str
```

Redact secret patterns from text.

### Function `safe_log_value`

```python
safe_log_value(value: object, limit: int = 240, redact: bool = True) -> str
```

Create a safe log value with preview and optional redaction.

### Function `safe_preview`

```python
safe_preview(value: object, limit: int = 240) -> str
```

Create a safe, length-bounded preview of a value for logging.

### Function `setup_logging`

```python
setup_logging(config: SharedConfig | None = None, json_format: bool | None = None, redact_secrets: bool = True, service_name: str | None = None) -> None
```

## `contextunity.core.logging.ContextUnitFormatter`

Path: `packages/core/src/contextunity/core/logging.py`

### Function `format`

```python
format(record) -> str
```

## `contextunity.core.logging.ContextUnitLoggerAdapter`

Path: `packages/core/src/contextunity/core/logging.py`

### Function `error_exc`

```python
error_exc(msg: str, args: object = (), *, exc: BaseException | None = None) -> None
```

### Function `process`

```python
process(msg: object, kwargs: MutableMapping[str, object]) -> tuple[object, MutableMapping[str, object]]
```

## `contextunity.core.manifest`

Path: `packages/core/src/contextunity/core/manifest/__init__.py`

Project manifest parsing, validation, and artifact generation.

## `contextunity.core.manifest.bundle_hash`

Path: `packages/core/src/contextunity/core/manifest/bundle_hash.py`

Deterministic hash for router registration bundle idempotency.

### Function `compute_registration_bundle_hash`

```python
compute_registration_bundle_hash(bundle: dict[str, object]) -> str
```

Compute a stable SHA-256 hash of a registration bundle.

## `contextunity.core.manifest.generators`

Path: `packages/core/src/contextunity/core/manifest/generators.py`

ContextUnity Manifest — ArtifactGenerator.

### Class `ArtifactGenerator`

```python
class ArtifactGenerator
```

Compiles a ContextUnityProject manifest into service-specific bundles.

## `contextunity.core.manifest.generators.ArtifactGenerator`

Path: `packages/core/src/contextunity/core/manifest/generators.py`

### Function `generate_router_registration_bundle`

```python
generate_router_registration_bundle(resolved_secrets: dict[str, str] | None = None) -> RouterRegistrationBundle
```

Create the Router registration bundle.

### Function `generate_worker_bindings`

```python
generate_worker_bindings() -> WorkerBindingsBundle
```

Create Worker schedule/workflow bindings.

## `contextunity.core.manifest.helpers`

Path: `packages/core/src/contextunity/core/manifest/helpers.py`

Shared helpers for manifest parsing.

### Function `parse_tool_ref`

```python
parse_tool_ref(value: str) -> tuple[str, str]
```

Parse a tool reference into (namespace, name).

### Function `validate_graph_source_shape`

```python
validate_graph_source_shape(*, has_inline: bool, has_template: bool, has_builtin: bool, template: str | None = None, overrides: Mapping[str, object] | None = None, nodes: Sequence[object] | None = None, edges: Sequence[object] | None = None, label: str = 'graph') -> None
```

Validate that a graph definition has exactly one source.

## `contextunity.core.manifest.models`

Path: `packages/core/src/contextunity/core/manifest/models.py`

ContextUnity Project Manifest Models.

### Class `BrainEmbedding`

```python
class BrainEmbedding
```

Specifies the embedding model configuration for the Brain service.

### Class `BrainSection`

```python
class BrainSection
```

Configuration for the Brain vector storage and knowledge graph service.

### Class `BrainStoragePolicy`

```python
class BrainStoragePolicy
```

Defines the retention and storage rules for the Brain service.

### Class `CommerceConnector`

```python
class CommerceConnector
```

Defines an integration endpoint for a specific commerce supplier or system.

### Class `CommerceSection`

```python
class CommerceSection
```

Configuration for commerce-specific integrations, suppliers, and sync flows.

### Class `CommerceSyncFlow`

```python
class CommerceSyncFlow
```

Defines the directionality and policy of a data synchronization flow.

### Class `ContextUnityMigrationOverlay`

```python
class ContextUnityMigrationOverlay
```

Migration overlay declaring temporary integration debt.

### Class `ContextUnityProject`

```python
class ContextUnityProject
```

v1alpha Target Schema for stable Canonical ContextUnity project integration.

### Class `IntegrationDocs`

```python
class IntegrationDocs
```

Specifies documentation integration generation paths.

### Class `IntegrationEnv`

```python
class IntegrationEnv
```

Specifies environment variable integration output paths.

### Class `IntegrationRegistration`

```python
class IntegrationRegistration
```

Specifies how a project registers with the ContextUnity ecosystem.

### Class `IntegrationSection`

```python
class IntegrationSection
```

Configuration for CLI integration hooks and manifest generation.

### Class `IntegrationTasks`

```python
class IntegrationTasks
```

Specifies task runner integration configuration.

### Class `IntegrationTesting`

```python
class IntegrationTesting
```

Specifies testing and validation overrides for integration scripts.

### Class `ManifestModel`

```python
class ManifestModel
```

Base Pydantic model for manifest schema sections.

### Class `ObservabilitySection`

```python
class ObservabilitySection
```

Defines health and readiness checks for the project infrastructure.

### Class `OverlayAcceptance`

```python
class OverlayAcceptance
```

Criteria defining the successful completion of the entire migration overlay.

### Class `OverlayAsIs`

```python
class OverlayAsIs
```

Current state baseline configuration describing legacy integration patterns.

### Class `OverlayGap`

```python
class OverlayGap
```

Defines a specific technical gap or debt item preventing canonical integration.

### Class `OverlayMigrationPath`

```python
class OverlayMigrationPath
```

A sequence of phases defining the roadmap to reach target integration.

### Class `OverlayPhase`

```python
class OverlayPhase
```

A discrete phase within the migration path to address one or more gaps.

### Class `OverlayProject`

```python
class OverlayProject
```

Target project reference for a migration overlay.

### Class `ProjectOwnership`

```python
class ProjectOwnership
```

Defines the code repository and team ownership for the project.

### Class `ProjectSection`

```python
class ProjectSection
```

Core identity and ownership configuration for a ContextUnity project.

### Class `RouterRegistrationBundle`

```python
class RouterRegistrationBundle
```

Compiled router registration bundle from ``ArtifactGenerator.generate_router_registration_bundle``.

### Class `SecretGroup`

```python
class SecretGroup
```

Env keys listed for bootstrap resolution (read from ``os.environ``, optionally synced to Shield).

### Class `ServiceEnablement`

```python
class ServiceEnablement
```

Flags for whether a specific ContextUnity service is enabled.

### Class `ServicesSection`

```python
class ServicesSection
```

Configuration indicating which mesh platform services this project uses.

### Class `ShieldSection`

```python
class ShieldSection
```

Configuration for the Shield service, including compliance and security modes.

### Class `WorkerBindingsBundle`

```python
class WorkerBindingsBundle
```

Compiled worker runtime bundle from ``ArtifactGenerator.generate_worker_bindings``.

_Module has 4 more public symbols; see JSON index for the complete list._

## `contextunity.core.manifest.models.ContextUnityMigrationOverlay`

Path: `packages/core/src/contextunity/core/manifest/models.py`

### Function `enforce_gap_coverage_for_bridges`

```python
enforce_gap_coverage_for_bridges() -> Self
```

Enforce matrix coverage: Every legacy bridge set to True must have an

## `contextunity.core.manifest.models.ContextUnityProject`

Path: `packages/core/src/contextunity/core/manifest/models.py`

### Function `enforce_service_presences`

```python
enforce_service_presences() -> Self
```

Ensure that if a service is marked as enabled in the services section, its corresponding config section is present.

## `contextunity.core.manifest.models.WorkerSection`

Path: `packages/core/src/contextunity/core/manifest/models.py`

### Function `validate_worker_modes`

```python
validate_worker_modes() -> Self
```

Validate that the declared worker mode aligns with the provided workflows and execution policies.

## `contextunity.core.manifest.router`

Path: `packages/core/src/contextunity/core/manifest/router.py`

Router section models for ContextUnity project manifests.

### Class `ModelsEmbeddingsPolicy`

```python
class ModelsEmbeddingsPolicy
```

Embeddings model selection policy.

### Class `ModelsLLMPolicy`

```python
class ModelsLLMPolicy
```

LLM model selection policy.

### Class `ModelsPolicy`

```python
class ModelsPolicy
```

Per-type model selection policy.

### Class `RetryPolicy`

```python
class RetryPolicy
```

Retry policy for model generation.

### Class `RouterEdge`

```python
class RouterEdge
```

Configuration for a routing edge between nodes in a Router graph.

### Class `RouterGraph`

```python
class RouterGraph
```

Configuration for a complete Router execution graph.

### Class `RouterLangfusePolicy`

```python
class RouterLangfusePolicy
```

Langfuse observability toggle and secret refs.

### Class `RouterManifestModel`

```python
class RouterManifestModel
```

### Class `RouterNode`

```python
class RouterNode
```

Configuration for an individual node within a Router graph.

### Class `RouterNodeMeta`

```python
class RouterNodeMeta
```

Optional resolver metadata for tool-bound nodes.

### Class `RouterPolicy`

```python
class RouterPolicy
```

Global execution policies for the Router, including allowed tools and model selection.

### Class `RouterSection`

```python
class RouterSection
```

The root configuration section for the Router service.

### Class `RouterStrictModel`

```python
class RouterStrictModel
```

### Class `ToolkitOverride`

```python
class ToolkitOverride
```

Per-tool config override within a toolkit reference.

### Class `ToolkitRef`

```python
class ToolkitRef
```

Reference to a FederatedToolkit class with optional overrides.

## `contextunity.core.manifest.router.ModelsEmbeddingsPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `val_default`

```python
val_default(cls, value: str) -> str
```

Validate that the default embeddings model is provider-qualified.

## `contextunity.core.manifest.router.ModelsLLMPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `val_default`

```python
val_default(cls, value: str) -> str
```

Validate that the default model is provider-qualified.

### Function `val_fallback`

```python
val_fallback(cls, value: list[str] | None) -> list[str] | None
```

Validate that all fallback models are provider-qualified.

### Function `validate_fallback_refs_length`

```python
validate_fallback_refs_length() -> Self
```

Ensure fallback and fallback_secret_refs have the same length if both are provided.

## `contextunity.core.manifest.router.RetryPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `validate_delay_bounds`

```python
validate_delay_bounds() -> Self
```

Ensure max_delay_ms is greater than or equal to base_delay_ms.

## `contextunity.core.manifest.router.RouterEdge`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `validate_edge`

```python
validate_edge() -> Self
```

Validate that the edge has a valid destination or condition.

## `contextunity.core.manifest.router.RouterGraph`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `validate_graph`

```python
validate_graph() -> Self
```

Validate the structural shape and source configuration of the graph.

## `contextunity.core.manifest.router.RouterNode`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `infer_node_type`

```python
infer_node_type() -> Self
```

Infer node type when omitted in manifest for better DX.

### Function `validate_tool_binding`

```python
validate_tool_binding(cls, v: str | list[str] | None) -> str | list[str] | None
```

Validate tool_binding format.

### Function `validate_tool_refs`

```python
validate_tool_refs(cls, v: list[str] | None) -> list[str] | None
```

Validate tool ref format: required namespace prefix + identifier.

## `contextunity.core.manifest.router.RouterPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `check_models_policy_mutually_exclusive`

```python
check_models_policy_mutually_exclusive() -> Self
```

Ensure only one of models_ref or models is specified.

## `contextunity.core.manifest.router.RouterSection`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `auto_populate_graph_ids`

```python
auto_populate_graph_ids() -> Self
```

Auto-set RouterGraph.id from its map key if omitted.

## `contextunity.core.manifest.tenants`

Path: `packages/core/src/contextunity/core/manifest/tenants.py`

Project tenant scope resolution for registration and execution.

### Function `apply_allowed_tenants_to_bundle`

```python
apply_allowed_tenants_to_bundle(bundle: RouterRegistrationBundle, project: ProjectSection) -> None
```

Populate ``allowed_tenants`` on a compiled bundle.

### Function `parse_allowed_tenants_field`

```python
parse_allowed_tenants_field(raw: object) -> list[str] | None
```

Parse a manifest ``allowed_tenants`` list, ignoring empty entries.

### Function `require_token_covers_allowed_tenants`

```python
require_token_covers_allowed_tenants(caller: object, *, allowed_tenants: list[str], project_id: str) -> None
```

Require registration caller token scope to cover the full project tenant set.

### Function `resolve_bundle_allowed_tenants`

```python
resolve_bundle_allowed_tenants(bundle: dict[str, object]) -> list[str]
```

Resolve allowed tenants from a registration bundle payload.

### Function `resolve_effective_allowed_tenants`

```python
resolve_effective_allowed_tenants(*, project_tenants: list[str], graph_tenants: list[str] | None = None, node_tenants: list[str] | None = None, token_tenants: tuple[str, ...] | None = None, token_is_admin: bool = False) -> tuple[str, ...]
```

Resolve execution tenant scope: project → graph → node → token intersection.

### Function `resolve_project_allowed_tenants`

```python
resolve_project_allowed_tenants(project: ProjectSection) -> list[str]
```

Return explicit allowed tenants for a project manifest section.

### Function `validate_tenant_subset`

```python
validate_tenant_subset(narrower: list[str], *, project_scope: list[str], context: str) -> None
```

Validate that *narrower* tenants are declared within *project_scope*.

## `contextunity.core.narrowing`

Path: `packages/core/src/contextunity/core/narrowing.py`

Value-level narrowing helpers (L1 → L2) for arbitrary ``object`` values.

### Function `as_float`

```python
as_float(value: object, *, default: float = 0.0) -> float
```

### Function `as_int`

```python
as_int(value: object, *, default: int = 0) -> int
```

### Function `as_json_dict`

```python
as_json_dict(value: object) -> JsonDict
```

### Function `as_json_dict_list`

```python
as_json_dict_list(value: object) -> list[JsonDict]
```

### Function `as_json_dict_map`

```python
as_json_dict_map(value: object) -> dict[str, JsonDict]
```

### Function `as_str`

```python
as_str(value: object, *, default: str = '') -> str
```

### Function `as_str_list`

```python
as_str_list(value: object) -> list[str]
```

### Function `await_object`

```python
await_object(value: object) -> object
```

Await when *value* is awaitable; otherwise return it unchanged.

### Function `is_heterogeneous_tuple`

```python
is_heterogeneous_tuple(value: object) -> TypeGuard[tuple[object, ...]]
```

### Function `json_dict_list_as_json`

```python
json_dict_list_as_json(values: list[JsonDict]) -> list[JsonValue]
```

### Function `object_attr`

```python
object_attr(obj: object, name: str) -> object
```

Read an attribute without propagating ``getattr``'s ``Any``.

### Function `optional_str_field`

```python
optional_str_field(value: object, key: str) -> str | None
```

Return ``value[key]`` as ``str`` when ``value`` is a JSON dict.

### Function `related_name`

```python
related_name(parent: object, field: str) -> str
```

Read ``parent.field.name`` for optional Django FK/M2O relations.

### Function `str_list_as_json`

```python
str_list_as_json(values: list[str]) -> list[JsonValue]
```

### Function `tuple_item_at`

```python
tuple_item_at(value: object, index: int, *, default: object = '') -> object
```

Read a tuple index without propagating ``Unknown`` from heterogeneous tuples.

### Function `tuple_len`

```python
tuple_len(value: object) -> int
```

Return tuple length for heterogeneous tuple objects at service boundaries.

## `contextunity.core.operator_auth`

Path: `packages/core/src/contextunity/core/operator_auth.py`

Local operator token mint — single HMAC path for CLI, Forge, and MCP.

### Function `mint_local_operator_token`

```python
mint_local_operator_token(*, project_id: str, project_secret: str, allowed_tenants: tuple[str, ...] | None = None, ttl_s: float | None = None, agent_id: str = 'local:operator', user_id: str = 'local-operator') -> tuple[str, ContextToken, float]
```

Mint a local HMAC operator token.

## `contextunity.core.operator_credentials`

Path: `packages/core/src/contextunity/core/operator_credentials.py`

Operator credential store — shared by CLI and Forge (local platform).

### Class `CredentialProfile`

```python
class CredentialProfile
```

### Class `CredentialsFile`

```python
class CredentialsFile
```

### Function `brain_url_is_local`

```python
brain_url_is_local(brain_url: str) -> bool
```

### Function `clear_profile`

```python
clear_profile(profile: str | None = None, *, fallback_dirs: Sequence[Path] | None = None) -> bool
```

### Function `credential_is_expired`

```python
credential_is_expired(profile: CredentialProfile, *, now: float | None = None) -> bool
```

### Function `credential_target`

```python
credential_target(profile: CredentialProfile) -> str
```

### Function `has_active_local_operator_credentials`

```python
has_active_local_operator_credentials(profile: str | None = None, *, fallback_dirs: Sequence[Path] | None = None) -> bool
```

### Function `is_local_credential_kind`

```python
is_local_credential_kind(kind: str) -> bool
```

### Function `is_loopback_host`

```python
is_loopback_host(host: str) -> bool
```

### Function `is_remote_credential_kind`

```python
is_remote_credential_kind(kind: str) -> bool
```

### Function `list_profiles`

```python
list_profiles(*, fallback_dirs: Sequence[Path] | None = None) -> tuple[str, ...]
```

### Function `load_credentials`

```python
load_credentials(*, fallback_dirs: Sequence[Path] | None = None) -> CredentialsFile | None
```

### Function `load_profile`

```python
load_profile(profile: str | None = None, *, fallback_dirs: Sequence[Path] | None = None) -> CredentialProfile | None
```

### Function `load_profile_token`

```python
load_profile_token(profile: str | None = None, *, fallback_dirs: Sequence[Path] | None = None) -> str | None
```

### Function `normalize_service_url`

```python
normalize_service_url(url: str) -> str
```

Normalize host:port for credential audience matching.

### Function `save_profile`

```python
save_profile(profile_name: str, profile: CredentialProfile, *, fallback_dirs: Sequence[Path] | None = None) -> None
```

## `contextunity.core.parsing`

Path: `packages/core/src/contextunity/core/parsing.py`

JSON/YAML external boundary for ContextUnity core.

### Function `json_dumps`

```python
json_dumps(value: object, *, sort_keys: bool = False, ensure_ascii: bool = True, indent: int | None = None, default: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'json_dumps', 'name': 'object'}]}, object] | None = None) -> str
```

Serialize a Python object to a JSON string.

### Function `json_loads`

```python
json_loads(raw: bytes | str) -> WireValue
```

Parse JSON text into an untyped wire value tree.

### Function `yaml_load`

```python
yaml_load(stream: TextIO) -> WireValue
```

Parse YAML stream into an untyped wire value tree.

## `contextunity.core.passbyref`

Path: `packages/core/src/contextunity/core/passbyref.py`

PassByRef reference envelope helpers for large ContextUnit payloads.

### Class `BlackboardRefClient`

```python
class BlackboardRefClient
```

Structural subset of ``BrainClient`` PassByRef actually needs.

### Class `PassByRefEnvelope`

```python
class PassByRefEnvelope
```

### Class `PassByRefError`

```python
class PassByRefError
```

Base class for typed PassByRef resolution failures.

### Class `ReferenceExpiredError`

```python
class ReferenceExpiredError
```

### Class `ReferenceHashMismatchError`

```python
class ReferenceHashMismatchError
```

### Class `ReferenceMissingError`

```python
class ReferenceMissingError
```

### Class `ReferenceTenantMismatchError`

```python
class ReferenceTenantMismatchError
```

### Class `ReferenceUnsupportedKindError`

```python
class ReferenceUnsupportedKindError
```

### Function `content_hash_of`

```python
content_hash_of(content: Mapping[str, object]) -> str
```

Stable content hash shared by every PassByRef envelope builder and

### Function `is_pass_by_ref`

```python
is_pass_by_ref(payload: object) -> bool
```

True if ``payload`` is a PassByRef envelope rather than inline content.

### Function `maybe_pass_by_ref`

```python
maybe_pass_by_ref(unit: ContextUnit, *, tenant_id: str, scope_path: str, brain_client: BlackboardRefClient, threshold_bytes: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_PASSBYREF_THRESHOLD_BYTES'}, ttl_seconds: int | None = None, created_by: str | None = None) -> ContextUnit
```

Convert ``unit.payload`` to a PassByRef envelope if it exceeds the threshold.

### Function `payload_size_bytes`

```python
payload_size_bytes(payload: Mapping[str, object]) -> int
```

Serialized size of a payload — the threshold check operand.

### Function `resolve_pass_by_ref`

```python
resolve_pass_by_ref(unit: ContextUnit, *, tenant_id: str, brain_client: BlackboardRefClient) -> ContextUnit
```

Resolve a single PassByRef envelope back to its original payload.

### Function `resolve_pass_by_ref_batch`

```python
resolve_pass_by_ref_batch(units: list[ContextUnit], *, tenant_id: str, brain_client: BlackboardRefClient) -> list[ContextUnit]
```

Resolve many PassByRef envelopes with exactly one Brain read call.

### Function `to_debugbus_event`

```python
to_debugbus_event(error: PassByRefError, *, service: str, component: str = 'passbyref', trace_id: str | None = None, graph_run_id: str | None = None) -> JsonDict
```

Shape a :class:`PassByRefError` as a DebugBus-ready event, used as

## `contextunity.core.passbyref.BlackboardRefClient`

Path: `packages/core/src/contextunity/core/passbyref.py`

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> ContextUnitPayload
```

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: ContextUnitPayload, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> ContextUnitPayload
```

## `contextunity.core.permissions`

Path: `packages/core/src/contextunity/core/permissions/__init__.py`

Canonical permission registry and access tier profiles for ContextUnity.

## `contextunity.core.permissions.access`

Path: `packages/core/src/contextunity/core/permissions/access.py`

Access-check helpers for tools, graphs, and registration.

### Function `check_tool_scope`

```python
check_tool_scope(permissions: tuple[str, ...] | list[str], tool_name: str, scope: str, policy: ToolPolicy | None = None) -> str
```

Combined authorization + policy check for a tool operation.

### Function `extract_tool_names`

```python
extract_tool_names(permissions: tuple[str, ...] | list[str]) -> frozenset[str]
```

Extract concrete tool names from a permission set.

### Function `has_graph_access`

```python
has_graph_access(permissions: tuple[str, ...] | list[str], graph_name: str) -> bool
```

Check if a permission set grants access to a specific graph.

### Function `has_introspection_access`

```python
has_introspection_access(permissions: tuple[str, ...] | list[str], project_id: str) -> bool
```

Check if a permission set grants manifest introspection for *project_id*.

### Function `has_registration_access`

```python
has_registration_access(permissions: tuple[str, ...] | list[str], project_id: str) -> bool
```

Check if a permission set grants tool registration for project_id.

### Function `has_tool_access`

```python
has_tool_access(permissions: tuple[str, ...] | list[str], tool_name: str) -> bool
```

Check if a permission set grants access to a specific tool.

### Function `has_tool_scope_access`

```python
has_tool_scope_access(permissions: tuple[str, ...] | list[str], tool_name: str, scope: str) -> bool
```

Check if a permission set grants access to a tool at a specific scope.

## `contextunity.core.permissions.constants`

Path: `packages/core/src/contextunity/core/permissions/constants.py`

Permission constants and namespace tiers for ContextUnity.

### Class `Permissions`

```python
class Permissions
```

Canonical permission constants for ContextUnity.

### Class `UserNamespace`

```python
class UserNamespace
```

Access tier within a tenant.

## `contextunity.core.permissions.constants.Permissions`

Path: `packages/core/src/contextunity/core/permissions/constants.py`

### Function `graph`

```python
graph(name: str) -> str
```

Build a permission string for a specific graph by name.

### Function `introspect`

```python
introspect(project_id: str) -> str
```

Build a project-specific manifest introspection permission.

### Function `register`

```python
register(project_id: str) -> str
```

Build a project-specific registration permission.

### Function `service`

```python
service(domain: str, action: str) -> str
```

Build a permission string from domain and action.

### Function `tool`

```python
tool(name: str, scope: str | None = None) -> str
```

Build a permission string for a specific tool, optionally scoped.

## `contextunity.core.permissions.inheritance`

Path: `packages/core/src/contextunity/core/permissions/inheritance.py`

Permission inheritance, expansion, and access-tier profiles.

### Function `expand_permissions`

```python
expand_permissions(permissions: tuple[str, ...] | list[str]) -> tuple[str, ...]
```

Expand permissions by resolving inheritance.

## `contextunity.core.permissions.policy`

Path: `packages/core/src/contextunity/core/permissions/policy.py`

Tool scope and policy system for fine-grained tool access control.

### Class `ToolPolicy`

```python
class ToolPolicy
```

Defines risk classification per scope for a tool.

### Class `ToolRisk`

```python
class ToolRisk
```

Risk classification for a tool operation.

### Class `ToolScope`

```python
class ToolScope
```

Operation scope within a tool.

## `contextunity.core.permissions.policy.ToolPolicy`

Path: `packages/core/src/contextunity/core/permissions/policy.py`

### Function `risk_for_scope`

```python
risk_for_scope(scope: str) -> str
```

Get risk level for a given scope.

## `contextunity.core.permissions.validation`

Path: `packages/core/src/contextunity/core/permissions/validation.py`

Shared validation logic for capability-based permissions.

### Function `validate_attenuation_permissions`

```python
validate_attenuation_permissions(parent_permissions: Iterable[str], requested_permissions: Sequence[str] | None) -> tuple[str, ...]
```

Validates that requested_permissions do not exceed parent_permissions.

### Function `validate_attenuation_tenants`

```python
validate_attenuation_tenants(parent_tenants: Iterable[str], requested_tenants: Sequence[str] | None, *, parent_is_admin: bool = False) -> tuple[str, ...]
```

Validate tenant narrowing for delegated/attenuated tokens.

## `contextunity.core.sdk`

Path: `packages/core/src/contextunity/core/sdk/__init__.py`

ContextUnit SDK - Core data structures and clients for ContextUnity protocol.

## `contextunity.core.sdk.bootstrap`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/__init__.py`

ContextUnity SDK — Project Bootstrap.

## `contextunity.core.sdk.bootstrap.api`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/api.py`

SDK bootstrap entry point — ``register_and_start()``.

### Function `register_and_start`

```python
register_and_start(*, config: ProjectBootstrapConfig | None = None, prompt_map: PromptMap | None = None, tool_handler: ToolHandler | None = None, background: bool = True, start_executor: bool = True, graceful_fallback: bool = True, manifest_path: str = '', router_url: str = '', project_id: str = '') -> | None
```

Register project manifest with Router and start BiDi stream executor.

## `contextunity.core.sdk.bootstrap.client`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/client.py`

gRPC transport for SDK bootstrap.

### Function `do_register`

```python
do_register(router_url: str, project_id: str, payload: ToolPayload, backend: AuthBackend | None) -> str
```

Send RegisterManifest gRPC request to Router.

### Function `put_prompts_to_shield`

```python
put_prompts_to_shield(project_id: str, prompts: dict[str, str], shield_url: str, backend: AuthBackend | None, *, allowed_tenants: tuple[str, ...]) -> list[str]
```

Publish canonical node prompts to Shield via ``PutSecret``.

### Function `put_secrets_to_shield`

```python
put_secrets_to_shield(project_id: str, secrets: dict[str, str], shield_url: str, backend: AuthBackend | None, *, allowed_tenants: tuple[str, ...]) -> list[str]
```

Send API keys to Shield via PutSecret gRPC requests.

### Function `register_schedules`

```python
register_schedules(project_id: str, schedules: list[dict[str, WireValue]], backend: AuthBackend | None) -> int
```

Sync project schedules to the contextunity.worker service.

## `contextunity.core.sdk.bootstrap.helpers`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/helpers.py`

ContextUnity SDK — Bootstrap Convenience Wrappers.

### Function `bootstrap_django`

```python
bootstrap_django(*, prompts: PromptMap | None = None, manifest_path: str = '', start_executor: bool = True, background: bool = True) -> None
```

Bootstrap ContextUnity from a Django ``AppConfig.ready()`` call.

### Function `bootstrap_standalone`

```python
bootstrap_standalone(*, prompts: PromptMap | None = None, manifest_path: str = '', background: bool = True) -> None
```

Bootstrap ContextUnity for a standalone (non-Django) service.

## `contextunity.core.sdk.bootstrap.loop`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/loop.py`

Retry-resilient bootstrap orchestration loop.

### Function `bootstrap_loop`

```python
bootstrap_loop(router_url: str, project_id: str, payload: ToolPayload, tool_names: list[str], tool_handler: ToolHandler | None, resolved_secrets: dict[str, str] | None = None, shield_enabled: bool = False, shield_url: str = '', backend: AuthBackend | None = None, prompts: dict[str, str] | None = None, allowed_tenants: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> None
```

Main bootstrap loop: [Shield token] → [Shield sync] → register → stream loop.

## `contextunity.core.sdk.bootstrap.manifest`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/manifest.py`

Manifest loading, prompt resolution, and integrity signing.

### Function `auto_resolve_prompt_refs`

```python
auto_resolve_prompt_refs(manifest_dict: JsonDict, manifest_path: str) -> dict[str, str | JsonDict]
```

Auto-resolve prompt_ref values from Python modules or YAML files.

### Function `extract_node_prompts`

```python
extract_node_prompts(manifest_dict: JsonDict) -> dict[str, str]
```

Return ``{node_name: prompt_text}`` for every prompted router graph node.

### Function `load_manifest`

```python
load_manifest(manifest_path: str) -> JsonDict | None
```

Load and return manifest dict from YAML file.

### Function `resolve_prompt_refs`

```python
resolve_prompt_refs(manifest_dict: JsonDict, prompt_map: PromptMap) -> None
```

Resolve prompt_ref and config refs in-place inside the manifest dict.

### Function `sign_prompt_integrity`

```python
sign_prompt_integrity(manifest_dict: JsonDict, project_id: str) -> None
```

Sign resolved prompts or mark Shield-backed prompt versions.

## `contextunity.core.sdk.clients`

Path: `packages/core/src/contextunity/core/sdk/clients/__init__.py`

Type-safe gRPC client SDKs for all platform services.

## `contextunity.core.sdk.clients._base`

Path: `packages/core/src/contextunity/core/sdk/clients/_base.py`

Base service client — shared infrastructure for all ContextUnity gRPC clients.

### Class `BaseServiceClient`

```python
class BaseServiceClient
```

Shared base for all ContextUnity gRPC service clients.

## `contextunity.core.sdk.clients._base.BaseServiceClient`

Path: `packages/core/src/contextunity/core/sdk/clients/_base.py`

### Function `close`

```python
close() -> None
```

Close the underlying gRPC channel.

## `contextunity.core.sdk.clients.brain`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/__init__.py`

BrainClient - SDK client for contextunity.brain service.

### Class `BrainClient`

```python
class BrainClient
```

Client for interacting with contextunity.brain using ContextUnit protocol.

## `contextunity.core.sdk.clients.brain.admin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/admin.py`

Brain Admin RPC methods — cross-tenant observability via admin:read token.

### Class `BrainAdminMixin`

```python
class BrainAdminMixin
```

Mixin with Brain Admin observability RPCs (admin:read gated at Brain).

## `contextunity.core.sdk.clients.brain.admin.BrainAdminMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/admin.py`

### Function `admin_get_memory_layer_stats`

```python
admin_get_memory_layer_stats(*, tenant_id: str | None = None, layer: str | None = None) -> JsonDict
```

Cross-tenant memory layer stats.

### Function `admin_get_system_analytics`

```python
admin_get_system_analytics(*, tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Cross-tenant system analytics aggregates.

### Function `admin_get_trace_details`

```python
admin_get_trace_details(trace_id: str) -> JsonDict | None
```

Get full trace details by ID.

### Function `admin_search_traces`

```python
admin_search_traces(*, tenant_id: str | None = None, service: str | None = None, agent_id: str | None = None, status: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant trace search.

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Rich analytics summary with per-hour breakdown and token costs.

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None = None, kind: str | None = None, limit: int = 50) -> list[JsonDict]
```

List cells with optional tenant/kind filter.

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None = None) -> JsonDict
```

Distinct filter values from agent_traces.

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

Fetch episodic_events related to a trace.

### Function `get_session_traces`

```python
get_session_traces(session_id: str, *, tenant_id: str | None = None) -> list[JsonDict]
```

Fetch all traces for a session_id.

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

List tenants the caller may administer.

### Function `search_episodes`

```python
search_episodes(*, tenant_id: str | None = None, user_id: str | None = None, session_id: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant episodic event search.

## `contextunity.core.sdk.clients.brain.base`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/base.py`

BrainClient base - initialization and proto imports.

### Class `BrainClientBase`

```python
class BrainClientBase
```

Base class for BrainClient with gRPC connection management.

## `contextunity.core.sdk.clients.brain.commerce`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/commerce.py`

Compatibility BrainClient methods for legacy Commerce RPCs.

### Class `CommerceCompatMixin`

```python
class CommerceCompatMixin
```

Deprecated Commerce-specific Brain RPC compatibility methods.

### Class `DuckDBMatchResult`

```python
class DuckDBMatchResult
```

Response from Brain ``MatchDuckDB`` for the legacy SDK method.

## `contextunity.core.sdk.clients.brain.commerce.CommerceCompatMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/commerce.py`

### Function `match_duckdb`

```python
match_duckdb(*, tenant_id: str, unmatched_url: str, canonical_url: str, leftovers_put_url: str, trace_id: str | None = None, parent_provenance: list[str] | None = None) -> DuckDBMatchResult
```

Run legacy DuckDB matching through Brain.

## `contextunity.core.sdk.clients.brain.knowledge`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py`

Knowledge methods - search, upsert, KG relations.

### Class `KnowledgeMixin`

```python
class KnowledgeMixin
```

Mixin with core knowledge operations via gRPC.

## `contextunity.core.sdk.clients.brain.knowledge.KnowledgeMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py`

### Function `create_kg_relation`

```python
create_kg_relation(tenant_id: str, source_type: str, source_id: str, relation: str, target_type: str, target_id: str, trace_id: str | None = None, parent_provenance: list[str] | None = None) -> bool
```

Create a Knowledge Graph relation.

### Function `get_cell`

```python
get_cell(*, cell_id: str, tenant_id: str | None = None, user_id: str | None = None) -> ContextUnitPayload | None
```

Retrieve a single canonical BrainCell by ID.

### Function `graph_search`

```python
graph_search(tenant_id: str, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200, trace_id: str | None = None, parent_provenance: list[str] | None = None) -> ContextUnitPayload
```

Structural graph traversal.

### Function `query_cells`

```python
query_cells(*, tenant_id: str | None = None, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, user_id: str | None = None) -> list[ContextUnitPayload]
```

Query canonical BrainCells with optional filters.

### Function `search`

```python
search(tenant_id: str, query_text: str, limit: int = 5, source_types: list[str] | None = None) -> list[SearchResult]
```

Search for similar content in Brain.

### Function `upsert`

```python
upsert(tenant_id: str, content: str, source_type: str, metadata: JsonDict | None = None, doc_id: str | None = None) -> str
```

Upsert content to Brain.

### Function `upsert_cell`

```python
upsert_cell(*, cell_kind: str, content: str, tenant_id: str | None = None, cell_id: str | None = None, user_id: str | None = None, metadata: JsonDict | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> ContextUnitPayload
```

Upsert a canonical BrainCell using content hash for idempotency and source metadata.

## `contextunity.core.sdk.clients.brain.memory`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/memory.py`

Memory methods - episodic events, user facts.

### Class `MemoryMixin`

```python
class MemoryMixin
```

Mixin with episodic and entity memory operations via gRPC.

## `contextunity.core.sdk.clients.brain.memory.MemoryMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/memory.py`

### Function `add_episode`

```python
add_episode(*, tenant_id: str, user_id: str | None = None, content: str, session_id: str | None = None, metadata: JsonDict | None = None) -> str
```

Add a conversation episode to Brain's episodic memory.

### Function `get_episode_stats`

```python
get_episode_stats(*, tenant_id: str = 'default') -> ContextUnitPayload
```

Get episode count and date range for a tenant.

### Function `get_old_episodes`

```python
get_old_episodes(*, tenant_id: str = 'default', older_than_days: int = 30, limit: int = 100) -> list[EpisodeRecord]
```

Get episodes older than N days (for distillation).

### Function `get_recent_episodes`

```python
get_recent_episodes(*, tenant_id: str, user_id: str, limit: int = 5) -> list[EpisodeRecord]
```

Get recent episodes for a user from Brain's episodic memory.

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> ContextUnitPayload
```

Read Blackboard records by UUID — strictly batched, single round trip.

### Function `retention_cleanup`

```python
retention_cleanup(*, tenant_id: str = 'default', older_than_days: int = 30, episode_ids: list[str] | None = None) -> int
```

Delete old episodic events (retention policy).

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: ContextUnitPayload, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> ContextUnitPayload
```

Write a Blackboard record for pass-by-reference between graph nodes.

## `contextunity.core.sdk.clients.brain.synapses`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/synapses.py`

BrainSynapse methods — Flat Memory Phase B.

### Class `SynapseMixin`

```python
class SynapseMixin
```

Mixin with BrainSynapse record/query/update-Q operations via gRPC.

## `contextunity.core.sdk.clients.brain.synapses.SynapseMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/synapses.py`

### Function `query_synapses`

```python
query_synapses(*, tenant_id: str | None = None, action_type: str | None = None, agent_id: str | None = None, node_role: str | None = None, status: str | None = None, scope_path: str | None = None, min_q: float = 0.6, limit: int = 5) -> list[SynapseRecord]
```

Query BrainSynapses, ranked by q_composite and bounded by limit.

### Function `record_synapse`

```python
record_synapse(*, tenant_id: str | None = None, agent_id: str, action_type: str, action_data: JsonDict | None = None, action_data_ref: str | None = None, thought_trace_ref: str | None = None, content_hash: str | None = None, graph_name: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, node_name: str | None = None, node_role: str = 'worker', scope_path: str | None = None, context_summary: str | None = None, client_id: str | None = None, fault_class: str | None = None, status: str = 'active', q_action: float = 0.5, q_hypothesis: float = 0.5, q_relevance: float = 0.5, metadata: JsonDict | None = None) -> ContextUnitPayload
```

Record one BrainSynapse learning trace.

### Function `update_synapse_q`

```python
update_synapse_q(*, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata: JsonDict | None = None, review_id: str | None = None, event_id: str | None = None, reward_source: str | None = None, node_role: str | None = None, success: bool | None = None, current_q_action: float | None = None, current_q_hypothesis: float | None = None, current_q_relevance: float | None = None) -> ContextUnitPayload
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.core.sdk.clients.brain.traces`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/traces.py`

Trace methods - agent execution trace persistence.

### Class `TraceMixin`

```python
class TraceMixin
```

Mixin with agent trace operations via gRPC.

## `contextunity.core.sdk.clients.brain.traces.TraceMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/traces.py`

### Function `get_traces`

```python
get_traces(*, tenant_id: str, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[TraceRecord]
```

Get agent execution traces.

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[ContextUnitPayload] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an agent execution trace.

## `contextunity.core.sdk.clients.router`

Path: `packages/core/src/contextunity/core/sdk/clients/router/__init__.py`

RouterClient SDK — async gRPC client for contextunity.router.

## `contextunity.core.sdk.clients.router.async_client`

Path: `packages/core/src/contextunity/core/sdk/clients/router/async_client.py`

RouterClient — async gRPC client for contextunity.router.

### Class `RouterClient`

```python
class RouterClient
```

Async client for interacting with contextunity.router using ContextUnit protocol.

## `contextunity.core.sdk.clients.router.async_client.RouterClient`

Path: `packages/core/src/contextunity/core/sdk/clients/router/async_client.py`

### Function `execute_agent`

```python
execute_agent(graph_name: str, payload: ContextUnitPayload | None = None, metadata: JsonDict | None = None) -> ContextUnitPayload
```

Execute a LangGraph agent via Router.

### Function `execute_node`

```python
execute_node(graph_name: str, node_name: str, state: ContextUnitPayload, metadata: JsonDict | None = None) -> ContextUnitPayload
```

Execute a specific graph node via Router.

### Function `stream_agent`

```python
stream_agent(graph_name: str, payload: ContextUnitPayload | None = None, metadata: JsonDict | None = None) -> AsyncIterator[tuple[str, StreamPayload, UnitMetrics | None]]
```

Stream a LangGraph agent via the Router.

## `contextunity.core.sdk.clients.router.base`

Path: `packages/core/src/contextunity/core/sdk/clients/router/base.py`

Shared utilities for the Router client.

### Function `build_default_metadata`

```python
build_default_metadata() -> dict[str, str]
```

Build optional graph metadata hints for Router execution.

## `contextunity.core.sdk.clients.shield`

Path: `packages/core/src/contextunity/core/sdk/clients/shield.py`

ShieldClient - SDK client for contextunity.shield service.

### Class `ShieldClient`

```python
class ShieldClient
```

Client for interacting with contextunity.shield using ContextUnit protocol.

## `contextunity.core.sdk.clients.shield.ShieldClient`

Path: `packages/core/src/contextunity/core/sdk/clients/shield.py`

### Function `decrypt`

```python
decrypt(*, ciphertext_b64: str) -> ContextUnitPayload
```

Decrypt ciphertext using Shield's KMS.

### Function `encrypt`

```python
encrypt(*, data: str, algorithm: str = 'aes-256-gcm', key_ref: str = 'default') -> ContextUnitPayload
```

Encrypt plaintext data using Shield's KMS.

### Function `get_project_public_key`

```python
get_project_public_key(*, project_id: str) -> ContextUnitPayload
```

Get the public key used by Shield for a given project.

### Function `get_secret`

```python
get_secret(*, path: str, version: int | None = None, tenant_id: str | None = None) -> ContextUnitPayload
```

Retrieve a secret from the Shield vault.

### Function `get_stats`

```python
get_stats() -> ContextUnitPayload
```

Retrieve runtime metrics and statistics from the Shield service.

### Function `issue_session_token`

```python
issue_session_token(*, project_id: str, required_services: dict[str, bool] | None = None) -> ContextUnitPayload
```

Request a signed session token for cross-service authentication.

### Function `list_secrets`

```python
list_secrets(*, prefix: str = '', tenant_id: str | None = None) -> ContextUnitPayload
```

List secrets in the Shield vault by prefix.

### Function `put_secret`

```python
put_secret(*, path: str, value: str, tags: dict[str, str] | None = None, ttl_seconds: int | None = None, tenant_id: str | None = None) -> ContextUnitPayload
```

Store a secret in the Shield vault.

### Function `rotate_project_key`

```python
rotate_project_key(*, project_id: str) -> ContextUnitPayload
```

Rotate the cryptographic key pair for a given project.

### Function `rotate_secret`

```python
rotate_secret(*, path: str, new_value: str, invalidate_previous: bool = False, tenant_id: str | None = None) -> ContextUnitPayload
```

Rotate an existing secret in the Shield vault.

### Function `scan`

```python
scan(*, content: str, categories: list[str] | None = None) -> ContextUnitPayload
```

Scan content for compliance violations against Shield policies.

## `contextunity.core.sdk.clients.worker`

Path: `packages/core/src/contextunity/core/sdk/clients/worker.py`

WorkerClient - SDK client for contextunity.worker service.

### Class `WorkerClient`

```python
class WorkerClient
```

Client for interacting with contextunity.worker.

## `contextunity.core.sdk.clients.worker.WorkerClient`

Path: `packages/core/src/contextunity/core/sdk/clients/worker.py`

### Function `execute_code`

```python
execute_code(*, code: str, language: str = 'python', timeout_seconds: int = 30, sandbox: bool = True) -> ContextUnitPayload
```

Execute source code securely via contextunity.worker.

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Get status of a running workflow.

### Function `register_schedules`

```python
register_schedules(*, project_id: str, schedules: list[ContextUnitPayload], provenance: list[str] | None = None) -> ContextUnitPayload
```

Register recurring workflow schedules.

### Function `start_workflow`

```python
start_workflow(*, workflow_type: str, args: JsonValue | None = None, task_queue: str | None = None, timeout_seconds: int | None = None, wire: ContextUnitPayload | None = None, provenance: list[str] | None = None, trace_id: UUID | None = None, parent_unit_id: UUID | None = None) -> ContextUnitPayload
```

Start a durable workflow via Temporal/Huey.

## `contextunity.core.sdk.config`

Path: `packages/core/src/contextunity/core/sdk/config.py`

ContextUnity SDK — Project Bootstrap Configuration.

### Class `ProjectBootstrapConfig`

```python
class ProjectBootstrapConfig
```

Validated configuration for SDK bootstrap.

## `contextunity.core.sdk.config.ProjectBootstrapConfig`

Path: `packages/core/src/contextunity/core/sdk/config.py`

### Function `from_env`

```python
from_env(cls, overrides: str = {}) -> ProjectBootstrapConfig
```

Load config from os.environ with optional overrides.

### Function `get_auth_backend`

```python
get_auth_backend(shield_enabled: bool = False) -> AuthBackend
```

Get the authentication backend based on config.

### Function `resolve_secrets`

```python
resolve_secrets(manifest: ContextUnityProject) -> dict[str, str]
```

Resolve API key secrets from manifest into Shield path suffixes.

### Function `validate_service_urls`

```python
validate_service_urls(manifest: ContextUnityProject) -> None
```

Validate that URLs are set for all services enabled in manifest.

## `contextunity.core.sdk.contextunit`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

ContextUnit - The universal data contract for ContextUnity protocol.

### Class `ContextUnit`

```python
class ContextUnit
```

Core data structure for ContextUnity protocol - universal data contract.

### Class `ContextUnitProtoModule`

```python
class ContextUnitProtoModule
```

Structural contract for the generated ``contextunit_pb2`` module.

### Class `StructLike`

```python
class StructLike
```

Structural contract for protobuf Struct values.

### Class `TimestampLike`

```python
class TimestampLike
```

Structural contract for protobuf Timestamp values.

## `contextunity.core.sdk.contextunit.ContextUnit`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

### Function `from_protobuf`

```python
from_protobuf(cls, unit_pb) -> ContextUnit
```

Convert a generated protobuf ContextUnit message back to a Pydantic ContextUnit model.

### Function `from_protobuf_bytes`

```python
from_protobuf_bytes(cls, data: bytes, pb_module: ContextUnitProtoModule) -> ContextUnit
```

Deserialize raw protobuf bytes directly to a Pydantic ContextUnit model.

### Function `to_protobuf`

```python
to_protobuf(pb_module: ContextUnitProtoModule)
```

Convert the Pydantic ContextUnit model to its generated protobuf message counterpart.

## `contextunity.core.sdk.contextunit.StructLike`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

### Function `update`

```python
update(mapping: dict[str, StructSafe]) -> None
```

## `contextunity.core.sdk.contextunit.TimestampLike`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

### Function `FromDatetime`

```python
FromDatetime(dt: datetime) -> None
```

### Function `ToDatetime`

```python
ToDatetime() -> datetime
```

## `contextunity.core.sdk.identity`

Path: `packages/core/src/contextunity/core/sdk/identity.py`

ContextUnity SDK — Project Identity (Runtime Singleton).

### Function `get_allowed_tenants`

```python
get_allowed_tenants() -> tuple[str, ...]
```

Get cached security-scope tenants for this project.

### Function `get_project_id`

```python
get_project_id() -> str
```

Get cached project ID (from manifest ``project.id``).

### Function `get_required_services`

```python
get_required_services() -> dict[str, bool]
```

Get cached required services derived from manifest.

### Function `get_tenant_id`

```python
get_tenant_id() -> str
```

Legacy helper — returns the first allowed tenant.

### Function `get_worker_bindings`

```python
get_worker_bindings() -> WorkerBindingsBundle
```

Get cached worker bindings compiled from the manifest.

### Function `reset_project_identity`

```python
reset_project_identity() -> None
```

Reset identity — for testing only.

### Function `set_project_identity`

```python
set_project_identity(*, project_id: str, allowed_tenants: tuple[str, ...]) -> None
```

Cache project identity from manifest.

### Function `set_required_services`

```python
set_required_services(services: dict[str, bool] | None) -> None
```

Cache enabled service flags from manifest for Shield auto-provisioning.

### Function `set_worker_bindings`

```python
set_worker_bindings(bindings: WorkerBindingsBundle | None) -> None
```

Cache compiled worker bindings from manifest bootstrap.

## `contextunity.core.sdk.interfaces`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

Core pipeline interfaces — shared ABCs for connectors and transformers.

### Class `BaseConnector`

```python
class BaseConnector
```

Sources: produce raw data wrapped in ContextUnit envelope.

### Class `BaseTransformer`

```python
class BaseTransformer
```

Logic pipes: pure-ish transformation over ContextUnit envelope.

### Class `JsonConfigurableTransformer`

```python
class JsonConfigurableTransformer
```

Transformer whose ``configure()`` params must be a JSON object (L2).

## `contextunity.core.sdk.interfaces.BaseConnector`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

Yield ContextUnits from the external data source.

## `contextunity.core.sdk.interfaces.BaseTransformer`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

Apply configuration parameters before transformation.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Apply domain-specific transformation to a ContextUnit.

## `contextunity.core.sdk.interfaces.JsonConfigurableTransformer`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

## `contextunity.core.sdk.models`

Path: `packages/core/src/contextunity/core/sdk/models.py`

Core data models for ContextUnit SDK.

### Class `CotStep`

```python
class CotStep
```

Chain of Thought step for agent reasoning.

### Class `SearchResult`

```python
class SearchResult
```

Result from Brain semantic search.

### Class `SecurityScopes`

```python
class SecurityScopes
```

Capability-based access control scopes.

### Class `UnitMetrics`

```python
class UnitMetrics
```

Metrics for tracking unit processing costs and performance.

## `contextunity.core.sdk.payload`

Path: `packages/core/src/contextunity/core/sdk/payload.py`

Typed accessors for ``ContextUnit.payload`` values.

### Class `FederatedExecuteRequest`

```python
class FederatedExecuteRequest
```

Router → project federated tool execute wire (BiDi stream).

### Function `copy_wire_payload`

```python
copy_wire_payload(payload: Mapping[str, object]) -> ContextUnitPayload
```

Return a shallow copy of a unary RPC wire payload.

### Function `get_bool`

```python
get_bool(payload: Mapping[str, object], key: str, default: bool = False) -> bool
```

Return ``payload[key]`` as ``bool``, or ``default`` if missing/wrong type.

### Function `get_dict`

```python
get_dict(payload: ContextUnitPayload, key: str) -> ContextUnitPayload
```

Return ``payload[key]`` as nested ``ContextUnitPayload`` with string keys.

### Function `get_dict_list`

```python
get_dict_list(payload: ContextUnitPayload, key: str) -> list[ContextUnitPayload]
```

Return ``payload[key]`` as ``list[ContextUnitPayload]`` (mapping elements only).

### Function `get_float`

```python
get_float(payload: Mapping[str, object], key: str, default: float = 0.0) -> float
```

Return ``payload[key]`` as ``float``, or ``default`` if missing/wrong type.

### Function `get_int`

```python
get_int(payload: Mapping[str, object], key: str, default: int = 0) -> int
```

Return ``payload[key]`` as ``int``, or ``default`` if missing/wrong type.

### Function `get_json_dict`

```python
get_json_dict(payload: Mapping[str, object], key: str) -> JsonDict
```

Return ``payload[key]`` as ``JsonDict`` when it passes L2 validation.

### Function `get_json_dict_list`

```python
get_json_dict_list(payload: Mapping[str, object], key: str) -> list[JsonDict]
```

Return ``payload[key]`` as ``list[JsonDict]`` (L2-valid mapping elements only).

### Function `get_json_value`

```python
get_json_value(payload: Mapping[str, object], key: str, default: JsonValue = '') -> JsonValue
```

Return ``payload[key]`` when it passes L2 validation, else ``default``.

### Function `get_object_list`

```python
get_object_list(payload: Mapping[str, object], key: str) -> list[object]
```

Return ``payload[key]`` as ``list[object]`` when the value is a list.

### Function `get_optional_str`

```python
get_optional_str(payload: Mapping[str, object], key: str) -> str | None
```

Return ``payload[key]`` as ``str`` when present and typed, else ``None``.

### Function `get_required_str`

```python
get_required_str(payload: Mapping[str, object], key: str, *, label: str | None = None) -> str
```

Return a required non-empty string from the payload or raise ``ValueError``.

### Function `get_str`

```python
get_str(payload: Mapping[str, object], key: str, default: str = '') -> str
```

Return ``payload[key]`` as ``str``, or ``default`` if missing/wrong type.

### Function `get_str_list`

```python
get_str_list(payload: Mapping[str, object], key: str) -> list[str]
```

Return ``payload[key]`` as ``list[str]`` (string elements only).

### Function `normalize_tool_result`

```python
normalize_tool_result(result: object) -> ToolResult
```

Normalize a tool or activity return value to ``ToolResult`` (L3 payload).

### Function `parse_federated_execute`

```python
parse_federated_execute(payload: ContextUnitPayload) -> FederatedExecuteRequest
```

Parse a federated ``execute`` payload from the Router BiDi stream.

### Function `wire_payload_from_field`

```python
wire_payload_from_field(payload_field: object) -> ContextUnitPayload
```

Convert an already-decoded wire dict or protobuf Struct to ``ContextUnitPayload``.

### Function `wire_payload_from_message`

```python
wire_payload_from_message(message: Message) -> ContextUnitPayload
```

Convert a protobuf ``Struct`` (or other message) to ``ContextUnitPayload``.

### Function `wire_payload_from_proto_unit`

```python
wire_payload_from_proto_unit(unit) -> ContextUnitPayload
```

Extract ``ContextUnit.payload`` as ``ContextUnitPayload`` without Pydantic.

## `contextunity.core.sdk.prompt_integrity`

Path: `packages/core/src/contextunity/core/sdk/prompt_integrity.py`

Prompt integrity — signing and content-addressable versioning.

### Function `compute_prompt_version`

```python
compute_prompt_version(prompt_text: str) -> str
```

Content-addressable version: first 8 hex chars of SHA-256.

### Function `sign_prompt`

```python
sign_prompt(prompt_text: str, backend: HmacBackend) -> str
```

Sign a SHA-256 digest of the prompt text with the project's HMAC backend.

### Function `verify_prompt`

```python
verify_prompt(prompt_text: str, signature_str: str, backend: HmacBackend) -> bool
```

Verify prompt integrity against a stored signature.

## `contextunity.core.sdk.responses`

Path: `packages/core/src/contextunity/core/sdk/responses.py`

Typed response contracts for SDK client methods.

### Class `DecryptWireFields`

```python
class DecryptWireFields
```

Common ``ShieldClient.decrypt()`` wire keys.

### Class `EncryptWireFields`

```python
class EncryptWireFields
```

Common ``ShieldClient.encrypt()`` wire keys.

### Class `EpisodeRecord`

```python
class EpisodeRecord
```

Single episodic memory record from Brain.

### Class `EpisodeStatsWireFields`

```python
class EpisodeStatsWireFields
```

Common ``BrainClient.get_episode_stats()`` wire keys.

### Class `ExecuteAgentWireFields`

```python
class ExecuteAgentWireFields
```

Common ``RouterClient.execute_agent()`` wire keys.

### Class `ExecuteCodeWireFields`

```python
class ExecuteCodeWireFields
```

Common ``WorkerClient.execute_code()`` wire keys.

### Class `ExecuteNodeWireFields`

```python
class ExecuteNodeWireFields
```

Common ``RouterClient.execute_node()`` wire keys.

### Class `GetTaskStatusWireFields`

```python
class GetTaskStatusWireFields
```

Common ``WorkerClient.get_task_status()`` wire keys.

### Class `GraphSearchWireFields`

```python
class GraphSearchWireFields
```

Common ``BrainClient.graph_search()`` wire keys.

### Class `ListSecretsWireFields`

```python
class ListSecretsWireFields
```

Common ``ShieldClient.list_secrets()`` wire keys.

### Class `PublicKeyWireFields`

```python
class PublicKeyWireFields
```

Common ``ShieldClient.get_project_public_key()`` wire keys.

### Class `PutSecretWireFields`

```python
class PutSecretWireFields
```

Common ``ShieldClient.put_secret()`` wire keys.

### Class `RegisterSchedulesWireFields`

```python
class RegisterSchedulesWireFields
```

Common ``WorkerClient.register_schedules()`` wire keys.

### Class `RotateKeyWireFields`

```python
class RotateKeyWireFields
```

Common ``ShieldClient.rotate_project_key()`` wire keys.

### Class `RotateSecretWireFields`

```python
class RotateSecretWireFields
```

Common ``ShieldClient.rotate_secret()`` wire keys.

### Class `ScanWireFields`

```python
class ScanWireFields
```

Common ``ShieldClient.scan()`` wire keys (see live Shield firewall handler).

### Class `SecretWireFields`

```python
class SecretWireFields
```

Common ``ShieldClient.get_secret()`` wire keys.

### Class `SessionTokenWireFields`

```python
class SessionTokenWireFields
```

Common ``ShieldClient.issue_session_token()`` wire keys.

### Class `ShieldStatsWireFields`

```python
class ShieldStatsWireFields
```

Common ``ShieldClient.get_stats()`` wire keys.

### Class `StartWorkflowWireFields`

```python
class StartWorkflowWireFields
```

Common ``WorkerClient.start_workflow()`` wire keys.

### Class `SynapseRecord`

```python
class SynapseRecord
```

Single BrainSynapse learning-trace record from Brain (query_synapses).

### Class `TraceRecord`

```python
class TraceRecord
```

Single agent execution trace from Brain.

### Function `is_brain_event`

```python
is_brain_event(d: Mapping[str, object]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a Router stream brain side-channel payload.

### Function `is_progress_event`

```python
is_progress_event(d: Mapping[str, object]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a Router stream progress payload.

### Function `is_result_event`

```python
is_result_event(d: Mapping[str, object]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a Router stream result payload (final graph state).

### Function `is_terminal_event`

```python
is_terminal_event(d: Mapping[str, object]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a terminal ``done`` / ``error`` stream payload.

## `contextunity.core.sdk.service_helpers`

Path: `packages/core/src/contextunity/core/sdk/service_helpers.py`

Shared gRPC service helpers — parse_unit / make_response.

### Function `contextunit_error_response_factory`

```python
contextunit_error_response_factory(request: GrpcRequest, context: GrpcServicerContext, exc: Exception)
```

Build a standardized ContextUnit error response for unary gRPC handlers.

### Function `make_response`

```python
make_response(payload: Mapping[str, object], trace_id: str | UUID | None = None, security: SecurityScopes | None = None, parent_unit: ContextUnit | None = None)
```

Create a ContextUnit response protobuf message.

### Function `parse_unit`

```python
parse_unit(request) -> ContextUnit
```

Parse a protobuf request into a ContextUnit.

## `contextunity.core.sdk.streaming`

Path: `packages/core/src/contextunity/core/sdk/streaming/__init__.py`

Bidirectional gRPC streaming for federated tool execution.

## `contextunity.core.sdk.streaming.bidi`

Path: `packages/core/src/contextunity/core/sdk/streaming/bidi.py`

ContextUnity SDK — BiDi Stream Transport.

### Class `FederatedToolCallContext`

```python
class FederatedToolCallContext
```

Verified caller context forwarded from Router to project-owned tools.

### Function `format_grpc_error`

```python
format_grpc_error(e: Exception) -> str
```

Format gRPC error into a concise one-liner.

### Function `run_stream_loop`

```python
run_stream_loop(router_url: str, project_id: str, tool_names: list[str], tool_handler: ToolHandler, register_fn: ManifestRegistrationCallback | None = None, backend: AuthBackend | None = None) -> None
```

Reconnect loop — keeps stream alive with exponential backoff.

## `contextunity.core.sdk.streaming.sync_bridge`

Path: `packages/core/src/contextunity/core/sdk/streaming/sync_bridge.py`

Sync bridge for RouterClient streaming in sync environments.

### Function `sync_router_stream`

```python
sync_router_stream(*, graph_name: str, payload: ContextUnitPayload | None = None, metadata: JsonDict | None = None, host: str | None = None, heartbeat_timeout: float | None = None) -> Generator[tuple[str, StreamPayload, UnitMetrics | None] | None]
```

Stream a Router graph synchronously.

## `contextunity.core.sdk.toolkit`

Path: `packages/core/src/contextunity/core/sdk/toolkit.py`

Federated toolkit framework — ``@tool`` decorator and ``FederatedToolkit`` base.

### Class `FederatedToolkit`

```python
class FederatedToolkit
```

Base class for federated tool groups.

### Class `ToolConfig`

```python
class ToolConfig
```

Per-tool runtime configuration.

### Class `ToolDefinition`

```python
class ToolDefinition
```

Internal definition of a registered federated tool.

### Class `ToolkitResolutionError`

```python
class ToolkitResolutionError
```

Raised when toolkit resolution fails (unknown name, duplicate, etc.).

### Function `tool`

```python
tool(name: str | None = None, *, timeout: int = 30, retries: int = 2, retry_policy: Literal['exponential', 'linear', 'none'] = 'exponential') -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'tool', 'name': '_F'}]}, _F]
```

Mark a method as a federated tool.

## `contextunity.core.sdk.toolkit.FederatedToolkit`

Path: `packages/core/src/contextunity/core/sdk/toolkit.py`

### Function `discover_tools`

```python
discover_tools(cls, args: object = (), kwargs: object = {}) -> dict[str, ToolDefinition]
```

### Function `resolve`

```python
resolve(cls, name: str) -> type[FederatedToolkit]
```

## `contextunity.core.sdk.tools`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

ContextUnity SDK — Federated Tool Registration and Dispatch.

### Class `BaseTool`

```python
class BaseTool
```

Abstract base class for all federated tools.

### Class `FunctionTool`

```python
class FunctionTool
```

A tool created by wrapping a plain function via ``@federated_tool``.

### Class `ToolRegistry`

```python
class ToolRegistry
```

Singleton registry of ``BaseTool`` objects.

### Function `federated_tool`

```python
federated_tool(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'federated_tool', 'name': '_F'}]}, _F]
```

Decorator to register a project-side federated tool.

## `contextunity.core.sdk.tools.BaseTool`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

### Function `execute`

```python
execute(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Async execution — used when a running event loop is available.

### Function `execute_sync`

```python
execute_sync(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Sync execution — used by ``build_handler()`` from a plain thread.

## `contextunity.core.sdk.tools.FunctionTool`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

### Function `execute`

```python
execute(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Execute the wrapped function asynchronously.

### Function `execute_sync`

```python
execute_sync(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Sync path — sync tools run directly, async tools via ``asyncio.run()``.

## `contextunity.core.sdk.tools.ToolRegistry`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

### Function `build_handler`

```python
build_handler(cls) -> ToolHandler | None
```

Build a unified tool_handler callback from all registered tools.

### Function `clear`

```python
clear(cls) -> None
```

Clear all registrations. Used in tests.

### Function `execute`

```python
execute(cls, tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Execute a registered tool inside an existing event loop.

### Function `has_tools`

```python
has_tools(cls) -> bool
```

Return True if any tools are registered.

### Function `register`

```python
register(cls, tool: BaseTool) -> None
```

Register a tool instance. Called by the ``@federated_tool`` decorator.

### Function `tool_names`

```python
tool_names(cls) -> list[str]
```

Return a list of registered tool names.

## `contextunity.core.sdk.types`

Path: `packages/core/src/contextunity/core/sdk/types.py`

Shared SDK typing aliases.

### Class `AsyncFederatedToolCallable`

```python
class AsyncFederatedToolCallable
```

Async toolkit bridge wrapper around a federated ``@tool`` method.

### Class `FederatedToolCallable`

```python
class FederatedToolCallable
```

Project tool function registered via ``@federated_tool`` or ``@tool``.

### Class `GrpcUnaryUnaryClientContinuation`

```python
class GrpcUnaryUnaryClientContinuation
```

Next handler in the async client interceptor chain.

### Class `ManifestRegistrationCallback`

```python
class ManifestRegistrationCallback
```

Bootstrap reconnect hook returning the Shield URL, if any.

### Class `ReplaceableClientCallDetails`

```python
class ReplaceableClientCallDetails
```

gRPC client call details supporting metadata replacement.

### Class `StrictPayloadModel`

```python
class StrictPayloadModel
```

Base model for gRPC payload contracts.

### Class `SyncIteratorFactory`

```python
class SyncIteratorFactory
```

Factory returning a blocking iterator (used by sync stream bridges).

### Class `TokenProviderFactory`

```python
class TokenProviderFactory
```

Lazy factory that mints a fresh ``ContextToken`` per gRPC call.

### Class `TokenStringProvider`

```python
class TokenStringProvider
```

Lazy factory returning a bearer token string or structured ``ContextToken``.

### Class `ToolHandler`

```python
class ToolHandler
```

Protocol for unified federated tool execution handlers.

### Function `coerce_struct_data`

```python
coerce_struct_data(value: object) -> JsonValue
```

Best-effort conversion into JSON-serializable StructDataValue.

## `contextunity.core.security`

Path: `packages/core/src/contextunity/core/security/__init__.py`

Unified security integration for ContextUnity services.

## `contextunity.core.security.backend_resolver`

Path: `packages/core/src/contextunity/core/security/backend_resolver.py`

Verifier backend resolution for ContextToken authentication.

### Function `build_verifier_backend`

```python
build_verifier_backend(token_str: str, *, shield_url: str | None = None, service_name: str = 'Service', config: SharedConfig | None = None) -> VerifierBackend | None
```

Parse the kid and build the appropriate verifier backend.

### Function `is_token_revoked`

```python
is_token_revoked(token: ContextToken, *, service_name: str = 'Service', config: SharedConfig | None = None) -> bool
```

Check token revocation against the shared Redis revocation store.

## `contextunity.core.security.fetch`

Path: `packages/core/src/contextunity/core/security/fetch.py`

SSRF-safe HTTP fetch helper.

### Function `fetch_safe_url`

```python
fetch_safe_url(url: object, *, allow_local: bool = False, timeout_s: float = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_FETCH_TIMEOUT_S'}, max_bytes: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_MAX_FETCH_BYTES'}, headers: Mapping[str, str] | None = None) -> bytes
```

Validate *url* against the SSRF policy, then fetch it with bounds.

### Function `fetch_safe_url_sync`

```python
fetch_safe_url_sync(url: object, *, allow_local: bool = False, timeout_s: float = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_FETCH_TIMEOUT_S'}, max_bytes: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_MAX_FETCH_BYTES'}, headers: Mapping[str, str] | None = None) -> bytes
```

Synchronous variant of :func:`fetch_safe_url` for sync ingestion paths.

## `contextunity.core.security.interceptors`

Path: `packages/core/src/contextunity/core/security/interceptors.py`

gRPC interceptors for ContextUnity service-level authentication.

### Class `ServicePermissionInterceptor`

```python
class ServicePermissionInterceptor
```

Unified gRPC server interceptor for domain-specific permission enforcement.

### Function `check_permission`

```python
check_permission(token: ContextToken, required: str, *, tenant_id: str | None = None) -> str | None
```

Check if token has the required permission and tenant access.

### Function `mask_token_id`

```python
mask_token_id(token_id: str | None) -> str
```

Mask a token id for logs/errors — show only the first and last chars.

## `contextunity.core.security.interceptors.ServicePermissionInterceptor`

Path: `packages/core/src/contextunity/core/security/interceptors.py`

### Function `intercept_service`

```python
intercept_service(continuation: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'intercept_service', 'name': 'grpc'}, {'cls': 'ExprName', 'member': None, 'name': 'HandlerCallDetails'}]}]}, Awaitable[[_RequestT, _ResponseT] | None]], handler_call_details) -> [_RequestT, _ResponseT] | None
```

Intercept incoming gRPC calls for permission validation.

## `contextunity.core.security.utils`

Path: `packages/core/src/contextunity/core/security/utils.py`

Security utilities for ContextUnity.

### Function `validate_safe_url`

```python
validate_safe_url(url: object, allow_local: bool = False) -> str
```

Validate a URL to prevent Server-Side Request Forgery (SSRF).

## `contextunity.core.signing`

Path: `packages/core/src/contextunity/core/signing/__init__.py`

Signing backend interface for ContextUnity.

## `contextunity.core.signing.hmac`

Path: `packages/core/src/contextunity/core/signing/hmac.py`

Symmetric HMAC-SHA256 signing backend.

### Class `HmacBackend`

```python
class HmacBackend
```

Symmetric HMAC-SHA256 signing backend for ContextUnity Basic (OpenSource).

## `contextunity.core.signing.hmac.HmacBackend`

Path: `packages/core/src/contextunity/core/signing/hmac.py`

### Function `create_grpc_metadata`

```python
create_grpc_metadata(token: ContextToken | str) -> GrpcMetadata
```

### Function `get_auth_metadata`

```python
get_auth_metadata() -> GrpcMetadata
```

### Function `sign`

```python
sign(payload: bytes) -> SignedPayload
```

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

## `contextunity.core.signing.protocols`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

Signing protocols and wire-format types.

### Class `AuthBackend`

```python
class AuthBackend
```

Protocol for all authentication/signing backends.

### Class `SignedPayload`

```python
class SignedPayload
```

Result of a signing operation.

### Class `VerifierBackend`

```python
class VerifierBackend
```

Protocol for backends that can verify tokens.

## `contextunity.core.signing.protocols.AuthBackend`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

### Function `create_grpc_metadata`

```python
create_grpc_metadata(token: ContextToken | str) -> GrpcMetadata
```

Serialize a specific token or raw token string into gRPC metadata.

### Function `get_auth_metadata`

```python
get_auth_metadata() -> GrpcMetadata
```

Generate gRPC authentication metadata containing a serialized authorization token.

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify token and return raw payload bytes.

## `contextunity.core.signing.protocols.SignedPayload`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

### Function `serialize`

```python
serialize() -> str
```

Serialize the signed payload to the standard 3-part wire format.

## `contextunity.core.signing.protocols.VerifierBackend`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify a serialized token string and extract its raw payload.

## `contextunity.core.signing.registry`

Path: `packages/core/src/contextunity/core/signing/registry.py`

Global signing backend registry.

### Function `get_signing_backend`

```python
get_signing_backend(project_id: str | None = None, project_secret: str | None = None, shield_url: str | None = None, *, shield_enabled: bool = False) -> AuthBackend
```

Get the signing backend for token operations.

### Function `reset_signing_backend`

```python
reset_signing_backend() -> None
```

Reset the global backend (for testing only).

### Function `set_signing_backend`

```python
set_signing_backend(backend: AuthBackend) -> None
```

Set the global active signing backend.

## `contextunity.core.signing.session`

Path: `packages/core/src/contextunity/core/signing/session.py`

Enterprise Shield session token backend.

### Class `SessionTokenBackend`

```python
class SessionTokenBackend
```

Enterprise mode backend using Shield-issued session tokens.

## `contextunity.core.signing.session.SessionTokenBackend`

Path: `packages/core/src/contextunity/core/signing/session.py`

### Function `create_grpc_metadata`

```python
create_grpc_metadata(token: ContextToken | str) -> GrpcMetadata
```

### Function `get_auth_metadata`

```python
get_auth_metadata() -> GrpcMetadata
```

### Function `update_token`

```python
update_token(new_token: str, new_kid: str, expires_at: float) -> None
```

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

## `contextunity.core.signing.shield_client`

Path: `packages/core/src/contextunity/core/signing/shield_client.py`

Shield IssueSessionToken client helpers.

### Function `parse_issue_session_token_response`

```python
parse_issue_session_token_response(resp_dict: ContextUnitPayload) -> tuple[str, str, float]
```

Extract session token fields from a Shield IssueSessionToken payload.

### Function `protobuf_payload_dict`

```python
protobuf_payload_dict(payload: Message) -> ContextUnitPayload
```

Convert a protobuf Struct payload to ``ContextUnitPayload``.

### Function `request_session_token`

```python
request_session_token(project_id: str, shield_url: str, hmac_backend: HmacBackend, required_services: dict[str, bool] | None = None, requested_token: ContextToken | None = None) -> tuple[str, str, float]
```

Request a signed session token from Shield via gRPC.

## `contextunity.core.token_utils`

Path: `packages/core/src/contextunity/core/token_utils/__init__.py`

Centralized token handling utilities for ContextUnity services.

## `contextunity.core.token_utils.contracts`

Path: `packages/core/src/contextunity/core/token_utils/contracts.py`

HTTP and token-payload contracts for REST/webhook boundaries.

### Class `HttpLikeRequest`

```python
class HttpLikeRequest
```

Minimal HTTP request surface (Django WSGI/ASGI, Flask, Starlette).

### Class `TokenPayloadDict`

```python
class TokenPayloadDict
```

JSON payload embedded in a signed ContextToken.

### Class `TokenSessionDict`

```python
class TokenSessionDict
```

Session-stored token payload (Django/Flask).

### Function `header_value`

```python
header_value(headers: Mapping[str, object], key: str) -> str
```

Read a header value as string.

### Function `is_token_payload_dict`

```python
is_token_payload_dict(value: object) -> TypeGuard[TokenPayloadDict]
```

Narrow decoded JSON to a token payload mapping.

### Function `is_token_session_dict`

```python
is_token_session_dict(value: object) -> TypeGuard[TokenSessionDict]
```

Narrow session token data to a structured mapping.

### Function `request_headers`

```python
request_headers(request: object) -> Mapping[str, object] | None
```

Return request headers mapping when present.

### Function `request_meta`

```python
request_meta(request: object) -> Mapping[str, object] | None
```

Return request META mapping when present.

### Function `request_session`

```python
request_session(request: object) -> Mapping[str, object] | None
```

Return request session mapping when present.

## `contextunity.core.token_utils.grpc`

Path: `packages/core/src/contextunity/core/token_utils/grpc.py`

gRPC token utilities — extract, verify, and inject ContextTokens in gRPC metadata.

### Function `create_grpc_metadata_with_token`

```python
create_grpc_metadata_with_token(token: ContextToken | str | None = None, additional_metadata: list[tuple[str, str]] | None = None, backend: AuthBackend | None = None) -> GrpcMetadata
```

Create gRPC metadata list with token.

### Function `extract_and_verify_token_from_grpc_metadata`

```python
extract_and_verify_token_from_grpc_metadata(context, verifier_backend: AuthBackend) -> ContextToken | None
```

Extract and securely verify ContextToken from gRPC metadata.

### Function `extract_token_from_grpc_metadata`

```python
extract_token_from_grpc_metadata(context) -> ContextToken | None
```

UNSAFE: Extract ContextToken from gRPC without verification.

### Function `resolve_client_metadata`

```python
resolve_client_metadata(token_provider: TokenProvider) -> GrpcMetadata
```

Resolve a token provider into a gRPC metadata list.

## `contextunity.core.token_utils.http`

Path: `packages/core/src/contextunity/core/token_utils/http.py`

HTTP token utilities — serialize, parse, and verify ContextTokens for REST/webhook flows.

### Function `build_verifier_backend_from_token_string`

```python
build_verifier_backend_from_token_string(token_str: str, *, shield_url: str = '', service_name: str = 'service', config: SharedConfig | None = None) -> TokenVerifier | None
```

Build a verifier backend from a serialized token string.

### Function `create_http_headers_with_token`

```python
create_http_headers_with_token(token: ContextToken | None = None, additional_headers: dict[str, str] | None = None, backend: AuthBackend | None = None) -> dict[str, str]
```

Create HTTP headers dict with token metadata.

### Function `extract_and_verify_token_from_http_request`

```python
extract_and_verify_token_from_http_request(request: object, verifier_backend: AuthBackend | None = None, *, shield_url: str = '', service_name: str = 'service', config: SharedConfig | None = None) -> ContextToken | None
```

Extract and securely verify ContextToken from HTTP request.

### Function `extract_token_from_http_request`

```python
extract_token_from_http_request(request: object) -> ContextToken | None
```

UNSAFE: Extract ContextToken from HTTP request without verification.

### Function `extract_token_string_from_http_request`

```python
extract_token_string_from_http_request(request: object) -> str
```

Extract serialized token string from HTTP request headers/session.

## `contextunity.core.token_utils.public_key`

Path: `packages/core/src/contextunity/core/token_utils/public_key.py`

Shield public-key fetching — synchronous retrieval of project Ed25519 keys.

### Function `fetch_project_public_key_async`

```python
fetch_project_public_key_async(project_id: str, kid: str, shield_url: str, *, provenance: str, config: SharedConfig | None = None) -> tuple[str, str]
```

Asynchronously fetch a project's public key from Shield.

### Function `fetch_project_public_key_sync`

```python
fetch_project_public_key_sync(project_id: str, kid: str, shield_url: str, *, provenance: str, config: SharedConfig | None = None) -> tuple[str, str]
```

Synchronously fetch a project's public key from Shield.

## `contextunity.core.token_utils.sdk`

Path: `packages/core/src/contextunity/core/token_utils/sdk.py`

SDK Client Utilities.

### Class `TokenMetadataInterceptor`

```python
class TokenMetadataInterceptor
```

Client-side gRPC interceptor that automatically attaches identity credentials.

## `contextunity.core.token_utils.sdk.TokenMetadataInterceptor`

Path: `packages/core/src/contextunity/core/token_utils/sdk.py`

### Function `intercept_unary_unary`

```python
intercept_unary_unary(continuation: GrpcUnaryUnaryClientContinuation[_RequestT, _ResponseT], client_call_details, request: _RequestT) -> [_RequestT, _ResponseT]
```

Intercept outgoing unary-unary calls to inject the security token.

## `contextunity.core.token_utils.serialization`

Path: `packages/core/src/contextunity/core/token_utils/serialization.py`

Token parsing and verification utilities.

### Class `LocalSigningBackend`

```python
class LocalSigningBackend
```

Protocol for components capable of locally signing cryptographic payloads.

### Class `TokenVerifier`

```python
class TokenVerifier
```

Protocol for components capable of verifying cryptographic token signatures.

### Function `parse_token_string`

```python
parse_token_string(token_str: str) -> ContextToken | None
```

UNSAFE: Parse serialized token string back to ContextToken WITHOUT VERIFICATION.

### Function `serialize_token`

```python
serialize_token(token: ContextToken, *, backend: LocalSigningBackend) -> str
```

Serialize ContextToken to string for network transmission.

### Function `token_from_payload_dict`

```python
token_from_payload_dict(data: TokenPayloadDict) -> ContextToken
```

Build a ContextToken from a decoded payload mapping.

### Function `token_from_session_dict`

```python
token_from_session_dict(data: TokenSessionDict) -> ContextToken
```

Build a ContextToken from session-stored token data.

### Function `verify_token_string`

```python
verify_token_string(token_str: str, verifier_backend: TokenVerifier) -> ContextToken | None
```

Securely verify token string and parse it.

## `contextunity.core.token_utils.serialization.LocalSigningBackend`

Path: `packages/core/src/contextunity/core/token_utils/serialization.py`

### Function `sign`

```python
sign(payload: bytes) -> _SerializedToken
```

## `contextunity.core.token_utils.serialization.TokenVerifier`

Path: `packages/core/src/contextunity/core/token_utils/serialization.py`

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

## `contextunity.core.tokens`

Path: `packages/core/src/contextunity/core/tokens.py`

Access control + token primitives (ContextUnit protocol).

### Class `ContextToken`

```python
class ContextToken
```

Authorization token for ContextUnit operations.

### Class `TokenBuilder`

```python
class TokenBuilder
```

Token Minting, Attenuation, and Security Verification Registry.

### Function `get_brain_service_token`

```python
get_brain_service_token(caller: str, *, allowed_tenants: Iterable[str] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> ContextToken
```

Return a cached service→Brain ContextToken with caller-appropriate permissions.

### Function `mint_service_token`

```python
mint_service_token(token_id: str, *, permissions: Iterable[str], ttl_s: float = {'cls': 'ExprName', 'member': None, 'name': '_DEFAULT_SERVICE_TTL'}, allowed_tenants: Iterable[str] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> ContextToken
```

Mint or return a cached service-to-service ContextToken.

## `contextunity.core.tokens.ContextToken`

Path: `packages/core/src/contextunity/core/tokens.py`

### Function `can_access_tenant`

```python
can_access_tenant(tenant_id: str) -> bool
```

Check if the token is authorized to access the given tenant.

### Function `can_read`

```python
can_read(scopes: SecurityScopes) -> bool
```

Verify if the token has the necessary permissions to read from the specified scopes.

### Function `can_write`

```python
can_write(scopes: SecurityScopes) -> bool
```

Verify if the token has the necessary permissions to write to the specified scopes.

### Function `has_permission`

```python
has_permission(permission: str) -> bool
```

Check if the token carries a specific permission scope.

### Function `is_expired`

```python
is_expired(*, now: float | None = None) -> bool
```

Determine if the token has expired relative to a given timestamp.

## `contextunity.core.tokens.TokenBuilder`

Path: `packages/core/src/contextunity/core/tokens.py`

### Function `attenuate`

```python
attenuate(token: ContextToken, *, permissions: Iterable[str] | None = None, allowed_tenants: Iterable[str] | None = None, ttl_s: float | None = None, agent_id: str | None = None) -> ContextToken
```

Derive a new, attenuated token with reduced capabilities and updated delegation lineage.

### Function `mint_root`

```python
mint_root(*, user_ctx: dict[str, JsonValue], permissions: Iterable[str], ttl_s: float, allowed_tenants: Iterable[str] | None = None, user_id: str | None = None, agent_id: str | None = None, user_namespace: str = 'default') -> ContextToken
```

Create a new root capability token with specified permissions and identity attributes.

### Function `verify`

```python
verify(token: object, *, required_permission: str) -> None
```

Verify that the given token has not expired and possesses the required capability.

### Function `verify_unit_access`

```python
verify_unit_access(token: object, unit: ContextUnit, *, operation: str = 'read') -> None
```

Verify that the token is authorized to access a specific ContextUnit resource.

## `contextunity.core.types`

Path: `packages/core/src/contextunity/core/types.py`

Platform-wide type aliases for JSON payloads, gRPC contracts, and log context.

### Class `AsyncShutdownHook`

```python
class AsyncShutdownHook
```

Hook invoked before gRPC server shutdown.

### Class `ConfigFactory`

```python
class ConfigFactory
```

Lazy factory for service configuration singletons.

### Class `ErrorClassDecorator`

```python
class ErrorClassDecorator
```

Decorator that registers an exception subclass under a stable code.

### Class `GrpcServiceInterceptorContinuation`

```python
class GrpcServiceInterceptorContinuation
```

Next handler in the gRPC server interceptor chain.

### Class `GrpcServicerContext`

```python
class GrpcServicerContext
```

Protocol for gRPC servicer context - defines the interface we actually use.

### Class `GrpcStreamErrorResponseFactory`

```python
class GrpcStreamErrorResponseFactory
```

Build one fallback stream item when a streaming error decorator catches an exception.

### Class `GrpcUnaryErrorResponseFactory`

```python
class GrpcUnaryErrorResponseFactory
```

Build a fallback unary RPC response when an error decorator catches an exception.

### Function `is_json_dict`

```python
is_json_dict(value: object) -> TypeGuard[JsonDict]
```

Narrow wire data to a JSON object mapping (recursive L2 validation).

### Function `is_json_value`

```python
is_json_value(value: object) -> TypeGuard[JsonValue]
```

Recursively narrow wire data to a JSON-serializable value tree.

### Function `is_object_dict`

```python
is_object_dict(value: object) -> TypeGuard[dict[str, object]]
```

Narrow an arbitrary value to a string-keyed object dict.

### Function `is_object_iterable`

```python
is_object_iterable(value: object) -> TypeGuard[Iterable[object]]
```

Narrow an arbitrary value to a non-string iterable of objects.

### Function `is_object_list`

```python
is_object_list(value: object) -> TypeGuard[list[object]]
```

Narrow an arbitrary value to a list of objects.

### Function `is_object_mapping`

```python
is_object_mapping(value: object) -> TypeGuard[Mapping[object, object]]
```

Narrow an arbitrary value to a mapping.

### Function `is_object_pair`

```python
is_object_pair(value: object) -> TypeGuard[tuple[object, object]]
```

Narrow an arbitrary value to a two-element object tuple.

### Function `is_object_sequence`

```python
is_object_sequence(value: object) -> TypeGuard[tuple[object, ...] | list[object]]
```

Narrow an arbitrary value to a list or tuple.

### Function `is_object_set`

```python
is_object_set(value: object) -> TypeGuard[set[object] | frozenset[object]]
```

Narrow an arbitrary value to a set or frozenset.

### Function `is_object_tuple`

```python
is_object_tuple(value: object) -> TypeGuard[tuple[object, ...]]
```

Narrow an arbitrary value to a tuple of objects.

## `contextunity.core.types.GrpcServicerContext`

Path: `packages/core/src/contextunity/core/types.py`

### Function `abort`

```python
abort(code: object, details: str) -> None
```

### Function `invocation_metadata`

```python
invocation_metadata() -> Iterable[tuple[str, str | bytes]]
```

### Function `set_code`

```python
set_code(code: object) -> None
```

### Function `set_details`

```python
set_details(details: str) -> None
```

### Function `set_trailing_metadata`

```python
set_trailing_metadata(metadata: tuple[tuple[str, str], ...]) -> None
```


# ==========================================================================
# FILE: docs/reference/api/services-brain.md
# ==========================================================================

# ContextBrain

Generated from Python AST and docstrings with Griffe.

Component: `services-brain`
Package: `contextunity.brain`
Code path: `services/brain`
Role: Memory service: knowledge, graph, episodic/user facts, Blackboard, traces, storage backends.

Modules: `226`
Public classes/functions/methods: `648`

## `contextunity.brain`

Path: `services/brain/src/contextunity/brain/__init__.py`

Module providing Module docstring is missing capabilities.

## `contextunity.brain.__main__`

Path: `services/brain/src/contextunity/brain/__main__.py`

Module providing Module docstring is missing capabilities.

### Function `main`

```python
main()
```

CLI entry point.

## `contextunity.brain.cell_confidence`

Path: `services/brain/src/contextunity/brain/cell_confidence.py`

Source-type confidence caps for canonical BrainCells (Phase 3 M01).

### Function `cap_confidence`

```python
cap_confidence(source_type: str, confidence: float) -> float
```

Clamp confidence to the cap for ``source_type`` (anti-theater rule).

## `contextunity.brain.cli`

Path: `services/brain/src/contextunity/brain/cli.py`

contextunity.brain CLI entry point.

### Function `main`

```python
main(ctx)
```

CLI entry point. Backwards-compatible argument routing.

### Function `serve`

```python
serve()
```

Start the gRPC service.

## `contextunity.brain.core`

Path: `services/brain/src/contextunity/brain/core/__init__.py`

Core framework primitives for contextunity.brain.

## `contextunity.brain.core.config`

Path: `services/brain/src/contextunity/brain/core/config/__init__.py`

Modular configuration system for contextunity.brain.

## `contextunity.brain.core.config.ingestion`

Path: `services/brain/src/contextunity/brain/core/config/ingestion.py`

Ingestion pipeline configuration.

### Class `RAGConfig`

```python
class RAGConfig
```

Retrieval-Augmented Generation configuration.

## `contextunity.brain.core.config.main`

Path: `services/brain/src/contextunity/brain/core/config/main.py`

Main configuration class that combines all config modules.

### Class `BrainConfig`

```python
class BrainConfig
```

Main configuration class for contextunity.brain.

### Class `SynapsesConfig`

```python
class SynapsesConfig
```

BrainSynapse rollout flags.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> BrainConfig
```

Load brain config through the unified config loader.

## `contextunity.brain.core.config.models`

Path: `services/brain/src/contextunity/brain/core/config/models.py`

Model and LLM configuration.

### Class `IngestionModelsConfig`

```python
class IngestionModelsConfig
```

Per-ingestion-stage model configuration (canonical).

### Class `ModelSelector`

```python
class ModelSelector
```

Model selection + fallback for a single component.

### Class `ModelsConfig`

```python
class ModelsConfig
```

Configuration settings for ModelsConfig.

## `contextunity.brain.core.config.providers`

Path: `services/brain/src/contextunity/brain/core/config/providers.py`

Provider configurations for external services.

### Class `LocalOpenAIConfig`

```python
class LocalOpenAIConfig
```

Base URLs for local OpenAI-compatible servers.

### Class `OpenAIConfig`

```python
class OpenAIConfig
```

Configuration settings for OpenAIConfig.

### Class `PostgresConfig`

```python
class PostgresConfig
```

Configuration settings for PostgresConfig.

## `contextunity.brain.core.config.security`

Path: `services/brain/src/contextunity/brain/core/config/security.py`

Security configuration for contextunity.brain.

### Class `SecurityConfig`

```python
class SecurityConfig
```

Security settings for contextunity.brain.

### Class `SecurityPoliciesConfig`

```python
class SecurityPoliciesConfig
```

Security policies for data access control.

## `contextunity.brain.core.exceptions`

Path: `services/brain/src/contextunity/brain/core/exceptions.py`

Exception hierarchy for contextunity.brain.

### Class `BrainCellNotFoundError`

```python
class BrainCellNotFoundError
```

Requested BrainCell id does not exist for the resolved tenant scope.

### Class `BrainGraphError`

```python
class BrainGraphError
```

Knowledge graph operation failed.

### Class `BrainIngestionError`

```python
class BrainIngestionError
```

Document ingestion failed.

### Class `BrainPluginError`

```python
class BrainPluginError
```

Ingestion plugin failed.

### Class `BrainRegistryError`

```python
class BrainRegistryError
```

Registry lookup or registration failed.

### Class `BrainStorageError`

```python
class BrainStorageError
```

Brain storage is unavailable.

### Class `BrainValidationError`

```python
class BrainValidationError
```

Input or data validation failed.

### Class `ContextbrainError`

```python
class ContextbrainError
```

Base exception for contextunity.brain.

### Class `EmbeddingError`

```python
class EmbeddingError
```

Failed to generate embeddings.

### Class `SynapseDecayDisabledError`

```python
class SynapseDecayDisabledError
```

``decay_synapses`` was called while ``brain.yml: synapses.decay_enabled`` is off.

### Class `SynapseFeatureDisabledError`

```python
class SynapseFeatureDisabledError
```

BrainSynapse RPCs were called while ``brain.yml: synapses.enabled`` is off.

### Class `SynapseTenantMismatchError`

```python
class SynapseTenantMismatchError
```

A Synapse payload's ``tenant_id`` contradicts the caller's token scope.

## `contextunity.brain.core.interfaces`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

Core interfaces (ABCs + Protocols).

### Class `BaseAgent`

```python
class BaseAgent
```

Base class for LangGraph nodes (strict: nodes are classes).

### Class `BaseProvider`

```python
class BaseProvider
```

Sinks: accept ContextUnit envelope and persist/return it somewhere.

### Class `IRead`

```python
class IRead
```

Read interface (optionally secured; enforced when security enabled).

### Class `IWrite`

```python
class IWrite
```

Write interface (optionally secured; enforced when security enabled).

## `contextunity.brain.core.interfaces.BaseAgent`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `process`

```python
process(state: GraphState) -> dict[str, object]
```

Execute agent logic on the current graph state.

## `contextunity.brain.core.interfaces.BaseProvider`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `sink`

```python
sink(envelope: ContextUnit, *, token: ContextToken) -> object
```

Persist a ContextUnit to the target storage.

## `contextunity.brain.core.interfaces.IRead`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `read`

```python
read(query: str, *, limit: int = 5, filters: JsonDict | None = None, token: ContextToken) -> list[ContextUnit]
```

Retrieve ContextUnits matching a query.

## `contextunity.brain.core.interfaces.IWrite`

Path: `services/brain/src/contextunity/brain/core/interfaces.py`

### Function `write`

```python
write(data: ContextUnit, *, token: ContextToken) -> None
```

Persist a ContextUnit to the underlying store.

## `contextunity.brain.core.models`

Path: `services/brain/src/contextunity/brain/core/models.py`

Core data models for contextunity.brain.

### Class `Citation`

```python
class Citation
```

A citation reference for retrieved content.

### Class `RetrievedDoc`

```python
class RetrievedDoc
```

A retrieved document with metadata and content.

## `contextunity.brain.core.registry`

Path: `services/brain/src/contextunity/brain/core/registry.py`

Simplified registry system with factory pattern.

### Class `ComponentConstructor`

```python
class ComponentConstructor
```

Runtime class constructor wrapper with an explicit object return type.

### Class `ComponentFactory`

```python
class ComponentFactory
```

Factory for creating core components.

### Class `GraphBuilder`

```python
class GraphBuilder
```

Factory object that builds and returns a graph instance.

### Class `Registry`

```python
class Registry
```

Minimal registry for dynamic component registration.

### Function `register_agent`

```python
register_agent(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_agent', 'name': 'C'}]}, C]
```

Register an agent class.

### Function `register_connector`

```python
register_connector(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_connector', 'name': 'C'}]}, C]
```

Register a connector class for dynamic selection.

### Function `register_graph`

```python
register_graph(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_graph', 'name': 'GraphBuilder'}]}, GraphBuilder]
```

Decorator to register a graph builder.

### Function `register_provider`

```python
register_provider(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_provider', 'name': 'C'}]}, C]
```

Register a provider class for dynamic selection.

### Function `register_transformer`

```python
register_transformer(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'register_transformer', 'name': 'C'}]}, C]
```

Register a transformer class for dynamic selection.

### Function `scan`

```python
scan(plugin_dir: Path) -> None
```

Scan a directory for Python plugins and import them.

### Function `select_connector`

```python
select_connector(name: str, kwargs: object = {}) -> object
```

Dynamically select a connector from registry.

### Function `select_provider`

```python
select_provider(name: str, kwargs: object = {}) -> object
```

Dynamically select a provider from registry.

### Function `select_transformer`

```python
select_transformer(name: str, kwargs: object = {}) -> object
```

Dynamically select a transformer from registry.

## `contextunity.brain.core.registry.ComponentFactory`

Path: `services/brain/src/contextunity/brain/core/registry.py`

### Function `create_connector`

```python
create_connector(name: str, kwargs: object = {}) -> object
```

Create a data connector instance.

### Function `create_provider`

```python
create_provider(name: str, kwargs: object = {}) -> object
```

Create a storage provider instance.

### Function `create_transformer`

```python
create_transformer(name: str, kwargs: object = {}) -> object
```

Create a transformer instance.

### Function `register_connector_factory`

```python
register_connector_factory(cls, name: str, factory: ComponentConstructor) -> None
```

### Function `register_provider_factory`

```python
register_provider_factory(cls, name: str, factory: ComponentConstructor) -> None
```

### Function `register_transformer_factory`

```python
register_transformer_factory(cls, name: str, factory: ComponentConstructor) -> None
```

## `contextunity.brain.core.registry.Registry`

Path: `services/brain/src/contextunity/brain/core/registry.py`

### Function `get`

```python
get(key: str) -> object
```

Retrieve the requested operation.

### Function `has`

```python
has(key: str) -> bool
```

Check if a key exists in the registry.

### Function `list_keys`

```python
list_keys() -> list[str]
```

List all available keys in the registry.

### Function `register`

```python
register(key: str, value: object, *, overwrite: bool = False) -> None
```

Register the specified operation.

## `contextunity.brain.core.state`

Path: `services/brain/src/contextunity/brain/core/state.py`

Core (vendor-agnostic) agent state models.

### Function `get_last_user_query`

```python
get_last_user_query(messages: Sequence[BaseMessage]) -> str
```

Extract the text of the last HumanMessage from a list of messages.

## `contextunity.brain.core.types`

Path: `services/brain/src/contextunity/brain/core/types.py`

Core type definitions and utilities for contextunity.brain.

## `contextunity.brain.docs_ingest`

Path: `services/brain/src/contextunity/brain/docs_ingest.py`

Documentation-as-memory ingestion under the canonical ``_doc`` tenant.

### Class `DocumentationCellSource`

```python
class DocumentationCellSource
```

Validated source record ready to be written as a documentation BrainCell.

### Function `build_test_generated_documentation_cell`

```python
build_test_generated_documentation_cell(*, source_path: str, test_name: str, content: str, doc_type: str, phase: int = 3, visibility: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}) -> DocumentationCellSource
```

Build a changelog/runbook source record generated by a test.

### Function `content_hash_of`

```python
content_hash_of(content: str) -> str
```

Return a stable source hash for documentation content.

### Function `extract_doc_comment_cells`

```python
extract_doc_comment_cells(source_path: str, content: str, *, phase: int = 3, visibility: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}) -> list[DocumentationCellSource]
```

Extract ``[DOC:type]`` code comments into documentation source records.

### Function `extract_documentation_cells`

```python
extract_documentation_cells(source_path: str, content: str, *, phase: int = 3, visibility: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}) -> list[DocumentationCellSource]
```

Extract all supported documentation records from one source file.

### Function `extract_proto_documentation_cells`

```python
extract_proto_documentation_cells(source_path: str, content: str, *, phase: int = 3, visibility: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}) -> list[DocumentationCellSource]
```

Extract proto services and RPCs into documentation source records.

### Function `extract_pydantic_config_cells`

```python
extract_pydantic_config_cells(source_path: str, content: str, *, phase: int = 3, visibility: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}) -> list[DocumentationCellSource]
```

Extract Pydantic-style config class fields into documentation source records.

### Function `extract_yaml_config_cells`

```python
extract_yaml_config_cells(source_path: str, content: str, *, phase: int = 3, visibility: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}) -> list[DocumentationCellSource]
```

Extract YAML config keys into documentation source records.

### Function `ingest_documentation_cell`

```python
ingest_documentation_cell(storage: BrainStorageProtocol, *, content: str, source_path: str, doc_type: str, phase: int, symbol: str | None = None, visibility: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_VISIBILITY'}, lifecycle: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LIFECYCLE'}, metadata: JsonDict | None = None) -> str
```

Upsert one documentation BrainCell under ``_doc`` through ``upsert_cell``.

### Function `ingest_documentation_sources`

```python
ingest_documentation_sources(storage: BrainStorageProtocol, sources: Sequence[DocumentationCellSource]) -> list[str]
```

Write validated documentation source records as BrainCells.

## `contextunity.brain.evaluators`

Path: `services/brain/src/contextunity/brain/evaluators.py`

Module providing Module docstring is missing capabilities.

### Class `GroundTruthCase`

```python
class GroundTruthCase
```

### Class `MatchAgent`

```python
class MatchAgent
```

### Class `MatchEvaluator`

```python
class MatchEvaluator
```

Framework for evaluating Matcher Agent accuracy against a Golden Set.

### Class `MatchResult`

```python
class MatchResult
```

Result of a single match evaluation case.

## `contextunity.brain.evaluators.MatchEvaluator`

Path: `services/brain/src/contextunity/brain/evaluators.py`

### Function `evaluate`

```python
evaluate(agent_func: MatchAgent) -> dict[str, float]
```

Run evaluation against the provided agent function.

## `contextunity.brain.ingest`

Path: `services/brain/src/contextunity/brain/ingest.py`

Module providing Module docstring is missing capabilities.

### Class `IngestionService`

```python
class IngestionService
```

Handles the ETL pipeline for ingesting knowledge into contextunity.brain.

### Class `TextEmbedder`

```python
class TextEmbedder
```

## `contextunity.brain.ingest.IngestionService`

Path: `services/brain/src/contextunity/brain/ingest.py`

### Function `ingest_document`

```python
ingest_document(content: str | bytes, metadata: JsonDict, modality: str = 'text', embedder: TextEmbedder | None = None, tenant_id: str = 'default', user_id: str | None = None, source_type: str = 'document') -> str
```

Process and store content based on its modality.

## `contextunity.brain.ingest.TextEmbedder`

Path: `services/brain/src/contextunity/brain/ingest.py`

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

## `contextunity.brain.ingestion`

Path: `services/brain/src/contextunity/brain/ingestion/__init__.py`

Ingestion modules for various data processing pipelines.

## `contextunity.brain.ingestion.datasets`

Path: `services/brain/src/contextunity/brain/ingestion/datasets/__init__.py`

Dataset Generation Ingestion Module (Stub).

## `contextunity.brain.ingestion.etl`

Path: `services/brain/src/contextunity/brain/ingestion/etl/__init__.py`

ETL Ingestion Module (Stub).

## `contextunity.brain.ingestion.indexing`

Path: `services/brain/src/contextunity/brain/ingestion/indexing/__init__.py`

Search Index Ingestion Module (Stub).

## `contextunity.brain.ingestion.observability`

Path: `services/brain/src/contextunity/brain/ingestion/observability/__init__.py`

Observability Ingestion Module (Stub).

## `contextunity.brain.ingestion.rag`

Path: `services/brain/src/contextunity/brain/ingestion/rag/__init__.py`

RAG ingestion module (staged pipeline + helpers).

## `contextunity.brain.ingestion.rag.config`

Path: `services/brain/src/contextunity/brain/ingestion/rag/config.py`

Configuration and path constants for the ingestion pipeline.

### Class `IngestionPluginWithSourceDir`

```python
class IngestionPluginWithSourceDir
```

Plugin exposing a default assets subdirectory name.

### Function `ensure_directories_exist`

```python
ensure_directories_exist(paths: dict[str, Path] | None = None) -> None
```

Ensure all required asset directories exist.

### Function `get_assets_paths`

```python
get_assets_paths(config: RagIngestionConfig | None = None) -> dict[str, Path]
```

Get standardized asset paths from configuration.

### Function `get_plugin_source_dir`

```python
get_plugin_source_dir(plugin_type: str, config: RagIngestionConfig | None = None, plugin_instance: IngestionPluginWithSourceDir | None = None) -> Path
```

Get source directory for a specific plugin type.

### Function `load_config`

```python
load_config(config_path: Path | None = None, *, force: bool = False) -> RagIngestionConfig
```

Load configuration from TOML file (cached).

## `contextunity.brain.ingestion.rag.core`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/__init__.py`

Core ingestion pipeline components.

## `contextunity.brain.ingestion.rag.core.batch`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/batch.py`

Unified batch processing utilities for LLM operations.

### Class `BatchResult`

```python
class BatchResult
```

Result of batch processing with success/failure tracking.

### Function `batch_transform`

```python
batch_transform(items: Sequence[T], *, core_cfg: BrainConfig, prompt_builder: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'list'}, 'slice': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'tuple'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'batch_transform', 'name': 'int'}, {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'T'}], 'implicit': True}}}]}, str], result_parser: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'batch_transform', 'name': 'str'}, {'cls': 'ExprName', 'member': 'batch_transform', 'name': 'int'}]}, R | None], batch_size: int = 50, model: str | None = None, label: str = 'items') -> dict[int, R]
```

Batch transform items, returning dict of index -> result.

### Function `batch_validate`

```python
batch_validate(items: Sequence[T], *, core_cfg: BrainConfig, prompt_builder: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_validate', 'name': 'list'}, 'slice': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'batch_validate', 'name': 'tuple'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'batch_validate', 'name': 'int'}, {'cls': 'ExprName', 'member': 'batch_validate', 'name': 'T'}], 'implicit': True}}}]}, str], batch_size: int = 50, model: str | None = None, parse_decision: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'batch_validate', 'name': 'str'}]}, bool] = {'body': {'cls': 'ExprCompare', 'comparators': [{'arguments': [], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 's'}, {'cls': 'ExprName', 'member': None, 'name': 'upper'}]}}], 'left': "'VALUABLE'", 'operators': ['in']}, 'cls': 'ExprLambda', 'parameters': [{'annotation': None, 'cls': 'ExprParameter', 'default': None, 'kind': 'positional or keyword', 'name': 's'}]}, on_error: str = 'keep', label: str = 'items') -> set[int]
```

Batch validate items, returning indices of valid items.

### Function `chunked`

```python
chunked(iterable: Iterable[T], size: int) -> Iterable[list[T]]
```

Yield successive chunks of given size from iterable.

### Function `filter_by_indices`

```python
filter_by_indices(items: Sequence[T], valid_indices: set[int]) -> list[T]
```

Filter sequence keeping only items at valid indices.

## `contextunity.brain.ingestion.rag.core.batch.BatchResult`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/batch.py`

### Function `get`

```python
get(idx: int, default: T | None = None) -> T | None
```

Get result by original index.

## `contextunity.brain.ingestion.rag.core.constants`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/constants.py`

Named constants for ingestion pipeline.

## `contextunity.brain.ingestion.rag.core.loaders`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/loaders.py`

Common file loading utilities and mixins for ingestion plugins.

### Class `FileLoaderMixin`

```python
class FileLoaderMixin
```

Mixin providing common file loading utilities for plugins.

### Class `LoadedFile`

```python
class LoadedFile
```

Result of loading a single file.

### Function `find_alternative_dir`

```python
find_alternative_dir(base_path: Path, alternatives: tuple[str, ...]) -> Path | None
```

Find first existing alternative directory.

### Function `iter_files`

```python
iter_files(directory: Path, *, extensions: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': ["'.txt'", "'.md'"], 'implicit': False}, recursive: bool = False, skip_hidden: bool = True) -> Iterator[Path]
```

Iterate over files matching extensions in directory.

### Function `load_text_files`

```python
load_text_files(directory: Path, *, extensions: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': ["'.txt'", "'.md'"], 'implicit': False}, transform: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'load_text_files', 'name': 'LoadedFile'}]}, LoadedFile | None] | None = None) -> list[LoadedFile]
```

Load all text files from directory.

### Function `read_text_file`

```python
read_text_file(path: Path, *, encodings: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': ["'utf-8'", "'cp1252'", "'latin-1'"], 'implicit': False}, errors: str = 'ignore') -> LoadedFile | None
```

Read text file with encoding fallback.

## `contextunity.brain.ingestion.rag.core.plugins`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/plugins.py`

Base class for ingestion plugins.

### Class `IngestionPlugin`

```python
class IngestionPlugin
```

Abstract base class for ingestion plugins.

## `contextunity.brain.ingestion.rag.core.plugins.IngestionPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/plugins.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Scans the assets directory and loads raw content.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], *, taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None) -> list[ShadowRecord]
```

Chunks the raw data and transforms it into ShadowRecords.

## `contextunity.brain.ingestion.rag.core.prompts`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/prompts.py`

Centralized prompt templates for ingestion-time LLM calls.

### Function `book_batch_analysis_prompt`

```python
book_batch_analysis_prompt(*, items_text: str, taxonomy_categories: list[str] | None = None) -> str
```

Prompt for batch LLM analysis of book chunks.

### Function `qa_batch_analysis_prompt`

```python
qa_batch_analysis_prompt(*, items_text: str, taxonomy_categories: list[str] | None = None) -> str
```

Qa batch analysis prompt.

### Function `qa_rephrase_question_prompt`

```python
qa_rephrase_question_prompt(*, question: str, answer: str) -> str
```

Prompt to rephrase unclear questions using answer context.

### Function `qa_speaker_detection_prompt`

```python
qa_speaker_detection_prompt(*, transcript: str) -> str
```

Qa speaker detection prompt.

### Function `qa_validate_answer_prompt`

```python
qa_validate_answer_prompt(*, answer_text: str, topic: str) -> str
```

Prompt to validate if QA answer content is worth indexing.

### Function `qa_validate_question_prompt`

```python
qa_validate_question_prompt(*, raw_text: str, answer_context: str) -> str
```

Prompt to validate and extract meaningful questions from conversation text.

### Function `video_validate_segment_prompt`

```python
video_validate_segment_prompt(*, segment_text: str, video_title: str) -> str
```

Prompt to validate if a video segment is worth indexing.

### Function `web_summary_prompt`

```python
web_summary_prompt(*, content: str, categories: list[str] | None = None) -> str
```

Web summary prompt.

## `contextunity.brain.ingestion.rag.core.registry`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/registry.py`

Plugin registry for ingestion plugins.

### Function `get_all_plugins`

```python
get_all_plugins() -> list[type[IngestionPlugin]]
```

Get all registered plugins.

### Function `get_plugin_class`

```python
get_plugin_class(source_type: str) -> type[IngestionPlugin]
```

Retrieve a plugin class by source type.

### Function `register_plugin`

```python
register_plugin(source_type: str)
```

Decorator to register a plugin class.

## `contextunity.brain.ingestion.rag.core.types`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/types.py`

Core data types for the ingestion pipeline.

### Class `BaseStructData`

```python
class BaseStructData
```

Represent and manage Base Struct Data logic within the system.

### Class `BookStructData`

```python
class BookStructData
```

Represent and manage Book Struct Data logic within the system.

### Class `GraphEnrichmentResult`

```python
class GraphEnrichmentResult
```

Result of a graph enrichment call used during ingestion.

### Class `IngestionMetadata`

```python
class IngestionMetadata
```

Flexible metadata container for ingestion data.

### Class `KnowledgeStructData`

```python
class KnowledgeStructData
```

Represent and manage Knowledge Struct Data logic within the system.

### Class `QAStructData`

```python
class QAStructData
```

Represent and manage Q A Struct Data logic within the system.

### Class `RawData`

```python
class RawData
```

Intermediate object returned by loaders.

### Class `ShadowRecord`

```python
class ShadowRecord
```

Final output object that maps to Vertex AI schema.

### Class `VideoStructData`

```python
class VideoStructData
```

Represent and manage Video Struct Data logic within the system.

### Class `WebStructData`

```python
class WebStructData
```

Represent and manage Web Struct Data logic within the system.

## `contextunity.brain.ingestion.rag.core.utils`

Path: `services/brain/src/contextunity/brain/ingestion/rag/core/utils.py`

Shared ingestion helpers.

### Function `build_enriched_input_text`

```python
build_enriched_input_text(*, content: str, keywords: list[str] | None = None, summary: str | None = None, parent_categories: list[str] | None = None) -> str
```

Build ShadowRecord.input_text (search payload) with natural-language enrichment.

### Function `clean_markdown_headers`

```python
clean_markdown_headers(text: str) -> str
```

Clean markdown headers: strip extra spaces and normalize formatting.

### Function `clean_str_list`

```python
clean_str_list(items: Sequence[object] | None, *, limit: int, dedupe_case_insensitive: bool = True) -> list[str]
```

Normalize a list of mixed items into a list of strings (optionally de-duped).

### Function `filter_testimonial_signatures`

```python
filter_testimonial_signatures(content: str) -> str
```

Filter out testimonial signature lines that shouldn't be treated as chapters.

### Function `get_graph_enrichment`

```python
get_graph_enrichment(*, text: str, enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'get_graph_enrichment', 'name': 'str'}]}, GraphEnrichmentResult]) -> tuple[list[str], str, list[str]]
```

Normalize GraphEnricher output to (keywords, summary, parent_categories).

### Function `is_str_dict`

```python
is_str_dict(obj: object) -> TypeGuard[dict[str, object]]
```

Narrow *obj* to ``dict[str, object]``.

### Function `llm_generate_tsv`

```python
llm_generate_tsv(*, core_cfg: BrainConfig, prompt: str, model: str, max_tokens: int = 2048, temperature: float = 0.1, retries: int = 3) -> str
```

LLM call with retry, returns raw text (for TSV parsing).

### Function `load_taxonomy_safe`

```python
load_taxonomy_safe(taxonomy_path: Path | None = None) -> StructData | None
```

Load taxonomy JSON from disk with graceful degradation.

### Function `normalize_ambiguous_unicode`

```python
normalize_ambiguous_unicode(text: str) -> str
```

Normalize ambiguous unicode characters to ASCII equivalents.

### Function `normalize_clean_text`

```python
normalize_clean_text(text: str) -> str
```

Normalize UI text fields (quote/answer) to a clean, human-readable string.

### Function `parallel_map`

```python
parallel_map(items: Iterable[T], fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'parallel_map', 'name': 'T'}]}, R], *, workers: int, ordered: bool = False, swallow_exceptions: bool = True) -> list[R | None]
```

Run fn(item) across items with bounded parallelism.

### Function `parse_tsv_line`

```python
parse_tsv_line(line: str) -> list[str]
```

Split TSV line, handling both real tabs and literal '<TAB>'.

### Function `resolve_workers`

```python
resolve_workers(*, config: RagIngestionConfig, workers: int | None) -> int
```

Resolve requested worker count.

### Function `strip_markdown_from_text`

```python
strip_markdown_from_text(text: str) -> str
```

Strip markdown formatting from text (headers, bold, italic, etc.).

## `contextunity.brain.ingestion.rag.graph`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/__init__.py`

Knowledge graph package.

## `contextunity.brain.ingestion.rag.graph.builder`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/builder.py`

Knowledge graph builder from raw data.

### Class `GraphBuilder`

```python
class GraphBuilder
```

Builds a knowledge graph from raw ingestion data.

## `contextunity.brain.ingestion.rag.graph.builder.GraphBuilder`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/builder.py`

### Function `build`

```python
build(raw_data_list: list[RawData], output_path: Path, *, incremental: bool = False) -> None
```

Build graph from raw data and save to disk.

## `contextunity.brain.ingestion.rag.graph.lookup`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/lookup.py`

Knowledge graph enricher for text chunks.

### Class `GraphEnricher`

```python
class GraphEnricher
```

Enriches text chunks with knowledge graph context.

## `contextunity.brain.ingestion.rag.graph.lookup.GraphEnricher`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/lookup.py`

### Function `get_context`

```python
get_context(text_chunk: str) -> GraphEnrichmentResult
```

Get graph context for a text chunk.

## `contextunity.brain.ingestion.rag.graph.prompts`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/prompts.py`

Prompts for knowledge graph extraction.

### Function `build_taxonomy_context`

```python
build_taxonomy_context(taxonomy: JsonDict | None) -> str
```

Build taxonomy context string for the extraction prompt.

### Function `format_extraction_prompt`

```python
format_extraction_prompt(text: str, taxonomy: JsonDict | None = None) -> str
```

Format the extraction prompt with text and taxonomy context.

## `contextunity.brain.ingestion.rag.graph.serialization`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/serialization.py`

Secure graph serialization utilities.

### Function `load_graph_secure`

```python
load_graph_secure(file_path: Path, hash_file_path: Path | None = None) -> [str]
```

Load a graph securely with integrity verification.

### Function `save_graph_secure`

```python
save_graph_secure(graph: [str], file_path: Path, hash_file_path: Path | None = None) -> None
```

Save a graph securely with integrity verification.

## `contextunity.brain.ingestion.rag.graph.utils`

Path: `services/brain/src/contextunity/brain/ingestion/rag/graph/utils.py`

Graph building utilities.

### Function `clean_entity`

```python
clean_entity(entity: str) -> str | None
```

Clean entity name, removing OCR artifacts, whitespace, and special chars.

### Function `clean_label`

```python
clean_label(label: str, allowed_labels: set[str]) -> str | None
```

Clean and validate relation label. Returns None if invalid.

### Function `extract_name_key`

```python
extract_name_key(name: str) -> str | None
```

Extract name key for grouping (first name + initial or first name).

### Function `find_best_canonical`

```python
find_best_canonical(entity: str, candidates: list[tuple[int, str]], max_diff: int = 10) -> str | None
```

Find best canonical form from candidates (prefer longest, within max_diff).

### Function `is_name_like`

```python
is_name_like(text: str) -> bool
```

Check if text looks like a name (multi-word).

### Function `normalize_article`

```python
normalize_article(text: str) -> str
```

Remove leading articles from text.

## `contextunity.brain.ingestion.rag.plugins`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/__init__.py`

Ingestion plugins for various content types.

## `contextunity.brain.ingestion.rag.plugins.book`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/__init__.py`

Book plugin components.

## `contextunity.brain.ingestion.rag.plugins.book.analyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/analyzer.py`

Book analysis component for Book plugin.

### Class `BookAnalyzer`

```python
class BookAnalyzer
```

Handles batch analysis and chunking of book content.

## `contextunity.brain.ingestion.rag.plugins.book.analyzer.BookAnalyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/analyzer.py`

### Function `analyze_batch`

```python
analyze_batch(chunks: list[str]) -> list[JsonDict]
```

Analyze book chunks in batch for themes and topics.

### Function `chunk_by_chapters`

```python
chunk_by_chapters(content: str, chapters: list[JsonDict]) -> list[JsonDict]
```

Split content by chapter boundaries.

### Function `estimate_reading_time`

```python
estimate_reading_time(text: str) -> int
```

Estimate reading time in minutes.

## `contextunity.brain.ingestion.rag.plugins.book.extractor`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/extractor.py`

PDF extraction component for Book plugin.

### Class `PDFExtractor`

```python
class PDFExtractor
```

Handles PDF parsing and table of contents extraction.

## `contextunity.brain.ingestion.rag.plugins.book.extractor.PDFExtractor`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/extractor.py`

### Function `extract_text_with_pymupdf4llm`

```python
extract_text_with_pymupdf4llm(pdf_path: Path) -> str
```

Extract text using pymupdf4llm for better formatting.

### Function `extract_toc`

```python
extract_toc(pdf_path: Path) -> list[JsonDict]
```

Extract table of contents from PDF.

### Function `get_page_count`

```python
get_page_count(pdf_path: Path) -> int
```

Get total page count of PDF.

## `contextunity.brain.ingestion.rag.plugins.book.normalizer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/normalizer.py`

Content normalization component for Book plugin.

### Class `ContentNormalizer`

```python
class ContentNormalizer
```

Handles text cleaning and normalization for book content.

## `contextunity.brain.ingestion.rag.plugins.book.normalizer.ContentNormalizer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/normalizer.py`

### Function `clean_text`

```python
clean_text(text: str) -> str
```

Clean and normalize extracted text.

### Function `normalize_unicode`

```python
normalize_unicode(text: str) -> str
```

Normalize problematic Unicode characters.

### Function `split_into_chunks`

```python
split_into_chunks(text: str, max_chunk_size: int = 2000) -> list[str]
```

Split text into manageable chunks.

## `contextunity.brain.ingestion.rag.plugins.book.plugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/plugin.py`

Book ingestion plugin using PyMuPDF TOC extraction for accurate chapter detection.

### Class `BookPlugin`

```python
class BookPlugin
```

Plugin for processing PDF books using PyMuPDF TOC extraction for accurate chapter detection.

### Function `clean_book_content`

```python
clean_book_content(text: str, *, keep_page_markers: bool = False) -> str
```

Remove PDF artifacts and formatting noise from book content.

## `contextunity.brain.ingestion.rag.plugins.book.plugin.BookPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/plugin.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load PDF files using PyMuPDF TOC for chapter extraction and pymupdf4llm for content.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform book data by chunking within chapters (by paragraphs, avoid mid-sentence breaks).

## `contextunity.brain.ingestion.rag.plugins.book.transformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/transformer.py`

Main Book transformer that orchestrates all book processing components.

### Class `BookTransformer`

```python
class BookTransformer
```

Main book transformer that orchestrates all book processing.

## `contextunity.brain.ingestion.rag.plugins.book.transformer.BookTransformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/book/transformer.py`

### Function `create_structured_records`

```python
create_structured_records(transformation_result: JsonDict, taxonomy: StructData | None = None) -> list[JsonDict]
```

Create structured records from transformation result.

### Function `transform_multiple_pdfs`

```python
transform_multiple_pdfs(pdf_paths: list[Path]) -> list[JsonDict]
```

Transform multiple PDFs.

### Function `transform_pdf`

```python
transform_pdf(pdf_path: Path) -> JsonDict
```

Transform a single PDF into processed content.

## `contextunity.brain.ingestion.rag.plugins.qa`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/__init__.py`

QA plugin components.

## `contextunity.brain.ingestion.rag.plugins.qa.analyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/analyzer.py`

Question analysis component for QA plugin.

### Class `QuestionAnalyzer`

```python
class QuestionAnalyzer
```

Handles question extraction, validation, and analysis.

## `contextunity.brain.ingestion.rag.plugins.qa.analyzer.QuestionAnalyzer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/analyzer.py`

### Function `analyze_segments_batch`

```python
analyze_segments_batch(chunks: list[JsonDict]) -> dict[int, dict[str, str]]
```

Analyze conversation segments in batch using LLM.

## `contextunity.brain.ingestion.rag.plugins.qa.plugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/plugin.py`

Q&A ingestion plugin for conversational transcripts.

### Class `QAPlugin`

```python
class QAPlugin
```

Plugin for processing conversational Q&A transcripts with speaker identification.

## `contextunity.brain.ingestion.rag.plugins.qa.plugin.QAPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/plugin.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load Q&A transcripts from text files.

### Function `merge_interruptions`

```python
merge_interruptions(interactions: list[dict[str, str]]) -> list[dict[str, str]]
```

Merge short speaker interruptions with previous segment.

### Function `set_core_cfg`

```python
set_core_cfg(core_cfg: BrainConfig) -> None
```

Configure the core cfg settings.

### Function `split_by_speakers_llm`

```python
split_by_speakers_llm(content: str) -> list[dict[str, str]]
```

Split content by speaker changes using LLM.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform conversational transcripts into Q&A chunks.

## `contextunity.brain.ingestion.rag.plugins.qa.speaker`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/speaker.py`

Speaker processing component for QA plugin.

### Class `SpeakerProcessor`

```python
class SpeakerProcessor
```

Handles speaker detection and conversation segmentation.

## `contextunity.brain.ingestion.rag.plugins.qa.speaker.SpeakerProcessor`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/speaker.py`

### Function `merge_interruptions`

```python
merge_interruptions(interactions: list[dict[str, str]]) -> list[dict[str, str]]
```

Merge short interruptions with previous speaker turns.

### Function `split_by_speakers_llm`

```python
split_by_speakers_llm(content: str) -> list[dict[str, str]]
```

Use LLM to split conversation by speakers.

## `contextunity.brain.ingestion.rag.plugins.qa.taxonomy_mapper`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/taxonomy_mapper.py`

Taxonomy mapping component for QA plugin.

### Class `TaxonomyMapper`

```python
class TaxonomyMapper
```

Handles mapping of content to taxonomy categories.

## `contextunity.brain.ingestion.rag.plugins.qa.taxonomy_mapper.TaxonomyMapper`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/taxonomy_mapper.py`

### Function `map_to_taxonomy`

```python
map_to_taxonomy(content: str, taxonomy: StructData | None = None) -> list[str]
```

Map content to relevant taxonomy categories.

### Function `update_taxonomy`

```python
update_taxonomy(new_taxonomy: StructData) -> None
```

Update the taxonomy data.

## `contextunity.brain.ingestion.rag.plugins.qa.transformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/transformer.py`

Main QA transformer that orchestrates all QA processing components.

### Class `QATransformer`

```python
class QATransformer
```

Main QA transformer that orchestrates all QA processing.

## `contextunity.brain.ingestion.rag.plugins.qa.transformer.QATransformer`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/qa/transformer.py`

### Function `transform_content`

```python
transform_content(content: str, taxonomy: StructData | None = None, *, session_title: str = '') -> list[JsonDict]
```

Transform raw QA content into structured Q&A pairs.

## `contextunity.brain.ingestion.rag.plugins.text`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/text.py`

Generic text/knowledge ingestion plugin.

### Class `TextPlugin`

```python
class TextPlugin
```

Plugin for processing generic text/knowledge files.

## `contextunity.brain.ingestion.rag.plugins.text.TextPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/text.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load .txt or .md files as-is.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform text data with taxonomy term matching for enhanced retrieval.

## `contextunity.brain.ingestion.rag.plugins.video`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/video.py`

Video ingestion plugin.

### Class `VideoPlugin`

```python
class VideoPlugin
```

Plugin for processing video transcripts.

### Function `extract_youtube_id_from_filename`

```python
extract_youtube_id_from_filename(filename: str) -> tuple[str | None, str]
```

Extract YouTube ID from filename and return clean title.

### Function `smart_glue_words`

```python
smart_glue_words(words: list[JsonDict]) -> list[JsonDict]
```

Combine words into sentences using smart gluing logic.

## `contextunity.brain.ingestion.rag.plugins.video.VideoPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/video.py`

### Function `load`

```python
load(assets_path: str) -> list[RawData]
```

Load video transcripts from JSON files or youtube_transcript_api format.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform video data using sliding window chunking.

## `contextunity.brain.ingestion.rag.plugins.web`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/web.py`

Web content ingestion plugin.

### Class `WebPlugin`

```python
class WebPlugin
```

Plugin for processing web content.

## `contextunity.brain.ingestion.rag.plugins.web.WebPlugin`

Path: `services/brain/src/contextunity/brain/ingestion/rag/plugins/web.py`

### Function `load`

```python
load(assets_path: str, config: RagIngestionConfig | None = None) -> list[RawData]
```

Load web content from multiple supported formats.

### Function `transform`

```python
transform(data: list[RawData], enrichment_func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'transform', 'name': 'str'}]}, GraphEnrichmentResult], taxonomy_path: Path | None = None, config: RagIngestionConfig | None = None, core_cfg: BrainConfig | None = None, kwargs: object = {}) -> list[ShadowRecord]
```

Transform web data using standard text splitting with taxonomy keywords.

## `contextunity.brain.ingestion.rag.processors`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/__init__.py`

Processors for ingestion pipeline.

### Function `generate_persona_profile`

```python
generate_persona_profile(all_data: list[RawData], output_path: Path, *, core_cfg: BrainConfig, persona_name: str = 'Speaker Name', bio_text: str | None = None, sample_count: int = 50, max_chars_per_sample: int = 500, max_output_tokens: int = 8192) -> None
```

Lazy import wrapper to avoid circular imports at module import time.

## `contextunity.brain.ingestion.rag.processors.style`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/style.py`

Style processor for persona profile generation.

### Function `generate_persona_profile`

```python
generate_persona_profile(all_data: list[RawData], output_path: Path, *, core_cfg: BrainConfig, persona_name: str = 'Speaker Name', bio_text: str | None = None, sample_count: int = 50, max_chars_per_sample: int = 500, max_output_tokens: int = 8192) -> None
```

Generate a persona system instruction from content samples.

## `contextunity.brain.ingestion.rag.processors.taxonomy`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy/__init__.py`

Taxonomy ingestion helpers (sampling, triage, guided extraction).

## `contextunity.brain.ingestion.rag.processors.taxonomy.common`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy/common.py`

Module providing Module docstring is missing capabilities.

### Class `TaxonomySample`

```python
class TaxonomySample
```

Represent and manage Taxonomy Sample logic within the system.

### Function `clean_for_taxonomy_sample`

```python
clean_for_taxonomy_sample(text: str) -> str
```

Deterministic cleaning for taxonomy extraction.

### Function `stable_hash_u64`

```python
stable_hash_u64(s: str) -> int
```

Deterministic hash used for sampling (order-independent).

### Function `windowed_snippets`

```python
windowed_snippets(text: str, *, window_chars: int, max_windows: int) -> list[str]
```

Deterministically sample multiple windows from long content.

## `contextunity.brain.ingestion.rag.processors.taxonomy.sampling`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy/sampling.py`

Module providing Module docstring is missing capabilities.

### Function `collect_clean_text_samples_from_dir`

```python
collect_clean_text_samples_from_dir(*, clean_text_dir: Path, config: RagIngestionConfig, max_samples: int) -> list[TaxonomySample]
```

Pass A: deterministic, doc-aware sampling from CleanText JSONL files.

## `contextunity.brain.ingestion.rag.processors.taxonomy_builder`

Path: `services/brain/src/contextunity/brain/ingestion/rag/processors/taxonomy_builder.py`

Taxonomy builder (CleanText -> taxonomy.json).

### Function `build_taxonomy`

```python
build_taxonomy(source_root: Path, output_path: Path, config: RagIngestionConfig, core_cfg: BrainConfig, *, force_rebuild: bool = False, workers: int = 4) -> JsonDict
```

Build taxonomy from CleanText samples.

## `contextunity.brain.ingestion.rag.protocols`

Path: `services/brain/src/contextunity/brain/ingestion/rag/protocols.py`

Protocol surfaces for optional third-party ingestion dependencies.

### Class `DiscoveryEngineV1Bindings`

```python
class DiscoveryEngineV1Bindings
```

Typed accessors for ``google.cloud.discoveryengine_v1``.

### Function `bs4_parse`

```python
bs4_parse(html: str) -> _HtmlSoup
```

Parse HTML with BeautifulSoup when ``bs4`` is installed.

### Function `discovery_engine_v1_bindings`

```python
discovery_engine_v1_bindings() -> DiscoveryEngineV1Bindings
```

Load Discovery Engine v1 symbols without propagating library ``Any``.

### Function `fitz_get_toc`

```python
fitz_get_toc(path: str | Path) -> list[tuple[int, str, int]]
```

Read PDF table of contents as (level, title, page) tuples.

### Function `fitz_is_available`

```python
fitz_is_available() -> bool
```

Return whether PyMuPDF can be loaded.

### Function `fitz_open`

```python
fitz_open(path: str | Path) -> _PdfDocument
```

Open a PDF via PyMuPDF without propagating ``Any`` from dynamic imports.

### Function `fitz_page_count`

```python
fitz_page_count(path: str | Path) -> int
```

Return total page count for a PDF.

### Function `fitz_page_text`

```python
fitz_page_text(doc: _PdfDocument, page_index: int) -> str
```

Extract plain text from a single PDF page.

### Function `gcs_storage_client`

```python
gcs_storage_client() -> _GcsClient
```

Construct a GCS client without propagating library ``Any``.

### Function `import_module_object`

```python
import_module_object(name: str) -> object
```

Load a module without propagating ``importlib``'s ``Any``.

### Function `pymupdf4llm_to_markdown`

```python
pymupdf4llm_to_markdown(path: str | Path, kwargs: object = {}) -> str
```

Convert PDF to markdown via pymupdf4llm when installed.

### Function `soup_anchor_hrefs`

```python
soup_anchor_hrefs(soup: _HtmlSoup) -> list[str]
```

Extract absolute-ready href strings from anchor tags.

### Function `soup_decompose_tags`

```python
soup_decompose_tags(soup: _HtmlSoup, names: list[str]) -> None
```

Remove script/style/noscript tags from a parsed document.

### Function `soup_meta_content`

```python
soup_meta_content(soup: _HtmlSoup, *, name: str | None = None, prop: str | None = None) -> str
```

### Function `soup_plain_text`

```python
soup_plain_text(soup: _HtmlSoup) -> str
```

### Function `soup_title_text`

```python
soup_title_text(soup: _HtmlSoup) -> str
```

### Function `toc_entry_to_json`

```python
toc_entry_to_json(level: int, title: str, page: int) -> JsonDict
```

Normalize a TOC tuple into ingestion JSON.

### Function `trafilatura_extract`

```python
trafilatura_extract(html: str) -> str
```

Extract main text with trafilatura when installed.

### Function `try_activate_pymupdf_layout`

```python
try_activate_pymupdf_layout() -> None
```

Activate pymupdf.layout when present (optional quality improvement).

### Function `urlopen_response`

```python
urlopen_response(req: object, *, timeout: float) -> _HttpResponse
```

``urllib.request.urlopen`` with a typed response surface.

## `contextunity.brain.ingestion.rag.settings`

Path: `services/brain/src/contextunity/brain/ingestion/rag/settings.py`

Typed ingestion configuration (Pydantic).

### Class `BookSection`

```python
class BookSection
```

Represent and manage Book Section logic within the system.

### Class `EnrichmentSection`

```python
class EnrichmentSection
```

Represent and manage Enrichment Section logic within the system.

### Class `GraphSection`

```python
class GraphSection
```

Represent and manage Graph Section logic within the system.

### Class `IngestionSection`

```python
class IngestionSection
```

Represent and manage Ingestion Section logic within the system.

### Class `KeyphrasesSection`

```python
class KeyphrasesSection
```

Represent and manage Keyphrases Section logic within the system.

### Class `LocalSection`

```python
class LocalSection
```

Represent and manage Local Section logic within the system.

### Class `ModelsSection`

```python
class ModelsSection
```

Represent and manage Models Section logic within the system.

### Class `NerSection`

```python
class NerSection
```

Represent and manage Ner Section logic within the system.

### Class `PathsSection`

```python
class PathsSection
```

Represent and manage Paths Section logic within the system.

### Class `PersonaSection`

```python
class PersonaSection
```

Represent and manage Persona Section logic within the system.

### Class `PluginDir`

```python
class PluginDir
```

Represent and manage Plugin Dir logic within the system.

### Class `PluginsSection`

```python
class PluginsSection
```

Represent and manage Plugins Section logic within the system.

### Class `QASection`

```python
class QASection
```

Represent and manage Q A Section logic within the system.

### Class `RagIngestionConfig`

```python
class RagIngestionConfig
```

Configuration settings for RagIngestionConfig.

### Class `TaxonomySection`

```python
class TaxonomySection
```

Represent and manage Taxonomy Section logic within the system.

### Class `UploadGCloudSection`

```python
class UploadGCloudSection
```

Represent and manage Upload G Cloud Section logic within the system.

### Class `UploadPostgresSection`

```python
class UploadPostgresSection
```

Represent and manage Upload Postgres Section logic within the system.

### Class `UploadSection`

```python
class UploadSection
```

Represent and manage Upload Section logic within the system.

### Class `ValidationSection`

```python
class ValidationSection
```

Represent and manage Validation Section logic within the system.

### Class `VideoSection`

```python
class VideoSection
```

Represent and manage Video Section logic within the system.

### Class `WebSection`

```python
class WebSection
```

Represent and manage Web Section logic within the system.

## `contextunity.brain.ingestion.rag.settings.RagIngestionConfig`

Path: `services/brain/src/contextunity/brain/ingestion/rag/settings.py`

### Function `assets_paths`

```python
assets_paths() -> dict[str, Path]
```

Assets paths.

## `contextunity.brain.ingestion.rag.stages`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/__init__.py`

Ingestion staged pipeline.

## `contextunity.brain.ingestion.rag.stages.cognee_kg`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/cognee_kg.py`

Stage: Cognee KG extraction (nodes + edges JSONL).

### Function `extract_cognee_kg`

```python
extract_cognee_kg(*, config: RagIngestionConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Extract cognee kg.

## `contextunity.brain.ingestion.rag.stages.deploy`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/deploy.py`

Stage 6: JSONL -> Cloud -> Search Index.

### Function `deploy_jsonl_files`

```python
deploy_jsonl_files(*, jsonl_paths_by_type: dict[str, str], config: RagIngestionConfig, wait: bool) -> dict[str, UploadResult]
```

Deploy JSONL files using configured upload provider.

## `contextunity.brain.ingestion.rag.stages.enrich`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/enrich.py`

Enrichment stage: add NER + keyphrases metadata to CleanText.

### Function `enrich_clean_text`

```python
enrich_clean_text(*, config: RagIngestionConfig, core_cfg: BrainConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Enrich clean text.

## `contextunity.brain.ingestion.rag.stages.export`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/export.py`

Stage 5: ShadowRecords -> per-type Vertex import JSONL.

### Function `export_jsonl_per_type`

```python
export_jsonl_per_type(*, config: RagIngestionConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Export jsonl per type.

## `contextunity.brain.ingestion.rag.stages.load_postgres_kg`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/load_postgres_kg.py`

Stage: Load cells/cell_edges/cell_aliases into Postgres.

### Function `load_postgres_kg`

```python
load_postgres_kg(*, config: RagIngestionConfig) -> dict[str, str]
```

Load postgres kg.

## `contextunity.brain.ingestion.rag.stages.persona`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/persona.py`

Stage 1b: CleanText -> persona.txt (optional).

### Function `build_persona`

```python
build_persona(*, config: RagIngestionConfig, core_cfg: BrainConfig) -> Path | None
```

Build persona.

## `contextunity.brain.ingestion.rag.stages.preprocess`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/preprocess.py`

Stage 1: Raw -> CleanText (persisted per source type).

### Function `preprocess_to_clean_text`

```python
preprocess_to_clean_text(*, core_cfg: BrainConfig, config: RagIngestionConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, Path]
```

Preprocess raw sources into clean_text JSONL per type.

## `contextunity.brain.ingestion.rag.stages.report`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/report.py`

Stage: Build ingestion report (taxonomy/graph/shadow/export stats).

### Function `build_ingestion_report`

```python
build_ingestion_report(*, config: RagIngestionConfig, types: list[str] | None = None) -> Path
```

Build a single JSON report summarizing ingestion artifacts.

## `contextunity.brain.ingestion.rag.stages.store`

Path: `services/brain/src/contextunity/brain/ingestion/rag/stages/store.py`

Persistence helpers for staged ingestion artifacts (JSONL).

### Function `read_raw_data_jsonl`

```python
read_raw_data_jsonl(path: Path) -> list[RawData]
```

Read raw data jsonl.

### Function `read_shadow_records_jsonl`

```python
read_shadow_records_jsonl(path: Path) -> list[ShadowRecord]
```

Read shadow records jsonl.

### Function `write_raw_data_jsonl`

```python
write_raw_data_jsonl(items: list[RawData], path: Path, *, overwrite: bool = True) -> int
```

Write raw data jsonl.

### Function `write_shadow_records_jsonl`

```python
write_shadow_records_jsonl(records: list[ShadowRecord], path: Path, *, overwrite: bool = True) -> int
```

Write shadow records jsonl.

## `contextunity.brain.ingestion.rag.upload_providers`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/__init__.py`

Upload providers for ingestion pipeline.

### Function `get_provider`

```python
get_provider(config: RagIngestionConfig) -> UploadProvider
```

Get upload provider instance based on config.

## `contextunity.brain.ingestion.rag.upload_providers.base`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/base.py`

Abstract base class for upload providers.

### Class `UploadProvider`

```python
class UploadProvider
```

Abstract base class for upload providers.

### Class `UploadResult`

```python
class UploadResult
```

Result of an upload operation.

## `contextunity.brain.ingestion.rag.upload_providers.base.UploadProvider`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/base.py`

### Function `get_config_summary`

```python
get_config_summary() -> dict[str, str]
```

Get summary of current configuration for logging.

### Function `upload_and_index`

```python
upload_and_index(local_path: Path, *, wait: bool = False) -> UploadResult
```

Upload file and trigger indexing.

## `contextunity.brain.ingestion.rag.upload_providers.gcloud`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/gcloud.py`

Google Cloud upload provider: GCS + Vertex AI Search.

### Class `GCloudUploadProvider`

```python
class GCloudUploadProvider
```

Upload provider for Google Cloud (GCS + Vertex AI Search).

## `contextunity.brain.ingestion.rag.upload_providers.gcloud.GCloudUploadProvider`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/gcloud.py`

### Function `get_config_summary`

```python
get_config_summary() -> dict[str, str]
```

Get summary of current configuration for logging.

### Function `upload_and_index`

```python
upload_and_index(local_path: Path, *, wait: bool = False) -> UploadResult
```

Upload JSONL to GCS and trigger Vertex AI Search import.

## `contextunity.brain.ingestion.rag.upload_providers.postgres`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/postgres.py`

Postgres upload provider: load JSONL into pgvector store.

### Class `PostgresUploadProvider`

```python
class PostgresUploadProvider
```

Represent and manage Postgres Upload Provider logic within the system.

## `contextunity.brain.ingestion.rag.upload_providers.postgres.PostgresUploadProvider`

Path: `services/brain/src/contextunity/brain/ingestion/rag/upload_providers/postgres.py`

### Function `get_config_summary`

```python
get_config_summary() -> dict[str, str]
```

Retrieve the config summary information.

### Function `upload_and_index`

```python
upload_and_index(local_path: Path, *, wait: bool = False) -> UploadResult
```

Upload and index.

## `contextunity.brain.ingestion.rag.utils`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/__init__.py`

Ingestion utility modules.

## `contextunity.brain.ingestion.rag.utils.keywords`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/keywords.py`

Keyword taxonomy utilities.

### Function `get_taxonomy_keywords`

```python
get_taxonomy_keywords(taxonomy: JsonDict | None) -> list[str]
```

Retrieve the taxonomy keywords information.

### Function `load_keyword_taxonomy`

```python
load_keyword_taxonomy(path: Path | None = None) -> JsonDict | None
```

Load keyword taxonomy.

## `contextunity.brain.ingestion.rag.utils.llm`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/llm.py`

LLM utilities for ingestion (no env access, no side effects).

### Function `llm_generate`

```python
llm_generate(*, core_cfg: BrainConfig, prompt: str, model: str, max_tokens: int = 16384, temperature: float = 0.1, max_retries: int = 5, parse_json: bool = True) -> dict[str, object] | list[object] | str
```

Generate using a chat model (synchronous wrapper).

### Function `llm_generate_async`

```python
llm_generate_async(*, core_cfg: BrainConfig, prompt: str, model: str, max_tokens: int = 16384, temperature: float = 0.1, max_retries: int = 5, parse_json: bool = True) -> dict[str, object] | list[object] | str
```

Async version of llm_generate(). Safe to call from within an event loop.

## `contextunity.brain.ingestion.rag.utils.records`

Path: `services/brain/src/contextunity/brain/ingestion/rag/utils/records.py`

Record creation and JSONL utilities.

### Class `VertexImportContent`

```python
class VertexImportContent
```

Represent and manage Vertex Import Content logic within the system.

### Class `VertexImportRecord`

```python
class VertexImportRecord
```

Represent and manage Vertex Import Record logic within the system.

### Function `create_record`

```python
create_record(record_id: str, content: str, source_type: str, title: str, metadata: JsonValue = {}) -> VertexImportRecord
```

Create a JSONL record for Vertex AI Search.

### Function `format_timestamp`

```python
format_timestamp(seconds: float) -> str
```

Format timestamp.

### Function `generate_id`

```python
generate_id(parts: str = ()) -> str
```

Generate a stable MD5 hash ID from string parts.

### Function `slugify`

```python
slugify(value: str, max_length: int = 50) -> str
```

Convert string to URL-safe slug.

### Function `write_jsonl`

```python
write_jsonl(records: Iterable[VertexImportRecord], destination: Path) -> int
```

Write jsonl.

## `contextunity.brain.journal`

Path: `services/brain/src/contextunity/brain/journal.py`

Module providing Module docstring is missing capabilities.

### Class `Journal`

```python
class Journal
```

Persistent storage for agent reflections using DuckDB.

### Class `ReflectionEntry`

```python
class ReflectionEntry
```

Data model for a single unit of agent reflection.

## `contextunity.brain.journal.Journal`

Path: `services/brain/src/contextunity/brain/journal.py`

### Function `add_entry`

```python
add_entry(entry: ReflectionEntry) -> None
```

Record a new reflection entry.

### Function `get_reflections`

```python
get_reflections(agent_id: str, limit: int = 5) -> list[ReflectionEntry]
```

Retrieve recent reflections for a specific agent.

## `contextunity.brain.payloads`

Path: `services/brain/src/contextunity/brain/payloads.py`

Pydantic payload models for Brain gRPC operations.

### Class `AddEpisodePayload`

```python
class AddEpisodePayload
```

Payload for AddEpisode RPC.

### Class `AdminGetAnalyticsSummaryPayload`

```python
class AdminGetAnalyticsSummaryPayload
```

Payload for AdminGetAnalyticsSummary admin RPC.

### Class `AdminGetCellsPayload`

```python
class AdminGetCellsPayload
```

Payload for AdminGetCells admin RPC.

### Class `AdminGetFilterOptionsPayload`

```python
class AdminGetFilterOptionsPayload
```

Payload for AdminGetFilterOptions admin RPC.

### Class `AdminGetMemoryLayerStatsPayload`

```python
class AdminGetMemoryLayerStatsPayload
```

Payload for AdminGetMemoryLayerStats admin RPC.

### Class `AdminGetRelatedEpisodesPayload`

```python
class AdminGetRelatedEpisodesPayload
```

Payload for AdminGetRelatedEpisodes admin RPC.

### Class `AdminGetSessionTracesPayload`

```python
class AdminGetSessionTracesPayload
```

Payload for AdminGetSessionTraces admin RPC.

### Class `AdminGetSystemAnalyticsPayload`

```python
class AdminGetSystemAnalyticsPayload
```

Payload for AdminGetSystemAnalytics admin RPC.

### Class `AdminGetTraceDetailsPayload`

```python
class AdminGetTraceDetailsPayload
```

Payload for AdminGetTraceDetails admin RPC.

### Class `AdminSearchEpisodesPayload`

```python
class AdminSearchEpisodesPayload
```

Payload for AdminSearchEpisodes admin RPC.

### Class `AdminSearchTracesPayload`

```python
class AdminSearchTracesPayload
```

Payload for AdminSearchTraces admin RPC.

### Class `CreateKGRelationPayload`

```python
class CreateKGRelationPayload
```

Payload for CreateKGRelation RPC.

### Class `GetCellPayload`

```python
class GetCellPayload
```

Payload for GetCell RPC.

### Class `GetEpisodeStatsPayload`

```python
class GetEpisodeStatsPayload
```

Payload for GetEpisodeStats RPC.

### Class `GetPendingPayload`

```python
class GetPendingPayload
```

Payload for GetPendingVerifications RPC.

### Class `GetRecentEpisodesPayload`

```python
class GetRecentEpisodesPayload
```

Payload for GetRecentEpisodes RPC.

### Class `GetTaxonomyPayload`

```python
class GetTaxonomyPayload
```

Payload for GetTaxonomy RPC.

### Class `GetTracesPayload`

```python
class GetTracesPayload
```

Payload for GetTraces RPC.

### Class `GraphSearchPayload`

```python
class GraphSearchPayload
```

Payload for GraphSearch RPC.

### Class `ListTenantsPayload`

```python
class ListTenantsPayload
```

Payload for ListTenants admin RPC.

### Class `LogTracePayload`

```python
class LogTracePayload
```

Payload for LogTrace RPC.

### Class `MatchDuckDBPayload`

```python
class MatchDuckDBPayload
```

Payload for MatchDuckDB RPC (presigned Parquet URLs).

### Class `QueryCellsPayload`

```python
class QueryCellsPayload
```

Payload for QueryCells RPC.

### Class `QueryMemoryPayload`

```python
class QueryMemoryPayload
```

Payload for QueryMemory RPC.

### Class `QuerySynapsesPayload`

```python
class QuerySynapsesPayload
```

Payload for QuerySynapses RPC — canonical BrainSynapse query contract.

### Class `ReadBlackboardPayload`

```python
class ReadBlackboardPayload
```

Payload for ReadBlackboard RPC.

### Class `RecordSynapsePayload`

```python
class RecordSynapsePayload
```

Payload for RecordSynapse RPC — canonical BrainSynapse write contract.

### Class `RetentionCleanupPayload`

```python
class RetentionCleanupPayload
```

Payload for RetentionCleanup RPC.

### Class `SearchPayload`

```python
class SearchPayload
```

Payload for Search RPC.

### Class `SubmitVerificationPayload`

```python
class SubmitVerificationPayload
```

Payload for SubmitVerification RPC.

_Module has 5 more public symbols; see JSON index for the complete list._

## `contextunity.brain.reward_constants`

Path: `services/brain/src/contextunity/brain/reward_constants.py`

Reward constants for Experience Memory Q-value updates.

### Function `apply_delta`

```python
apply_delta(q_old: float, delta: float) -> float
```

Apply a reward/penalty delta with learning rate, clamped to [0, 1].

### Function `clamp_q`

```python
clamp_q(value: float) -> float
```

Clamp Q-value to valid [0.0, 1.0] range.

### Function `q_composite`

```python
q_composite(q_action: float, q_hypothesis: float, q_relevance: float) -> float
```

Canonical BrainSynapse composite-Q formula.

## `contextunity.brain.reward_policy`

Path: `services/brain/src/contextunity/brain/reward_policy.py`

Reward-signal application policy for BrainSynapse Q-values.

### Function `apply_node_execution_reward`

```python
apply_node_execution_reward(*, node_role: str, current_q: dict[str, float], success: bool, include_terminal_relevance: bool = False) -> dict[str, float]
```

Compute the new absolute Q-value(s) for a ``node_execution`` reward.

### Function `apply_pipeline_outcome_reward`

```python
apply_pipeline_outcome_reward(*, current_q: dict[str, float], success: bool, include_relevance: bool = False) -> dict[str, float]
```

Compute the new absolute Q-value(s) for a ``pipeline_outcome`` reward.

### Function `apply_session_outcome_reward`

```python
apply_session_outcome_reward(*, node_role: str, current_q: dict[str, float], success: bool, distance_from_terminal: int = 0, include_terminal_relevance: bool = False) -> dict[str, float]
```

Compute the new absolute Q-value(s) for a ``session_outcome`` reward.

### Function `explicit_review_absolute_q`

```python
explicit_review_absolute_q(verdict: Literal['verified', 'rejected']) -> float
```

Reward source 3: explicit human/admin review.

### Function `is_already_processed`

```python
is_already_processed(metadata: JsonDict, idempotency_key: str | None) -> bool
```

Whether this review_id/event_id was already applied to this Synapse.

### Function `is_trainable_tenant`

```python
is_trainable_tenant(tenant_id: str) -> bool
```

Whether Synapses under this tenant may feed automatic reward updates.

### Function `mark_processed`

```python
mark_processed(metadata: JsonDict, idempotency_key: str | None) -> JsonDict
```

Return a copy of ``metadata`` with ``idempotency_key`` recorded as applied.

### Function `node_execution_delta`

```python
node_execution_delta(*, success: bool) -> float
```

Reward source 1: per-node execution outcome.

### Function `pipeline_outcome_delta`

```python
pipeline_outcome_delta(*, success: bool) -> float
```

Reward source 4: full-trajectory outcome (terminal node only).

### Function `q_targets_for_role`

```python
q_targets_for_role(node_role: str, *, include_terminal_relevance: bool = False) -> tuple[str, ...]
```

Which Q dimension(s) an automatic reward update may touch for this role.

### Function `session_outcome_delta`

```python
session_outcome_delta(*, node_role: str, success: bool, distance_from_terminal: int = 0) -> float
```

Reward source 2: session-level outcome, positionally discounted.

## `contextunity.brain.service`

Path: `services/brain/src/contextunity/brain/service/__init__.py`

contextunity.brain gRPC Service - ContextUnit Protocol.

## `contextunity.brain.service.brain_service`

Path: `services/brain/src/contextunity/brain/service/brain_service.py`

BrainService - unified gRPC service using ContextUnit protocol.

### Class `BrainService`

```python
class BrainService
```

Unified implementation of the Brain gRPC service using ContextUnit.

## `contextunity.brain.service.embedders`

Path: `services/brain/src/contextunity/brain/service/embedders.py`

Embedder classes for vector embeddings.

### Class `ApiEmbedder`

```python
class ApiEmbedder
```

API-based embeddings (OpenAI, Local Ollama/vLLM) with Redis + in-memory cache.

### Class `EmbeddingCache`

```python
class EmbeddingCache
```

Two-tier embedding cache: Redis (primary) → in-memory (fallback).

### Class `LocalEmbedder`

```python
class LocalEmbedder
```

Local embeddings using SentenceTransformers.

### Function `get_embedder`

```python
get_embedder(config: BrainConfig | None = None) -> ApiEmbedder | LocalEmbedder
```

### Function `get_embedding_cache`

```python
get_embedding_cache(redis_url: str | None = None) -> EmbeddingCache
```

## `contextunity.brain.service.embedders.ApiEmbedder`

Path: `services/brain/src/contextunity/brain/service/embedders.py`

### Function `embed`

```python
embed(text: str) -> list[float]
```

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

### Function `get_instance`

```python
get_instance(cls) -> ApiEmbedder
```

## `contextunity.brain.service.embedders.EmbeddingCache`

Path: `services/brain/src/contextunity/brain/service/embedders.py`

### Function `get`

```python
get(model: str, text: str) -> list[float] | None
```

### Function `make_key`

```python
make_key(model: str, text: str) -> str
```

### Function `put`

```python
put(model: str, text: str, embedding: list[float]) -> None
```

## `contextunity.brain.service.embedders.LocalEmbedder`

Path: `services/brain/src/contextunity/brain/service/embedders.py`

### Function `embed`

```python
embed(text: str) -> list[float]
```

### Function `embed_async`

```python
embed_async(text: str) -> list[float]
```

### Function `get_instance`

```python
get_instance(cls) -> LocalEmbedder
```

## `contextunity.brain.service.handler_base`

Path: `services/brain/src/contextunity/brain/service/handler_base.py`

Typed attributes shared by Brain gRPC handler mixins.

### Class `BrainHandlerBase`

```python
class BrainHandlerBase
```

Initialized via ``super().__init__`` from ``BrainService`` (last mixin before servicer).

## `contextunity.brain.service.handlers`

Path: `services/brain/src/contextunity/brain/service/handlers/__init__.py`

Service handlers - modular mixins for gRPC methods.

## `contextunity.brain.service.handlers.admin`

Path: `services/brain/src/contextunity/brain/service/handlers/admin.py`

Admin handler mixin — cross-tenant observability RPCs (WS-8).

### Class `AdminHandlersMixin`

```python
class AdminHandlersMixin
```

Mixin for Brain Admin cross-tenant observability RPCs (WS-8).

## `contextunity.brain.service.handlers.admin.AdminHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/admin.py`

### Function `AdminGetAnalyticsSummary`

```python
AdminGetAnalyticsSummary(request, context)
```

Rich analytics summary with per-hour breakdown, token costs, tool usage.

### Function `AdminGetCells`

```python
AdminGetCells(request, context)
```

List cells with optional tenant/kind filter (cross-tenant).

### Function `AdminGetFilterOptions`

```python
AdminGetFilterOptions(request, context)
```

Distinct filter values from event_journal for admin UI dropdowns.

### Function `AdminGetMemoryLayerStats`

```python
AdminGetMemoryLayerStats(request, context)
```

Cross-tenant memory layer stats.

### Function `AdminGetRelatedEpisodes`

```python
AdminGetRelatedEpisodes(request, context)
```

Fetch episodic_events related to a trace by trace_id (cross-tenant).

### Function `AdminGetSessionTraces`

```python
AdminGetSessionTraces(request, context)
```

Fetch all traces for a given session_id (cross-tenant, admin-only).

### Function `AdminGetSystemAnalytics`

```python
AdminGetSystemAnalytics(request, context)
```

Cross-tenant system analytics aggregates.

### Function `AdminGetTraceDetails`

```python
AdminGetTraceDetails(request, context)
```

Get full trace details by trace_id (cross-tenant, admin-only).

### Function `AdminSearchEpisodes`

```python
AdminSearchEpisodes(request, context)
```

Cross-tenant episodic event search with pagination.

### Function `AdminSearchTraces`

```python
AdminSearchTraces(request, context)
```

Cross-tenant trace search.

### Function `ListTenants`

```python
ListTenants(request, context)
```

List tenants the caller may administer.

## `contextunity.brain.service.handlers.blackboard`

Path: `services/brain/src/contextunity/brain/service/handlers/blackboard.py`

Blackboard handlers — Flat Memory Phase A.

### Class `BlackboardHandlersMixin`

```python
class BlackboardHandlersMixin
```

Mixin for blackboard read/write handlers.

## `contextunity.brain.service.handlers.blackboard.BlackboardHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/blackboard.py`

### Function `ReadBlackboard`

```python
ReadBlackboard(request, context)
```

Read blackboard records by UUID(s) — strictly batched.

### Function `WriteBlackboard`

```python
WriteBlackboard(request, context)
```

Write data to the blackboard, return UUID reference.

## `contextunity.brain.service.handlers.commerce`

Path: `services/brain/src/contextunity/brain/service/handlers/commerce.py`

Commerce handlers - products, enrichment, verifications.

### Class `CommerceHandlersMixin`

```python
class CommerceHandlersMixin
```

Mixin for Commerce/Gardener operations on BrainService.

## `contextunity.brain.service.handlers.commerce.CommerceHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/commerce.py`

### Function `GetPendingVerifications`

```python
GetPendingVerifications(request, context) -> AsyncIterator
```

Stream items for manual review (Gardener).

### Function `MatchDuckDB`

```python
MatchDuckDB(request, context)
```

Execute high-speed DuckDB string/fuzzy matching on Parquet files fetched from S3.

### Function `SubmitVerification`

```python
SubmitVerification(request, context)
```

Write enrichment results from Gardener.

## `contextunity.brain.service.handlers.knowledge`

Path: `services/brain/src/contextunity/brain/service/handlers/knowledge.py`

Knowledge handlers - search, upsert, KG operations.

### Class `KnowledgeHandlersMixin`

```python
class KnowledgeHandlersMixin
```

Mixin for core knowledge gRPC handlers.

## `contextunity.brain.service.handlers.knowledge.KnowledgeHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/knowledge.py`

### Function `CreateKGRelation`

```python
CreateKGRelation(request, context)
```

Create Knowledge Graph relation.

### Function `GetCell`

```python
GetCell(request, context)
```

Get single BrainCell by ID.

### Function `GraphSearch`

```python
GraphSearch(request, context)
```

Graph traversal search.

### Function `QueryCells`

```python
QueryCells(request, context) -> AsyncIterator
```

Query canonical BrainCells.

### Function `QueryMemory`

```python
QueryMemory(request, context) -> AsyncIterator
```

Hybrid search for relevant knowledge (legacy, use Search).

### Function `Search`

```python
Search(request, context) -> AsyncIterator
```

Semantic/Hybrid search.

### Function `Upsert`

```python
Upsert(request, context)
```

Generic content upsert.

### Function `UpsertCell`

```python
UpsertCell(request, context)
```

Upsert canonical BrainCell using cells storage with content_hash idempotency.

## `contextunity.brain.service.handlers.memory`

Path: `services/brain/src/contextunity/brain/service/handlers/memory.py`

Memory handlers - episodes and facts.

### Class `MemoryHandlersMixin`

```python
class MemoryHandlersMixin
```

Mixin for episodic and entity memory handlers.

## `contextunity.brain.service.handlers.memory.MemoryHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/memory.py`

### Function `AddEpisode`

```python
AddEpisode(request, context)
```

Persist a conversation turn into Episodic memory.

### Function `GetEpisodeStats`

```python
GetEpisodeStats(request, context)
```

Get episode count and date range for a tenant.

### Function `GetRecentEpisodes`

```python
GetRecentEpisodes(request, context) -> AsyncIterator
```

Get recent episodes for a user.

### Function `RetentionCleanup`

```python
RetentionCleanup(request, context)
```

Delete old episodic events (for retention policy).

## `contextunity.brain.service.handlers.synapses`

Path: `services/brain/src/contextunity/brain/service/handlers/synapses.py`

BrainSynapse handlers — Flat Memory Phase B.

### Class `SynapseHandlersMixin`

```python
class SynapseHandlersMixin
```

Mixin for BrainSynapse RPC handlers.

## `contextunity.brain.service.handlers.synapses.SynapseHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/synapses.py`

### Function `QuerySynapses`

```python
QuerySynapses(request, context) -> AsyncIterator
```

Query BrainSynapses, ranked by q_composite and bounded by limit.

### Function `RecordSynapse`

```python
RecordSynapse(request, context)
```

Record one BrainSynapse learning trace.

### Function `UpdateSynapseQ`

```python
UpdateSynapseQ(request, context)
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.brain.service.handlers.taxonomy`

Path: `services/brain/src/contextunity/brain/service/handlers/taxonomy.py`

Taxonomy handlers - upsert and get taxonomy.

### Class `TaxonomyHandlersMixin`

```python
class TaxonomyHandlersMixin
```

Mixin for taxonomy operations.

## `contextunity.brain.service.handlers.taxonomy.TaxonomyHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/taxonomy.py`

### Function `GetTaxonomy`

```python
GetTaxonomy(request, context) -> AsyncIterator
```

Export taxonomy from DB.

### Function `UpsertTaxonomy`

```python
UpsertTaxonomy(request, context)
```

Sync YAML-to-DB or UI-to-DB taxonomy entries.

## `contextunity.brain.service.handlers.traces`

Path: `services/brain/src/contextunity/brain/service/handlers/traces.py`

Trace handlers - agent execution traces.

### Class `TraceHandlersMixin`

```python
class TraceHandlersMixin
```

Mixin for agent trace handlers.

## `contextunity.brain.service.handlers.traces.TraceHandlersMixin`

Path: `services/brain/src/contextunity/brain/service/handlers/traces.py`

### Function `GetTraces`

```python
GetTraces(request, context) -> AsyncIterator
```

Get agent traces with optional filters.

### Function `LogTrace`

```python
LogTrace(request, context)
```

Log an agent execution trace.

## `contextunity.brain.service.helpers`

Path: `services/brain/src/contextunity/brain/service/helpers.py`

Helper functions for gRPC service.

### Function `extract_token_from_context`

```python
extract_token_from_context(_context: object | None = None) -> ContextToken | None
```

Extract token from context.

### Function `resolve_tenant_id`

```python
resolve_tenant_id(token: ContextToken | None, payload_tenant_id: str | None = None) -> str
```

Derive the canonical tenant_id for this RPC.

### Function `validate_tenant_access`

```python
validate_tenant_access(token: ContextToken | None, tenant_id: str, _context) -> None
```

Validate the token grants access to the specified tenant.

### Function `validate_token_for_read`

```python
validate_token_for_read(_unit: ContextUnit, token: ContextToken | None, _context, *, required_permission: str | None = None) -> None
```

Validate ContextToken for read operations.

### Function `validate_token_for_write`

```python
validate_token_for_write(_unit: ContextUnit, token: ContextToken | None, _context, *, required_permission: str | None = None) -> None
```

Validate ContextToken for write operations.

### Function `validate_user_access`

```python
validate_user_access(token: ContextToken | None, user_id: str | None, _context) -> None
```

Validate the token grants access to the specified user_id.

## `contextunity.brain.service.interceptors`

Path: `services/brain/src/contextunity/brain/service/interceptors.py`

gRPC interceptor for domain-specific permission enforcement.

### Class `BrainPermissionInterceptor`

```python
class BrainPermissionInterceptor
```

Brain-specific permission interceptor.

## `contextunity.brain.service.local`

Path: `services/brain/src/contextunity/brain/service/local.py`

Local factory for ContextBrain gracefully degraded execution.

### Class `LocalBrainServer`

```python
class LocalBrainServer
```

gRPC server wrapper with local Blackboard maintenance lifecycle.

### Function `create_local_brain`

```python
create_local_brain() -> LocalBrainServer
```

Create a gracefully degraded local Brain service.

## `contextunity.brain.service.local.LocalBrainServer`

Path: `services/brain/src/contextunity/brain/service/local.py`

### Function `start`

```python
start() -> None
```

### Function `stop`

```python
stop(grace: float | None = None) -> None
```

### Function `wait_for_termination`

```python
wait_for_termination(timeout: float | None = None) -> bool
```

## `contextunity.brain.service.nlp`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

NLP enrichment pipeline for document ingestion.

### Class `EnrichmentResult`

```python
class EnrichmentResult
```

Combined result of NLP enrichment.

### Class `Entity`

```python
class Entity
```

A named entity extracted from text.

### Class `EntityExtractor`

```python
class EntityExtractor
```

Named Entity Recognition using spaCy.

### Class `NLPEnricher`

```python
class NLPEnricher
```

Combined NLP enrichment: NER + topic extraction + zero-shot classification.

### Class `TopicExtractor`

```python
class TopicExtractor
```

Keyword/topic extraction using KeyBERT.

### Class `ZeroShotClassifier`

```python
class ZeroShotClassifier
```

Classify documents against predefined labels using embedding similarity.

## `contextunity.brain.service.nlp.EnrichmentResult`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `to_metadata`

```python
to_metadata() -> dict[str, object]
```

Convert to flat metadata dict for storage.

## `contextunity.brain.service.nlp.EntityExtractor`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `extract`

```python
extract(text: str, max_length: int = 100000) -> list[Entity]
```

Extract named entities from text.

## `contextunity.brain.service.nlp.NLPEnricher`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `enrich`

```python
enrich(text: str, top_n_topics: int = 5, classify: bool = True) -> EnrichmentResult
```

Run full NLP enrichment on text.

### Function `get_instance`

```python
get_instance(cls, language: str = 'en') -> NLPEnricher
```

Retrieve the instance information.

## `contextunity.brain.service.nlp.TopicExtractor`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `extract`

```python
extract(text: str, top_n: int = 5, ngram_range: tuple[int, int] = {'cls': 'ExprTuple', 'elements': ['1', '2'], 'implicit': False}, diversity: float = 0.5) -> list[str]
```

Extract topics/keywords from text.

## `contextunity.brain.service.nlp.ZeroShotClassifier`

Path: `services/brain/src/contextunity/brain/service/nlp.py`

### Function `classify`

```python
classify(text: str, top_n: int = 3, threshold: float = 0.2) -> list[tuple[str, float]]
```

Classify text against predefined labels.

## `contextunity.brain.service.server`

Path: `services/brain/src/contextunity/brain/service/server.py`

Server entry point for gRPC service.

### Function `serve`

```python
serve()
```

Start the gRPC server.

## `contextunity.brain.storage`

Path: `services/brain/src/contextunity/brain/storage/__init__.py`

Unified Storage Layer for contextunity.brain.

## `contextunity.brain.storage.admin_factory`

Path: `services/brain/src/contextunity/brain/storage/admin_factory.py`

Factory for backend-specific admin query implementations.

### Function `create_admin_ops`

```python
create_admin_ops(storage: object) -> AdminQueryProtocol
```

Return the admin query backend matching ``storage``.

## `contextunity.brain.storage.contracts`

Path: `services/brain/src/contextunity/brain/storage/contracts.py`

Canonical storage protocol for Brain backends.

### Class `AdminQueryProtocol`

```python
class AdminQueryProtocol
```

Cross-tenant admin observability queries (Brain Admin RPC backing store).

### Class `BrainStorageProtocol`

```python
class BrainStorageProtocol
```

Minimum storage interface consumed by Brain gRPC handlers.

## `contextunity.brain.storage.contracts.AdminQueryProtocol`

Path: `services/brain/src/contextunity/brain/storage/contracts.py`

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None, kind: str | None, limit: int) -> list[JsonDict]
```

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None) -> JsonDict
```

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(*, tenant_id: str | None) -> JsonDict
```

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

### Function `get_session_traces`

```python
get_session_traces(*, session_id: str, tenant_id: str | None) -> list[JsonDict]
```

### Function `get_system_analytics`

```python
get_system_analytics(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

### Function `get_trace_tenant`

```python
get_trace_tenant(trace_id: str) -> str | None
```

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10) -> list[JsonDict]
```

### Function `search_episodes`

```python
search_episodes(*, tenant_id: str | None, user_id: str | None, session_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `search_traces`

```python
search_traces(*, tenant_id: str | None, agent_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: str, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> JsonDict
```

## `contextunity.brain.storage.contracts.BrainStorageProtocol`

Path: `services/brain/src/contextunity/brain/storage/contracts.py`

### Function `add_episode`

```python
add_episode(*, id: str, user_id: str, content: str, tenant_id: str, embedding: list[float] | None = None, metadata: JsonDict | None = None, session_id: str | None = None) -> None
```

Store an episodic memory entry representing an interaction segment.

### Function `count_episodes`

```python
count_episodes(*, tenant_id: str) -> JsonDict
```

Count the total number of stored episodes within a tenant.

### Function `decay_synapses`

```python
decay_synapses(*, tenant_id: str, factor: float = 0.99) -> int
```

Phase 3/5-ready Q-decay hook — not implemented before Dream Cycle lands.

### Function `delete_old_episodes`

```python
delete_old_episodes(*, tenant_id: str, older_than_days: int = 30, episode_ids: list[str] | None = None) -> int
```

Purge/delete old episodic memories.

### Function `ensure_schema`

```python
ensure_schema(*, include_commerce: bool = False, vector_dim: int = 1536) -> None
```

Create or migration-verify the database tables and indices.

### Function `get_all_taxonomy`

```python
get_all_taxonomy(*, tenant_id: str, domain: str | None = None) -> list[JsonDict]
```

List all registered taxonomy categories.

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

Retrieve single BrainCell by ID. Pass user_id for user-level RLS.

### Function `get_old_episodes`

```python
get_old_episodes(*, tenant_id: str, older_than_days: int = 30, limit: int = 100) -> list[JsonDict]
```

Retrieve old episodes that are candidates for archival or cleanup.

### Function `get_recent_episodes`

```python
get_recent_episodes(*, user_id: str, tenant_id: str, limit: int = 5) -> list[JsonDict]
```

Retrieve recent episodic memory records sorted chronologically.

### Function `get_traces`

```python
get_traces(*, tenant_id: str, user_id: str | None = None, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[JsonDict]
```

Retrieve historical execution traces matching the specified filters.

### Function `graph_search`

```python
graph_search(*, tenant_id: str, user_id: str | None = None, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200) -> GraphTraversalResult
```

Perform a graph traversal query starting from specific root entity IDs.

### Function `hybrid_search`

```python
hybrid_search(_: object = {}, *, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, source_types: list[str] | None = None, user_id: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Execute a unified search combining vector similarity and keyword search.

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[JsonDict] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an execution trace for observability, audit, or billing.

### Function `prune_expired_blackboard`

```python
prune_expired_blackboard(*, tenant_id: str | None = None) -> int
```

Remove blackboard entries whose TTL has passed.

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, user_id: str | None = None) -> list[JsonDict]
```

Query BrainCells with optional filters.

### Function `query_synapses`

```python
query_synapses(*, tenant_id: str, action_type: str | None = None, agent_id: str | None = None, node_role: str | None = None, status: str | None = None, scope_path: str | None = None, min_q: float = 0.6, limit: int = 5) -> list[JsonDict]
```

Query BrainSynapses, ranked by ``q_composite`` and bounded by ``limit``.

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> list[JsonDict]
```

Retrieve blackboard records by their unique identifiers.

### Function `record_synapse`

```python
record_synapse(*, tenant_id: str, agent_id: str, action_type: str, action_data: JsonDict | None = None, action_data_ref: str | None = None, thought_trace_ref: str | None = None, content_hash: str | None = None, graph_name: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, node_name: str | None = None, node_role: str = 'worker', scope_path: str | None = None, context_summary: str | None = None, client_id: str | None = None, fault_class: str | None = None, status: str = 'active', q_action: float = 0.5, q_hypothesis: float = 0.5, q_relevance: float = 0.5, metadata: JsonDict | None = None) -> JsonDict
```

Record one BrainSynapse learning trace.

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AbstractAsyncContextManager[TenantConnection]
```

Return an async context manager yielding a pool connection with RLS tenant context.

### Function `update_synapse_q`

```python
update_synapse_q(*, tenant_id: str, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata_patch: JsonDict | None = None, idempotency_key: str | None = None) -> JsonDict | None
```

Update Q-values/fault/status on one tenant-owned Synapse.

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: str, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> JsonDict
```

Upsert a canonical BrainCell (idempotent on content_hash when supplied).

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Insert or update entity nodes and relations in the Knowledge Graph.

### Function `upsert_taxonomy`

```python
upsert_taxonomy(*, tenant_id: str, domain: str, name: str, path: str, keywords: list[str], metadata: JsonDict | None = None) -> None
```

Insert or update a taxonomy node in the hierarchical taxonomy tree.

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: JsonDict, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> JsonDict
```

Write a new entry or update an existing scoped entry in the blackboard.

## `contextunity.brain.storage.duckdb_store`

Path: `services/brain/src/contextunity/brain/storage/duckdb_store.py`

Module providing Module docstring is missing capabilities.

### Class `DuckDBStore`

```python
class DuckDBStore
```

Analytical storage using DuckDB.

## `contextunity.brain.storage.duckdb_store.DuckDBStore`

Path: `services/brain/src/contextunity/brain/storage/duckdb_store.py`

### Function `close`

```python
close() -> None
```

Close.

### Function `import_parquet`

```python
import_parquet(table_name: str, file_path: str)
```

Import Parquet files for analysis.

### Function `query`

```python
query(sql: str) -> list[JsonDict]
```

Execute analytical query.

## `contextunity.brain.storage.gcs`

Path: `services/brain/src/contextunity/brain/storage/gcs.py`

GCS provider (storage sink) - placeholder.

### Class `GCSProvider`

```python
class GCSProvider
```

Represent and manage G C S Provider logic within the system.

## `contextunity.brain.storage.gcs.GCSProvider`

Path: `services/brain/src/contextunity/brain/storage/gcs.py`

### Function `sink`

```python
sink(envelope: ContextUnit, *, token: ContextToken) -> None
```

Sink.

### Function `write`

```python
write(data: ContextUnit, *, token: ContextToken) -> None
```

Write.

## `contextunity.brain.storage.portable`

Path: `services/brain/src/contextunity/brain/storage/portable/__init__.py`

Portable Archive v2 — public API.

## `contextunity.brain.storage.portable.importer`

Path: `services/brain/src/contextunity/brain/storage/portable/importer.py`

Portable Archive v2 — Importer.

### Class `ImportReport`

```python
class ImportReport
```

### Class `ImportResult`

```python
class ImportResult
```

Accumulates import results and errors.

### Function `import_portable_archive`

```python
import_portable_archive(store: BrainStorageProtocol, archive_path: Path, *, tenant_map: dict[str, str] | None = None, dry_run: bool = True) -> ImportReport
```

Import a portable archive into a target store.

## `contextunity.brain.storage.portable.importer.ImportResult`

Path: `services/brain/src/contextunity/brain/storage/portable/importer.py`

### Function `fail`

```python
fail(rtype: str, rec_id: str, err: Exception) -> None
```

### Function `inc`

```python
inc(rtype: str) -> None
```

## `contextunity.brain.storage.portable.models`

Path: `services/brain/src/contextunity/brain/storage/portable/models.py`

Pydantic models for Portable Archive v1 records.

### Class `BlackboardRecord`

```python
class BlackboardRecord
```

Represent and manage Blackboard Record logic within the system.

### Class `CellEdgeRecord`

```python
class CellEdgeRecord
```

Represent and manage CellEdge Record logic within the system.

### Class `CellRecord`

```python
class CellRecord
```

Represent and manage BrainCell Record logic within the system.

### Class `EmbeddingRecord`

```python
class EmbeddingRecord
```

Represent and manage Embedding Record logic within the system.

### Class `EpisodeRecord`

```python
class EpisodeRecord
```

Represent and manage Episode Record logic within the system.

### Class `PortableManifest`

```python
class PortableManifest
```

Archive manifest — validated before any import.

### Class `SynapseRecord`

```python
class SynapseRecord
```

Represent and manage BrainSynapse archive records.

### Class `TaxonomyRecord`

```python
class TaxonomyRecord
```

Represent and manage Taxonomy Record logic within the system.

### Class `TraceRecord`

```python
class TraceRecord
```

Represent and manage Trace Record logic within the system.

### Function `parse_record`

```python
parse_record(line: str) -> BaseModel
```

Parse a JSONL line into the appropriate record model.

## `contextunity.brain.storage.portable.reader`

Path: `services/brain/src/contextunity/brain/storage/portable/reader.py`

Portable Archive v1 — Reader and Validator.

### Class `BrainPortableArchiveReader`

```python
class BrainPortableArchiveReader
```

Reads and validates a portable archive.

## `contextunity.brain.storage.portable.reader.BrainPortableArchiveReader`

Path: `services/brain/src/contextunity/brain/storage/portable/reader.py`

### Function `iter_embeddings`

```python
iter_embeddings() -> dict[str, list[float]]
```

Load embeddings as ref → vector map.

### Function `iter_records`

```python
iter_records()
```

Yield parsed records from the archive.

### Function `validate`

```python
validate() -> list[str]
```

Dry-run validation. Returns list of errors (empty = valid).

## `contextunity.brain.storage.portable.sqlite_export`

Path: `services/brain/src/contextunity/brain/storage/portable/sqlite_export.py`

Shared SQLite portable export/import typing guards.

### Class `SqlitePortableExport`

```python
class SqlitePortableExport
```

SQLite store surface used for direct table export/import.

### Function `is_sqlite_export_store`

```python
is_sqlite_export_store(store: BrainStorageProtocol) -> TypeGuard[SqlitePortableExport]
```

## `contextunity.brain.storage.portable.sqlite_export.SqlitePortableExport`

Path: `services/brain/src/contextunity/brain/storage/portable/sqlite_export.py`

### Function `get_sqlite_connection`

```python
get_sqlite_connection()
```

### Function `has_sqlite_vec`

```python
has_sqlite_vec() -> bool
```

## `contextunity.brain.storage.portable.writer`

Path: `services/brain/src/contextunity/brain/storage/portable/writer.py`

Portable Archive v2 — Writer.

### Class `BrainPortableArchiveWriter`

```python
class BrainPortableArchiveWriter
```

Writes a portable archive from a storage backend.

## `contextunity.brain.storage.portable.writer.BrainPortableArchiveWriter`

Path: `services/brain/src/contextunity/brain/storage/portable/writer.py`

### Function `export`

```python
export(store: BrainStorageProtocol, tenant_ids: list[str]) -> PortableManifest
```

Export selected tenants from store to archive directory.

## `contextunity.brain.storage.postgres`

Path: `services/brain/src/contextunity/brain/storage/postgres/__init__.py`

PostgreSQL storage subpackage.

## `contextunity.brain.storage.postgres.kg_queries`

Path: `services/brain/src/contextunity/brain/storage/postgres/kg_queries.py`

Knowledge graph queries (Postgres).

### Function `fetch_kg_facts`

```python
fetch_kg_facts(*, conn: PgConnection, tenant_id: str, entrypoints: Iterable[str], allowed_relations: list[str] | None, max_depth: int, max_facts: int) -> list[tuple[str, str, str]]
```

Fetch kg facts.

### Function `graph_search`

```python
graph_search(*, conn: PgConnection, tenant_id: str, entrypoint_ids: list[str], allowed_relations: list[str] | None, max_hops: int, max_results: int = 200) -> GraphTraversalResult
```

Structural graph traversal returning nodes and edges.

## `contextunity.brain.storage.postgres.models`

Path: `services/brain/src/contextunity/brain/storage/postgres/models.py`

PostgreSQL storage models using Pydantic.

### Class `BrainStorageInterface`

```python
class BrainStorageInterface
```

Abstract interface for knowledge storage.

### Class `GraphEdge`

```python
class GraphEdge
```

An edge connecting nodes in the knowledge graph.

### Class `GraphNode`

```python
class GraphNode
```

A node in the knowledge graph.

### Class `GraphTraversalEdge`

```python
class GraphTraversalEdge
```

Edge projection returned by structural graph traversal.

### Class `GraphTraversalNode`

```python
class GraphTraversalNode
```

Node projection returned by structural graph traversal.

### Class `GraphTraversalResult`

```python
class GraphTraversalResult
```

Result of ``graph_search`` — nodes and traversed edges.

### Class `ScopePath`

```python
class ScopePath
```

Hierarchical memory scope using ltree-compatible path.

### Class `SearchResult`

```python
class SearchResult
```

Result from hybrid search.

## `contextunity.brain.storage.postgres.models.BrainStorageInterface`

Path: `services/brain/src/contextunity/brain/storage/postgres/models.py`

### Function `hybrid_search`

```python
hybrid_search(*, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, source_types: list[str] | None = None, user_id: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Perform hybrid (semantic + keyword) search over the vector storage.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Insert or update LangGraph graph definitions.

## `contextunity.brain.storage.postgres.provider`

Path: `services/brain/src/contextunity/brain/storage/postgres/provider.py`

Postgres provider (storage + retrieval).

### Class `PostgresProvider`

```python
class PostgresProvider
```

Represent and manage Postgres Provider logic within the system.

## `contextunity.brain.storage.postgres.provider.PostgresProvider`

Path: `services/brain/src/contextunity/brain/storage/postgres/provider.py`

### Function `read`

```python
read(query: str, *, limit: int = 5, filters: JsonDict | None = None, token: ContextToken) -> list[ContextUnit]
```

Read/search from Postgres knowledge store.

### Function `sink`

```python
sink(envelope: ContextUnit, *, token: ContextToken) -> None
```

Sink.

### Function `write`

```python
write(data: ContextUnit, *, token: ContextToken) -> None
```

Write.

## `contextunity.brain.storage.postgres.schema`

Path: `services/brain/src/contextunity/brain/storage/postgres/schema.py`

Postgres schema DDL for knowledge store (pgvector + ltree).

### Function `build_column_backfill_sql`

```python
build_column_backfill_sql() -> Sequence[str]
```

Return ALTER TABLE statements that add columns missing from existing tables.

### Function `build_extension_sql`

```python
build_extension_sql() -> Sequence[str]
```

Return CREATE EXTENSION statements (require superuser).

### Function `build_preflight_rename_sql`

```python
build_preflight_rename_sql() -> Sequence[str]
```

Return the breaking preflight rename statements.

### Function `build_rls_sql`

```python
build_rls_sql() -> Sequence[str]
```

Return RLS policy statements for tenant isolation.

### Function `build_schema_sql`

```python
build_schema_sql(*, vector_dim: int, include_commerce: bool = False) -> Sequence[str]
```

Build schema SQL statements.

## `contextunity.brain.storage.postgres.store`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/__init__.py`

PostgreSQL Knowledge Store module.

### Class `PostgresBrainStore`

```python
class PostgresBrainStore
```

PostgreSQL knowledge store with pgvector and ltree support.

## `contextunity.brain.storage.postgres.store.admin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/admin.py`

PostgreSQL admin observability queries for Brain Admin RPCs.

### Class `PostgresAdminOps`

```python
class PostgresAdminOps
```

Admin observability queries against the PostgreSQL Brain backend.

## `contextunity.brain.storage.postgres.store.admin.PostgresAdminOps`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/admin.py`

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None, kind: str | None, limit: int) -> list[JsonDict]
```

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None) -> JsonDict
```

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(*, tenant_id: str | None) -> JsonDict
```

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

### Function `get_session_traces`

```python
get_session_traces(*, session_id: str, tenant_id: str | None) -> list[JsonDict]
```

### Function `get_system_analytics`

```python
get_system_analytics(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

### Function `get_trace_tenant`

```python
get_trace_tenant(trace_id: str) -> str | None
```

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, user_id: str | None = None) -> list[JsonDict]
```

### Function `search_episodes`

```python
search_episodes(*, tenant_id: str | None, user_id: str | None, session_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `search_traces`

```python
search_traces(*, tenant_id: str | None, agent_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: str, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> JsonDict
```

## `contextunity.brain.storage.postgres.store.base`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/base.py`

Base class with connection pool management and schema isolation.

### Class `PostgresStoreBase`

```python
class PostgresStoreBase
```

Base PostgreSQL store with connection pool and schema isolation.

## `contextunity.brain.storage.postgres.store.base.PostgresStoreBase`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/base.py`

### Function `close`

```python
close() -> None
```

Close the connection pool.

### Function `ensure_schema`

```python
ensure_schema(*, include_commerce: bool = False, vector_dim: int = 768) -> None
```

Ensure database schema and tables exist.

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, user_id: str | None = None) -> list[JsonDict]
```

Query cells with filters (pg). Supports query_text via tsvector, metadata @> .

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AbstractAsyncContextManager[AsyncConnection[object]]
```

Async context manager: pool connection with RLS tenant context.

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: str, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> JsonDict
```

Upsert BrainCell with content_hash idempotency (pg).

## `contextunity.brain.storage.postgres.store.blackboard`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/blackboard.py`

Blackboard storage operations — Flat Memory Phase A.

### Class `BlackboardStoreMixin`

```python
class BlackboardStoreMixin
```

Mixin that adds blackboard CRUD operations to the PostgresStore.

## `contextunity.brain.storage.postgres.store.blackboard.BlackboardStoreMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/blackboard.py`

### Function `prune_expired_blackboard`

```python
prune_expired_blackboard(*, tenant_id: str | None = None) -> int
```

Delete blackboard records whose TTL has expired.

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> list[JsonDict]
```

Read blackboard records by UUIDs — strictly batched.

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: JsonDict, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> JsonDict
```

Write a blackboard record, return its UUID.

## `contextunity.brain.storage.postgres.store.episodes`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/episodes.py`

Episodic memory operations.

### Class `EpisodesMixin`

```python
class EpisodesMixin
```

Mixin for episodic memory operations.

## `contextunity.brain.storage.postgres.store.episodes.EpisodesMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/episodes.py`

### Function `add_episode`

```python
add_episode(*, id: str, user_id: str, content: str, tenant_id: str, embedding: list[float] | None = None, metadata: JsonDict | None = None, session_id: str | None = None) -> None
```

Add an episodic event.

### Function `count_episodes`

```python
count_episodes(*, tenant_id: str = 'default') -> JsonDict
```

Get episode count and date range for a tenant.

### Function `delete_old_episodes`

```python
delete_old_episodes(*, tenant_id: str = 'default', older_than_days: int = 30, episode_ids: list[str] | None = None) -> int
```

Delete episodes older than N days (or by explicit IDs).

### Function `get_old_episodes`

```python
get_old_episodes(*, tenant_id: str = 'default', older_than_days: int = 30, limit: int = 100) -> list[JsonDict]
```

Get episodes older than N days for distillation.

### Function `get_recent_episodes`

```python
get_recent_episodes(*, user_id: str, tenant_id: str, limit: int = 5) -> list[JsonDict]
```

Get recent episodes for a user.

## `contextunity.brain.storage.postgres.store.graph`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/graph.py`

Knowledge graph operations.

### Class `GraphMixin`

```python
class GraphMixin
```

Mixin for knowledge graph operations.

## `contextunity.brain.storage.postgres.store.graph.GraphMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/graph.py`

### Function `graph_search`

```python
graph_search(*, tenant_id: str, user_id: str | None = None, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200) -> GraphTraversalResult
```

Structural graph traversal.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Upsert knowledge graph nodes and edges.

## `contextunity.brain.storage.postgres.store.helpers`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/helpers.py`

Shared helpers for PostgreSQL storage.

### Function `execute`

```python
execute(conn: PgConnection, query: str, params: Mapping[str, object]) -> object
```

Execute query with params.

### Function `fetch_all`

```python
fetch_all(conn: PgConnection, query: str, params: Mapping[str, object]) -> list[JsonDict]
```

Execute query and fetch all rows as dicts.

### Function `set_tenant_context`

```python
set_tenant_context(conn: PgConnection, tenant_id: str | None, user_id: str | None = None) -> None
```

Set the RLS execution role and tenant context for the current transaction.

### Function `vec`

```python
vec(v: list[float]) -> str
```

Format vector for pgvector: [0.1,0.2,0.3]

## `contextunity.brain.storage.postgres.store.search`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/search.py`

Hybrid search operations.

### Class `SearchMixin`

```python
class SearchMixin
```

Mixin for hybrid vector + text search.

## `contextunity.brain.storage.postgres.store.search.SearchMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/search.py`

### Function `hybrid_search`

```python
hybrid_search(kwargs: object = {}, *, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, source_types: list[str] | None = None, user_id: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Hybrid vector + text search with configurable fusion.

## `contextunity.brain.storage.postgres.store.synapses`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/synapses.py`

BrainSynapse storage operations — Flat Memory learning-trace store (Postgres).

### Class `SynapsesMixin`

```python
class SynapsesMixin
```

Mixin that adds BrainSynapse CRUD operations to the PostgresStore.

## `contextunity.brain.storage.postgres.store.synapses.SynapsesMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/synapses.py`

### Function `decay_synapses`

```python
decay_synapses(*, tenant_id: str, factor: float = 0.99) -> int
```

Phase 3/5-ready Q-decay hook — raises while disabled (default).

### Function `query_synapses`

```python
query_synapses(*, tenant_id: str, action_type: str | None = None, agent_id: str | None = None, node_role: str | None = None, status: str | None = None, scope_path: str | None = None, min_q: float = 0.6, limit: int = 5) -> list[JsonDict]
```

Query Synapses ranked by ``q_composite DESC``, bounded by ``limit``.

### Function `record_synapse`

```python
record_synapse(*, tenant_id: str, agent_id: str, action_type: str, action_data: JsonDict | None = None, action_data_ref: str | None = None, thought_trace_ref: str | None = None, content_hash: str | None = None, graph_name: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, node_name: str | None = None, node_role: str = 'worker', scope_path: str | None = None, context_summary: str | None = None, client_id: str | None = None, fault_class: str | None = None, status: str = 'active', q_action: float = 0.5, q_hypothesis: float = 0.5, q_relevance: float = 0.5, metadata: JsonDict | None = None) -> JsonDict
```

Insert one BrainSynapse row; returns the generated id/Q-values/timestamp.

### Function `update_synapse_q`

```python
update_synapse_q(*, tenant_id: str, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata_patch: JsonDict | None = None, idempotency_key: str | None = None) -> JsonDict | None
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.brain.storage.postgres.store.taxonomy`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/taxonomy.py`

Taxonomy operations.

### Class `TaxonomyMixin`

```python
class TaxonomyMixin
```

Mixin for taxonomy operations.

## `contextunity.brain.storage.postgres.store.taxonomy.TaxonomyMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/taxonomy.py`

### Function `get_all_taxonomy`

```python
get_all_taxonomy(*, tenant_id: str, domain: str | None = None) -> list[JsonDict]
```

Get all taxonomy nodes.

### Function `upsert_taxonomy`

```python
upsert_taxonomy(*, tenant_id: str, domain: str, name: str, path: str, keywords: list[str], metadata: JsonDict | None = None) -> None
```

Upsert a taxonomy node.

## `contextunity.brain.storage.postgres.store.traces`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/traces.py`

Agent traces storage operations.

### Class `TracesMixin`

```python
class TracesMixin
```

Mixin for agent trace persistence and retrieval.

## `contextunity.brain.storage.postgres.store.traces.TracesMixin`

Path: `services/brain/src/contextunity/brain/storage/postgres/store/traces.py`

### Function `get_traces`

```python
get_traces(*, tenant_id: str, user_id: str | None = None, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[JsonDict]
```

Get agent traces with optional filters.

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[JsonDict] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an agent execution trace.

## `contextunity.brain.storage.sqlite`

Path: `services/brain/src/contextunity/brain/storage/sqlite/__init__.py`

Modular SQLite-Vec storage backend for local Brain.

## `contextunity.brain.storage.sqlite.admin_ops`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_ops.py`

SQLite implementations for Brain Admin RPCs (local ``SqliteBrainStore``).

### Class `AsyncSqliteAdminOps`

```python
class AsyncSqliteAdminOps
```

Async ``AdminQueryProtocol`` wrapper over sync ``SqliteAdminOps``.

### Class `SqliteAdminOps`

```python
class SqliteAdminOps
```

Admin observability queries against the local SQLite Brain backend.

## `contextunity.brain.storage.sqlite.admin_ops.AsyncSqliteAdminOps`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_ops.py`

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None, kind: str | None, limit: int) -> list[JsonDict]
```

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None) -> JsonDict
```

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(*, tenant_id: str | None) -> JsonDict
```

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

### Function `get_session_traces`

```python
get_session_traces(*, session_id: str, tenant_id: str | None) -> list[JsonDict]
```

### Function `get_system_analytics`

```python
get_system_analytics(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

### Function `get_trace_tenant`

```python
get_trace_tenant(trace_id: str) -> str | None
```

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, user_id: str | None = None) -> list[JsonDict]
```

### Function `search_episodes`

```python
search_episodes(*, tenant_id: str | None, user_id: str | None, session_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `search_traces`

```python
search_traces(*, tenant_id: str | None, agent_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: str, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> JsonDict
```

## `contextunity.brain.storage.sqlite.admin_ops.SqliteAdminOps`

Path: `services/brain/src/contextunity/brain/storage/sqlite/admin_ops.py`

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None, kind: str | None, limit: int) -> list[JsonDict]
```

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None) -> JsonDict
```

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(*, tenant_id: str | None) -> JsonDict
```

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

### Function `get_session_traces`

```python
get_session_traces(*, session_id: str, tenant_id: str | None) -> list[JsonDict]
```

### Function `get_system_analytics`

```python
get_system_analytics(*, tenant_id: str | None, hours: int | None) -> JsonDict
```

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

### Function `get_trace_tenant`

```python
get_trace_tenant(trace_id: str) -> str | None
```

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, user_id: str | None = None) -> list[JsonDict]
```

### Function `search_episodes`

```python
search_episodes(*, tenant_id: str | None, user_id: str | None, session_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `search_traces`

```python
search_traces(*, tenant_id: str | None, agent_id: str | None, hours: int | None, limit: int, offset: int) -> tuple[list[JsonDict], int]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: str, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> JsonDict
```

## `contextunity.brain.storage.sqlite.blackboard`

Path: `services/brain/src/contextunity/brain/storage/sqlite/blackboard.py`

Blackboard storage — Flat Memory (SQLite implementation).

### Class `BlackboardMixin`

```python
class BlackboardMixin
```

SQLite blackboard operations matching Postgres contract.

## `contextunity.brain.storage.sqlite.blackboard.BlackboardMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/blackboard.py`

### Function `prune_expired_blackboard`

```python
prune_expired_blackboard(*, tenant_id: str | None = None) -> int
```

Delete blackboard records whose TTL has expired.

### Function `read_blackboard`

```python
read_blackboard(*, ids: list[str], tenant_id: str) -> list[JsonDict]
```

Read blackboard records by UUIDs, excluding expired TTL.

### Function `write_blackboard`

```python
write_blackboard(*, tenant_id: str, scope_path: str, content: JsonDict, metadata: JsonDict | None = None, ttl_seconds: int | None = None, created_by: str | None = None) -> JsonDict
```

Write a blackboard record, return its UUID.

## `contextunity.brain.storage.sqlite.codecs`

Path: `services/brain/src/contextunity/brain/storage/sqlite/codecs.py`

JSON and vector serialization helpers for SQLite storage.

### Function `fetchone_row`

```python
fetchone_row(cur) -> | None
```

Return a typed ``sqlite3.Row`` from ``fetchone()``, or ``None``.

### Function `json_dict_field`

```python
json_dict_field(raw: object) -> JsonDict
```

Parse a DB text/JSON column into ``JsonDict``.

### Function `json_dumps`

```python
json_dumps(data: object) -> str | None
```

Serialize to JSON string, None-safe.

### Function `json_loads`

```python
json_loads(raw: str | None) -> JsonValue
```

Deserialize JSON string, None-safe.

### Function `row_to_dict`

```python
row_to_dict(row) -> JsonDict
```

Convert sqlite3.Row to dict with JSON deserialization for known fields.

### Function `sqlite_cell`

```python
sqlite_cell(row, key: str) -> object
```

Read one column from a ``sqlite3.Row``.

### Function `vec_to_bytes`

```python
vec_to_bytes(embedding: list[float] | None) -> bytes | None
```

Serialize float list to raw bytes for sqlite-vec.

## `contextunity.brain.storage.sqlite.connection`

Path: `services/brain/src/contextunity/brain/storage/sqlite/connection.py`

SQLite connection lifecycle management.

### Class `SqliteConnectionMixin`

```python
class SqliteConnectionMixin
```

Provides ``_get_connection()`` for domain mixins.

## `contextunity.brain.storage.sqlite.connection.SqliteConnectionMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/connection.py`

### Function `get_sqlite_connection`

```python
get_sqlite_connection()
```

Public connection accessor for portable archive import/export.

### Function `has_sqlite_vec`

```python
has_sqlite_vec() -> bool
```

Check if the sqlite vec condition is satisfied.

### Function `tenant_connection`

```python
tenant_connection(tenant_id: str, user_id: str | None = None) -> AsyncContextManager
```

Yield a SQLite connection (no RLS — tenant scope is application-level).

## `contextunity.brain.storage.sqlite.episodes`

Path: `services/brain/src/contextunity/brain/storage/sqlite/episodes.py`

Episodic memory storage (SQLite implementation).

### Class `EpisodesMixin`

```python
class EpisodesMixin
```

SQLite episode operations matching Postgres contract.

## `contextunity.brain.storage.sqlite.episodes.EpisodesMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/episodes.py`

### Function `add_episode`

```python
add_episode(*, id: str, user_id: str, content: str, tenant_id: str, embedding: list[float] | None = None, metadata: JsonDict | None = None, session_id: str | None = None) -> None
```

Add an episodic event.

### Function `count_episodes`

```python
count_episodes(*, tenant_id: str) -> JsonDict
```

Get episode count and date range for a tenant.

### Function `delete_old_episodes`

```python
delete_old_episodes(*, tenant_id: str = 'default', older_than_days: int = 30, episode_ids: list[str] | None = None) -> int
```

Delete episodes older than N days (or by explicit IDs).

### Function `get_old_episodes`

```python
get_old_episodes(*, tenant_id: str = 'default', older_than_days: int = 30, limit: int = 100) -> list[JsonDict]
```

Get episodes older than N days for distillation.

### Function `get_recent_episodes`

```python
get_recent_episodes(*, user_id: str, tenant_id: str, limit: int = 5) -> list[JsonDict]
```

Get recent episodes for a user.

## `contextunity.brain.storage.sqlite.facts`

Path: `services/brain/src/contextunity/brain/storage/sqlite/facts.py`

Legacy user_facts removed in Phase 3 M01.

## `contextunity.brain.storage.sqlite.graph`

Path: `services/brain/src/contextunity/brain/storage/sqlite/graph.py`

Knowledge graph storage (SQLite implementation).

### Class `GraphMixin`

```python
class GraphMixin
```

SQLite graph operations matching Postgres contract.

## `contextunity.brain.storage.sqlite.graph.GraphMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/graph.py`

### Function `graph_search`

```python
graph_search(*, tenant_id: str, user_id: str | None = None, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200) -> GraphTraversalResult
```

Structural graph traversal from entrypoint_ids.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], *, tenant_id: str, user_id: str | None = None) -> None
```

Upsert knowledge graph nodes and edges.

## `contextunity.brain.storage.sqlite.schema`

Path: `services/brain/src/contextunity/brain/storage/sqlite/schema.py`

SQLite DDL schema management for local Brain backend.

### Function `apply_preflight_renames`

```python
apply_preflight_renames(db) -> None
```

Rename legacy tables/columns to canonical names, in place.

### Function `build_core_ddl`

```python
build_core_ddl() -> list[str]
```

Core table DDL statements (idempotent).

### Function `build_vector_ddl`

```python
build_vector_ddl(vector_dim: int) -> list[str]
```

Virtual table DDL for sqlite-vec (requires extension).

## `contextunity.brain.storage.sqlite.search`

Path: `services/brain/src/contextunity/brain/storage/sqlite/search.py`

Hybrid search (SQLite + sqlite-vec implementation).

### Class `SearchMixin`

```python
class SearchMixin
```

SQLite hybrid search matching Postgres contract.

## `contextunity.brain.storage.sqlite.search.SearchMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/search.py`

### Function `hybrid_search`

```python
hybrid_search(_: object = {}, *, query_text: str, query_vec: list[float], tenant_id: str, candidate_k: int = 50, limit: int = 8, scope: ScopePath | None = None, source_types: list[str] | None = None, user_id: str | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2) -> list[SearchResult]
```

Hybrid vector + text search with configurable fusion.

## `contextunity.brain.storage.sqlite.store`

Path: `services/brain/src/contextunity/brain/storage/sqlite/store.py`

Composed SQLite-Vec storage backend for local Brain.

### Class `SqliteBrainStore`

```python
class SqliteBrainStore
```

Local SQLite backend for Brain Service.

## `contextunity.brain.storage.sqlite.store.SqliteBrainStore`

Path: `services/brain/src/contextunity/brain/storage/sqlite/store.py`

### Function `close`

```python
close() -> None
```

No-op — SQLite connections are per-call.

### Function `ensure_schema`

```python
ensure_schema(*, include_commerce: bool = False, vector_dim: int = 1536) -> None
```

Schema is ensured on ``__init__``.

### Function `get_cell`

```python
get_cell(*, tenant_id: str, cell_id: str, user_id: str | None = None) -> JsonDict | None
```

### Function `query_cells`

```python
query_cells(*, tenant_id: str, query_text: str | None = None, cell_kind: str | None = None, source_type: str | None = None, scope_path: str | None = None, metadata_filter: JsonDict | None = None, limit: int = 10, user_id: str | None = None) -> list[JsonDict]
```

### Function `upsert_cell`

```python
upsert_cell(*, tenant_id: str, cell_kind: str, content: str, metadata: JsonDict | None = None, cell_id: str | None = None, user_id: str | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: str = 'tenant') -> JsonDict
```

Upsert BrainCell. Idempotent on content_hash if provided.

## `contextunity.brain.storage.sqlite.synapses`

Path: `services/brain/src/contextunity/brain/storage/sqlite/synapses.py`

BrainSynapse storage operations — Flat Memory Phase B (SQLite implementation).

### Class `SynapsesMixin`

```python
class SynapsesMixin
```

SQLite BrainSynapse operations matching the Postgres contract.

## `contextunity.brain.storage.sqlite.synapses.SynapsesMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/synapses.py`

### Function `decay_synapses`

```python
decay_synapses(*, tenant_id: str, factor: float = 0.99) -> int
```

Phase 3/5-ready Q-decay hook — raises while disabled (default).

### Function `query_synapses`

```python
query_synapses(*, tenant_id: str, action_type: str | None = None, agent_id: str | None = None, node_role: str | None = None, status: str | None = None, scope_path: str | None = None, min_q: float = 0.6, limit: int = 5) -> list[JsonDict]
```

Query Synapses ranked by ``q_composite DESC``, bounded by ``limit``.

### Function `record_synapse`

```python
record_synapse(*, tenant_id: str, agent_id: str, action_type: str, action_data: JsonDict | None = None, action_data_ref: str | None = None, thought_trace_ref: str | None = None, content_hash: str | None = None, graph_name: str | None = None, graph_run_id: str | None = None, node_id: str | None = None, node_name: str | None = None, node_role: str = 'worker', scope_path: str | None = None, context_summary: str | None = None, client_id: str | None = None, fault_class: str | None = None, status: str = 'active', q_action: float = 0.5, q_hypothesis: float = 0.5, q_relevance: float = 0.5, metadata: JsonDict | None = None) -> JsonDict
```

Insert one BrainSynapse row; returns the generated id/Q-values/timestamp.

### Function `update_synapse_q`

```python
update_synapse_q(*, tenant_id: str, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata_patch: JsonDict | None = None, idempotency_key: str | None = None) -> JsonDict | None
```

Update Q-values/fault/status on one tenant-owned Synapse.

## `contextunity.brain.storage.sqlite.taxonomy`

Path: `services/brain/src/contextunity/brain/storage/sqlite/taxonomy.py`

Taxonomy storage (SQLite implementation).

### Class `TaxonomyMixin`

```python
class TaxonomyMixin
```

SQLite taxonomy operations matching Postgres contract.

## `contextunity.brain.storage.sqlite.taxonomy.TaxonomyMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/taxonomy.py`

### Function `get_all_taxonomy`

```python
get_all_taxonomy(*, tenant_id: str, domain: str | None = None) -> list[JsonDict]
```

Get all taxonomy nodes, optionally filtered by domain.

### Function `upsert_taxonomy`

```python
upsert_taxonomy(*, tenant_id: str, domain: str, name: str, path: str, keywords: list[str], metadata: JsonDict | None = None) -> None
```

Upsert a taxonomy node.

## `contextunity.brain.storage.sqlite.traces`

Path: `services/brain/src/contextunity/brain/storage/sqlite/traces.py`

Agent traces storage (SQLite implementation).

### Class `TracesMixin`

```python
class TracesMixin
```

SQLite trace operations matching Postgres contract.

### Function `sqlite_row_to_json_dict`

```python
sqlite_row_to_json_dict(row) -> JsonDict
```

## `contextunity.brain.storage.sqlite.traces.TracesMixin`

Path: `services/brain/src/contextunity/brain/storage/sqlite/traces.py`

### Function `get_traces`

```python
get_traces(*, tenant_id: str, user_id: str | None = None, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[JsonDict]
```

Get agent traces with optional filters.

### Function `log_trace`

```python
log_trace(*, tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[JsonDict] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an agent execution trace. Returns generated trace UUID.

## `contextunity.brain.storage.user_facts_guard`

Path: `services/brain/src/contextunity/brain/storage/user_facts_guard.py`

Phase 3 M01: fail-closed guard before removing legacy ``user_facts``.

### Function `guard_and_drop_postgres_user_facts`

```python
guard_and_drop_postgres_user_facts(conn: AsyncConnection) -> None
```

Drop empty legacy ``user_facts`` or fail closed if rows remain.

### Function `guard_and_drop_sqlite_user_facts`

```python
guard_and_drop_sqlite_user_facts(db) -> None
```

Drop empty legacy ``user_facts`` or fail closed if rows remain.


# ==========================================================================
# FILE: docs/reference/api/services-forge.md
# ==========================================================================

# ContextForge

Generated from Python AST and docstrings with Griffe.

Component: `services-forge`
Package: `contextunity.forge`
Code path: `services/forge`
Role: Observability dashboards (GridViewSpec) and unified MCP devtools surface.

Modules: `66`
Public classes/functions/methods: `199`

## `contextunity.forge`

Path: `services/forge/src/contextunity/forge/__init__.py`

ContextForge — consolidated view + workshop service.

## `contextunity.forge.__main__`

Path: `services/forge/src/contextunity/forge/__main__.py`

ContextForge entrypoint — HTTP (uvicorn), MCP, or operational CLI.

### Function `main`

```python
main() -> None
```

Start Forge HTTP server, MCP process, or operational CLI.

## `contextunity.forge.app`

Path: `services/forge/src/contextunity/forge/app.py`

ContextForge ASGI application — Starlette with dashboard routes.

### Function `healthz`

```python
healthz(request: Request) -> JSONResponse
```

Health-check endpoint — always 200 OK.

### Function `lifespan`

```python
lifespan(_app: Starlette) -> AsyncGenerator[None, None]
```

Log Brain target; operator bearer comes from env (CLI local up or standalone).

## `contextunity.forge.auth`

Path: `services/forge/src/contextunity/forge/auth/__init__.py`

Forge authentication — operator bearer only (no local token mint).

## `contextunity.forge.auth.bootstrap`

Path: `services/forge/src/contextunity/forge/auth/bootstrap.py`

Apply operator bearer from env into Forge HTTP session.

### Function `apply_env_bootstrap_session`

```python
apply_env_bootstrap_session(request: Request, config: ForgeConfig) -> bool
```

Seed (or refresh) session from env for loopback-local CLI handoff.

## `contextunity.forge.auth.login`

Path: `services/forge/src/contextunity/forge/auth/login.py`

Forge dashboard login — paste operator bearer into session.

### Function `login_page`

```python
login_page(request: Request) -> Response
```

Render the dashboard login form.

### Function `login_routes`

```python
login_routes() -> list[Route]
```

Starlette routes for login/logout.

### Function `login_submit`

```python
login_submit(request: Request) -> Response
```

Validate pasted bearer and establish a browser session.

### Function `logout`

```python
logout(request: Request) -> Response
```

Clear the dashboard session.

## `contextunity.forge.auth.mcp`

Path: `services/forge/src/contextunity/forge/auth/mcp.py`

Forge MCP HTTP bearer / ContextToken gate (WS-3).

### Class `ForgeMcpAuthMiddleware`

```python
class ForgeMcpAuthMiddleware
```

Enforce :func:`check_mcp_tool_access` on every HTTP tool call.

### Function `check_mcp_tool_access`

```python
check_mcp_tool_access(bearer: str | None, tool_name: str) -> tuple[bool, str]
```

Check if the caller may invoke ``tool_name`` over HTTP transport.

### Function `verify_mcp_bearer`

```python
verify_mcp_bearer(bearer: str | None) -> object | None
```

Verify an HTTP MCP bearer token and return the ContextToken.

## `contextunity.forge.auth.mcp.ForgeMcpAuthMiddleware`

Path: `services/forge/src/contextunity/forge/auth/mcp.py`

### Function `on_call_tool`

```python
on_call_tool(context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]) -> ToolResult
```

## `contextunity.forge.auth.middleware`

Path: `services/forge/src/contextunity/forge/auth/middleware.py`

Forge HTTP ContextToken middleware — operator bearer only.

### Class `ForgeAuthMiddleware`

```python
class ForgeAuthMiddleware
```

Starlette middleware — operator bearer from env bootstrap or session.

### Function `get_token_from_request`

```python
get_token_from_request(request: Request) -> ContextToken | None
```

Retrieve the pre-verified token attached by ``ForgeAuthMiddleware``.

### Function `verify_grpc_token`

```python
verify_grpc_token(bearer: str, *, config: ForgeConfig | None = None) -> ContextToken | None
```

Verify or parse an operator bearer string.

## `contextunity.forge.auth.middleware.ForgeAuthMiddleware`

Path: `services/forge/src/contextunity/forge/auth/middleware.py`

### Function `dispatch`

```python
dispatch(request: Request, call_next: _RequestHandler) -> Response
```

## `contextunity.forge.auth.operator_bearer`

Path: `services/forge/src/contextunity/forge/auth/operator_bearer.py`

Operator bearer resolution — single path for HTTP dashboard, Brain admin, and MCP.

### Function `resolve_context_token_from_bearer`

```python
resolve_context_token_from_bearer(bearer: str, config: ForgeConfig) -> ContextToken | None
```

Verify an operator bearer and return its ContextToken.

### Function `resolve_operator_bearer_string`

```python
resolve_operator_bearer_string() -> str
```

Return operator bearer from request context or process env.

### Function `resolve_operator_context_token`

```python
resolve_operator_context_token(config: ForgeConfig) -> ContextToken | None
```

Resolve token for the active operator bearer (env or HTTP request context).

### Function `set_request_operator_bearer`

```python
set_request_operator_bearer(bearer: str | None) -> None
```

Bind the active HTTP request bearer (middleware).

## `contextunity.forge.auth.session_keys`

Path: `services/forge/src/contextunity/forge/auth/session_keys.py`

Forge HTTP session keys.

## `contextunity.forge.cli`

Path: `services/forge/src/contextunity/forge/cli/__init__.py`

ContextForge operational CLI — status, traces, memory, events.

## `contextunity.forge.cli.app`

Path: `services/forge/src/contextunity/forge/cli/app.py`

Typer app for contextunity-forge operational commands.

## `contextunity.forge.cli.events`

Path: `services/forge/src/contextunity/forge/cli/events.py`

forge events — AdminSearchEpisodes.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.memory`

Path: `services/forge/src/contextunity/forge/cli/memory.py`

forge memory — AdminGetMemoryLayerStats.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.status`

Path: `services/forge/src/contextunity/forge/cli/status.py`

forge status — ListTenants + AdminGetAnalyticsSummary.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.cli.traces`

Path: `services/forge/src/contextunity/forge/cli/traces.py`

forge traces — AdminSearchTraces / AdminGetSessionTraces.

### Function `register`

```python
register(app) -> object
```

## `contextunity.forge.config`

Path: `services/forge/src/contextunity/forge/config.py`

Forge service configuration.

### Class `ForgeConfig`

```python
class ForgeConfig
```

ContextForge service configuration.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> ForgeConfig
```

Load forge config through the unified config loader.

### Function `validate_http_runtime_security`

```python
validate_http_runtime_security(host: str, config: ForgeConfig) -> None
```

Fail closed for network-exposed Forge HTTP startup.

## `contextunity.forge.dashboard`

Path: `services/forge/src/contextunity/forge/dashboard/__init__.py`

ContextForge dashboard subpackage — Forge Mode observability (WS-3 + WS-4).

## `contextunity.forge.dashboard.assets`

Path: `services/forge/src/contextunity/forge/dashboard/assets.py`

GridViewSpec static asset helpers for Starlette (no Django static tag).

### Function `grid_asset_flags`

```python
grid_asset_flags(spec: GridViewSpec) -> dict[str, bool]
```

Return which optional grid-view bundles a spec needs.

### Function `grid_css_tags`

```python
grid_css_tags(*, load_ag_grid: bool = False) -> str
```

### Function `grid_js_tags`

```python
grid_js_tags(*, load_charts: bool = False, load_ag_grid: bool = False, preferences_url: str = '', i18n_catalog_json: str = '{}') -> str
```

## `contextunity.forge.dashboard.context_types`

Path: `services/forge/src/contextunity/forge/dashboard/context_types.py`

Typed dashboard page contexts (builders → specs/routes).

### Class `AgentDetailContext`

```python
class AgentDetailContext
```

### Class `AgentHierarchyContext`

```python
class AgentHierarchyContext
```

### Class `AgentStats`

```python
class AgentStats
```

### Class `AgentsListContext`

```python
class AgentsListContext
```

### Class `ChartDataPayload`

```python
class ChartDataPayload
```

### Class `EventDetailContext`

```python
class EventDetailContext
```

### Class `EventsSearchContext`

```python
class EventsSearchContext
```

### Class `ExecutionRow`

```python
class ExecutionRow
```

### Class `IndexContext`

```python
class IndexContext
```

### Class `MemoryEventsContext`

```python
class MemoryEventsContext
```

### Class `MemoryStatsContext`

```python
class MemoryStatsContext
```

### Class `TraceDetailContext`

```python
class TraceDetailContext
```

### Class `TracesSearchContext`

```python
class TracesSearchContext
```

## `contextunity.forge.dashboard.filters`

Path: `services/forge/src/contextunity/forge/dashboard/filters.py`

Jinja2 template filters for Forge dashboards.

### Function `eq`

```python
eq(value: object, arg: object) -> bool
```

Safe string equality for templates (Django ``eq`` filter compat).

### Function `floatformat`

```python
floatformat(value: object, digits: int = 2) -> str
```

Format a number with fixed decimal places (Django ``floatformat`` compat).

### Function `format_fixed`

```python
format_fixed(value: object, digits: int = 6) -> str
```

Format a float for cost display (Django ``stringformat:".Nf"`` compat).

### Function `format_ms`

```python
format_ms(value: object) -> str
```

Format milliseconds as a human duration (``42616 → '42.6s'``, ``7 → '7ms'``).

### Function `human_date`

```python
human_date(value: object) -> str
```

Format an ISO date/datetime as ``'14 Feb 2026, 17:59:01.945'``.

### Function `json_script`

```python
json_script(value: object, element_id: str) -> Markup
```

Emit a ``<script type="application/json">`` tag (Django ``json_script`` compat).

### Function `pprint_json`

```python
pprint_json(value: object) -> str
```

Format a dict or list as indented JSON.

### Function `truncate_id`

```python
truncate_id(value: object, length: int = 12) -> str
```

Truncate a UUID-like string to ``length`` chars + ellipsis.

### Function `truncatechars`

```python
truncatechars(value: object, max_length: int = 300) -> str
```

Truncate a string to ``max_length`` chars (Django ``truncatechars`` compat).

## `contextunity.forge.dashboard.grid_i18n`

Path: `services/forge/src/contextunity/forge/dashboard/grid_i18n.py`

English GridViewSpec chrome strings for Forge (no Django gettext).

### Function `forge_grid_translate`

```python
forge_grid_translate(key: str) -> str
```

## `contextunity.forge.dashboard.host`

Path: `services/forge/src/contextunity/forge/dashboard/host.py`

Forge GridViewHost — Starlette request adapter with SQLite prefs.

### Class `ForgeGridViewHost`

```python
class ForgeGridViewHost
```

Starlette host with SQLite prefs and Jinja2 host-template rendering.

### Class `SqlitePrefs`

```python
class SqlitePrefs
```

SQLite-backed grid preference storage (replaces in-process MemoryPrefs).

### Function `default_sqlite_prefs`

```python
default_sqlite_prefs() -> SqlitePrefs
```

Process singleton SqlitePrefs under Forge data_dir.

## `contextunity.forge.dashboard.host.ForgeGridViewHost`

Path: `services/forge/src/contextunity/forge/dashboard/host.py`

### Function `current_subject_id`

```python
current_subject_id() -> str | None
```

### Function `render_host_template`

```python
render_host_template(name: str, context: JsonObject) -> str
```

### Function `template_exists`

```python
template_exists(name: str) -> bool
```

### Function `translate`

```python
translate(key: str) -> str
```

### Function `url_for`

```python
url_for(route: str, params: str = {}) -> str
```

Map grid-view logical routes to Forge Starlette named routes.

## `contextunity.forge.dashboard.host.SqlitePrefs`

Path: `services/forge/src/contextunity/forge/dashboard/host.py`

### Function `get`

```python
get(subject_id: str, grid_id: str) -> GridPrefs
```

### Function `save`

```python
save(subject_id: str, grid_id: str, prefs: GridPrefs) -> None
```

## `contextunity.forge.dashboard.jinja_env`

Path: `services/forge/src/contextunity/forge/dashboard/jinja_env.py`

Shared Jinja2 environment for Forge dashboard templates.

### Function `dashboard_templates`

```python
dashboard_templates() -> Jinja2Templates
```

### Function `make_jinja_env`

```python
make_jinja_env() -> Environment
```

## `contextunity.forge.dashboard.json_convert`

Path: `services/forge/src/contextunity/forge/dashboard/json_convert.py`

Convert dashboard values to grid-view-spec JsonObject / JsonValue.

### Function `json_object_row`

```python
json_object_row(fields: JsonValue = {}) -> JsonObject
```

Construct one table row with explicit JSON-safe fields.

### Function `object_list`

```python
object_list(raw: object) -> list[object]
```

### Function `to_json_object`

```python
to_json_object(mapping: Mapping[str, object]) -> JsonObject
```

Build a JsonObject from a loose string-keyed mapping.

### Function `to_json_value`

```python
to_json_value(value: object) -> JsonValue
```

Coerce a dashboard value into a JSON-serializable grid JsonValue.

## `contextunity.forge.dashboard.pages`

Path: `services/forge/src/contextunity/forge/dashboard/pages/__init__.py`

ContextForge dashboard page builders — placeholder context generators.

## `contextunity.forge.dashboard.pages.agent_traces`

Path: `services/forge/src/contextunity/forge/dashboard/pages/agent_traces.py`

Trace filtering and execution stats for agent detail pages.

### Function `build_agent_executions`

```python
build_agent_executions(agent_traces: list[JsonDict], *, limit: int = 20) -> list[ExecutionRow]
```

Map trace rows to execution table rows for agent detail.

### Function `build_agent_stats`

```python
build_agent_stats(agent: AgentRecord, agent_traces: list[JsonDict]) -> AgentStats
```

Aggregate execution stats from trace rows.

### Function `filter_traces_for_agent`

```python
filter_traces_for_agent(agent_id: str, traces: list[JsonDict]) -> list[JsonDict]
```

Return traces belonging to the registered agent (exact or fuzzy match).

### Function `filter_traces_for_hierarchy`

```python
filter_traces_for_hierarchy(trace_id: str, traces: list[JsonDict]) -> list[JsonDict]
```

Return traces in the same session or matching trace id.

### Function `trace_agent_parts`

```python
trace_agent_parts(agent_id: object) -> set[str]
```

Return non-generic colon segments from an agent id.

## `contextunity.forge.dashboard.pages.builders`

Path: `services/forge/src/contextunity/forge/dashboard/pages/builders.py`

ContextForge dashboard page context builders.

### Function `agent_detail_context`

```python
agent_detail_context(pk: int, *, store: 'AgentStore | None' = None, client: 'BrainAdminClient | None' = None) -> AgentDetailContext
```

Agent detail page context.

### Function `agent_hierarchy_context`

```python
agent_hierarchy_context(trace_id: str | None = None, *, client: 'BrainAdminClient | None' = None) -> AgentHierarchyContext
```

Agent hierarchy visualization page context.

### Function `agents_list_context`

```python
agents_list_context(*, store: 'AgentStore | None' = None) -> AgentsListContext
```

Agents list page context.

### Function `chart_data_payload`

```python
chart_data_payload(*, client: 'BrainAdminClient | None' = None) -> ChartDataPayload
```

Chart data API payload from analytics traces_per_hour.

### Function `event_detail_context`

```python
event_detail_context(event_id: str, *, client: 'BrainAdminClient | None' = None) -> EventDetailContext
```

Event detail page context.

### Function `events_search_context`

```python
events_search_context(*, client: 'BrainAdminClient | None' = None) -> EventsSearchContext
```

Events search page context.

### Function `index_context`

```python
index_context(*, tenant_id: str = '', client: 'BrainAdminClient | None' = None, store: 'AgentStore | None' = None) -> IndexContext
```

Dashboard index page context.

### Function `memory_events_context`

```python
memory_events_context(*, client: 'BrainAdminClient | None' = None) -> MemoryEventsContext
```

Memory events page context.

### Function `memory_stats_context`

```python
memory_stats_context(*, client: 'BrainAdminClient | None' = None) -> MemoryStatsContext
```

Memory stats page context.

### Function `trace_detail_context`

```python
trace_detail_context(trace_id: str, *, client: 'BrainAdminClient | None' = None) -> TraceDetailContext
```

Trace detail page context.

### Function `traces_search_context`

```python
traces_search_context(*, client: 'BrainAdminClient | None' = None, time_range: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_TRACE_TIME_RANGE'}, tenant_id: str = '', agent_id: str = '', graph_name: str = '', user_id: str = '', session_id: str = '', service: str = '') -> TracesSearchContext
```

Traces search page context.

## `contextunity.forge.dashboard.pages.cost`

Path: `services/forge/src/contextunity/forge/dashboard/pages/cost.py`

Cost estimation helpers for trace token usage (ported from view helpers).

### Function `estimate_cost`

```python
estimate_cost(model_key: str, input_tokens: int, output_tokens: int) -> float
```

Estimate USD cost for a trace based on model and token counts.

### Function `estimate_trace_cost`

```python
estimate_trace_cost(trace: JsonDict) -> float
```

Estimate USD cost for a single trace.

## `contextunity.forge.dashboard.pages.hierarchy`

Path: `services/forge/src/contextunity/forge/dashboard/pages/hierarchy.py`

Agent hierarchy tree builder (ported from Django view agents.py).

### Function `build_agent_hierarchy`

```python
build_agent_hierarchy(events: list[JsonDict]) -> JsonDict
```

Build agent hierarchy tree from trace records.

## `contextunity.forge.dashboard.pages.rows`

Path: `services/forge/src/contextunity/forge/dashboard/pages/rows.py`

Convert dashboard page context dicts into GridViewSpec table rows.

### Function `agents_rows`

```python
agents_rows(agents: list[AgentRecord]) -> list[JsonObject]
```

### Function `cell_rows`

```python
cell_rows(nodes: list[JsonDict]) -> list[JsonObject]
```

### Function `events_rows`

```python
events_rows(events: list[JsonDict]) -> list[JsonObject]
```

### Function `memory_events_rows`

```python
memory_events_rows(events: list[JsonDict]) -> list[JsonObject]
```

### Function `tool_usage_rows`

```python
tool_usage_rows(tool_usage: JsonDict) -> list[JsonObject]
```

### Function `traces_rows`

```python
traces_rows(traces: list[JsonDict]) -> list[JsonObject]
```

## `contextunity.forge.dashboard.pages.specs`

Path: `services/forge/src/contextunity/forge/dashboard/pages/specs.py`

GridViewSpec builders for ContextForge dashboard pages (WS-4).

### Function `build_agent_detail_spec`

```python
build_agent_detail_spec(ctx: AgentDetailContext) -> GridViewSpec
```

### Function `build_agent_hierarchy_spec`

```python
build_agent_hierarchy_spec(ctx: AgentHierarchyContext) -> GridViewSpec
```

### Function `build_agents_spec`

```python
build_agents_spec(ctx: AgentsListContext, *, rows: Sequence[JsonObject] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> GridViewSpec
```

### Function `build_event_detail_spec`

```python
build_event_detail_spec(ctx: EventDetailContext) -> GridViewSpec
```

### Function `build_events_spec`

```python
build_events_spec(ctx: EventsSearchContext) -> GridViewSpec
```

### Function `build_index_spec`

```python
build_index_spec(ctx: IndexContext) -> GridViewSpec
```

### Function `build_memory_events_spec`

```python
build_memory_events_spec(ctx: MemoryEventsContext) -> GridViewSpec
```

### Function `build_memory_stats_spec`

```python
build_memory_stats_spec(ctx: MemoryStatsContext) -> GridViewSpec
```

### Function `build_trace_detail_spec`

```python
build_trace_detail_spec(ctx: TraceDetailContext) -> GridViewSpec
```

### Function `build_traces_spec`

```python
build_traces_spec(ctx: TracesSearchContext) -> GridViewSpec
```

### Function `filter_agent_rows`

```python
filter_agent_rows(rows: Sequence[JsonObject], *, tenant: str = '', status: str = '', exclude: str | None = None) -> list[JsonObject]
```

Filter agent rows by tenant/status, omitting ``exclude`` (exclude-own faceting).

## `contextunity.forge.dashboard.pages.tokens`

Path: `services/forge/src/contextunity/forge/dashboard/pages/tokens.py`

Resolve token counts from trace payloads (token_usage + metadata.steps).

### Function `apply_resolved_tokens_to_trace`

```python
apply_resolved_tokens_to_trace(trace: JsonDict) -> tuple[int, int, int]
```

Normalize ``token_usage`` + display fields on ``trace``; return token triple.

### Function `format_tokens_display`

```python
format_tokens_display(inp: int, out: int, total: int) -> tuple[str, str]
```

Build list-cell display strings ``(primary, detail)``.

### Function `resolve_trace_token_totals`

```python
resolve_trace_token_totals(trace: JsonDict) -> tuple[int, int, int]
```

Return ``(input_tokens, output_tokens, total_tokens)`` for a trace row.

## `contextunity.forge.dashboard.pages.trace_view`

Path: `services/forge/src/contextunity/forge/dashboard/pages/trace_view.py`

Pure trace-detail transform functions (ported from Django view detail.py).

### Function `build_trace_detail_context`

```python
build_trace_detail_context(trace: JsonDict | None, trace_id: str, *, related_episodes: list[JsonDict] | None = None, related_cells: list[JsonDict] | None = None, session_traces: list[JsonDict] | None = None, redis_state: JsonDict | None = None) -> TraceDetailContext
```

Build the same context dict Django's trace_detail() produced.

### Function `enrich_steps`

```python
enrich_steps(steps: list[JsonDict], trace: JsonDict, prompt_versions: dict[str, list[str]]) -> tuple[int, int, float]
```

Calculate totals and inject visual helper properties into steps.

### Function `walk_flow`

```python
walk_flow(steps: list[JsonDict], messages_flow: list[JsonDict]) -> None
```

Recursively walk the exec tree to reconstruct conversation messages.

## `contextunity.forge.dashboard.prefs`

Path: `services/forge/src/contextunity/forge/dashboard/prefs.py`

Grid column-preset persistence for Forge (Starlette POST).

### Function `save_grid_prefs`

```python
save_grid_prefs(request: Request) -> JSONResponse
```

POST /grid/preferences/ — persist named column presets (SqlitePrefs).

## `contextunity.forge.dashboard.render`

Path: `services/forge/src/contextunity/forge/dashboard/render.py`

Render Forge dashboard pages through grid-view-spec.

### Function `render_dashboard_page`

```python
render_dashboard_page(request: Request, spec: GridViewSpec, rows: Sequence[RowDict], *, page_title: str, active_nav: str, page_layout: str = 'dashboard') -> Response
```

Build a base-wrapped HTML page from a GridViewSpec.

## `contextunity.forge.dashboard.routes`

Path: `services/forge/src/contextunity/forge/dashboard/routes.py`

ContextForge dashboard HTTP routes — GridViewSpec + Starlette.

### Function `agent_detail`

```python
agent_detail(request: Request) -> JSONResponse | object
```

Agent detail page — GET /agents/{pk:int}/

### Function `agent_hierarchy`

```python
agent_hierarchy(request: Request) -> JSONResponse | object
```

Agent hierarchy visualization — GET /agents/hierarchy/[{trace_id}/]

### Function `agents_list`

```python
agents_list(request: Request) -> JSONResponse | object
```

Agents list page — GET /agents/

### Function `chart_data`

```python
chart_data(request: Request) -> JSONResponse
```

/api/chart-data/ — JSON payload for frontend charts.

### Function `dashboard_index`

```python
dashboard_index(request: Request) -> JSONResponse | object
```

Dashboard index page — GET /

### Function `event_detail`

```python
event_detail(request: Request) -> JSONResponse | object
```

Event detail page — GET /events/{event_id}/

### Function `events_search`

```python
events_search(request: Request) -> JSONResponse | object
```

Events search page — GET /events/

### Function `memory_events`

```python
memory_events(request: Request) -> JSONResponse | object
```

Memory events page — GET /memory/events/

### Function `memory_stats`

```python
memory_stats(request: Request) -> JSONResponse | object
```

Memory stats page — GET /memory/

### Function `trace_detail`

```python
trace_detail(request: Request) -> JSONResponse | object
```

Trace detail page — GET /traces/{trace_id}/

### Function `traces_search`

```python
traces_search(request: Request) -> JSONResponse | object
```

Traces search page — GET /traces/

## `contextunity.forge.data`

Path: `services/forge/src/contextunity/forge/data/__init__.py`

ContextForge data subpackage — BrainDataClient gRPC wrappers (WS-8).

## `contextunity.forge.data.brain_admin_client`

Path: `services/forge/src/contextunity/forge/data/brain_admin_client.py`

Forge Brain Admin gRPC client (WS-8).

### Class `BrainAdminClient`

```python
class BrainAdminClient
```

Async client for Brain Admin RPCs (WS-8).

## `contextunity.forge.data.brain_admin_client.BrainAdminClient`

Path: `services/forge/src/contextunity/forge/data/brain_admin_client.py`

### Function `admin_get_memory_layer_stats`

```python
admin_get_memory_layer_stats(*, tenant_id: str | None = None, layer: str | None = None) -> JsonDict
```

Cross-tenant memory layer stats.

### Function `admin_get_system_analytics`

```python
admin_get_system_analytics(*, tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Cross-tenant system analytics aggregates.

### Function `admin_get_trace_details`

```python
admin_get_trace_details(trace_id: str) -> JsonDict | None
```

Get full trace details by ID (cross-tenant).

### Function `admin_search_traces`

```python
admin_search_traces(*, tenant_id: str | None = None, service: str | None = None, agent_id: str | None = None, status: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant trace search.

### Function `close`

```python
close() -> None
```

Close the underlying gRPC channel.

### Function `get_analytics_summary`

```python
get_analytics_summary(*, tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Rich analytics summary with per-hour breakdown, token costs, tool usage.

### Function `get_cells`

```python
get_cells(*, tenant_id: str | None = None, kind: str | None = None, limit: int = 50) -> list[JsonDict]
```

List cells with optional tenant/kind filter (cross-tenant).

### Function `get_filter_options`

```python
get_filter_options(*, tenant_id: str | None = None) -> JsonDict
```

Distinct filter values from event_journal (for admin UI dropdowns).

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

Fetch episodic_events related to a trace by trace_id (cross-tenant).

### Function `get_session_traces`

```python
get_session_traces(session_id: str, *, tenant_id: str | None = None) -> list[JsonDict]
```

Fetch all traces for a given session_id (cross-tenant, admin-only).

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

List tenants the caller may administer.

### Function `search_episodes`

```python
search_episodes(*, tenant_id: str | None = None, user_id: str | None = None, session_id: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant episodic event search with pagination.

## `contextunity.forge.lab`

Path: `services/forge/src/contextunity/forge/lab/__init__.py`

ContextForge lab subpackage — Lab Mode / developer tooling (WS-2).

## `contextunity.forge.lab.brain_client`

Path: `services/forge/src/contextunity/forge/lab/brain_client.py`

Shared BrainClient factory using the operator bearer.

### Function `brain_client_from_operator_bearer`

```python
brain_client_from_operator_bearer(*, label: str = 'forge') -> BrainClient
```

Build BrainClient using CU_FORGE_BOOTSTRAP_BEARER / request bearer.

## `contextunity.forge.lab.cli`

Path: `services/forge/src/contextunity/forge/lab/cli.py`

contextunity.forge lab CLI entry point.

### Function `compile_yaml`

```python
compile_yaml(blueprint: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}, 'name': 'help', 'value': "'Path to the YAML blueprint file'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}], output: Annotated[str, {'arguments': ["'--output'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output directory'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'compile_yaml', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'compiled') -> None
```

Compile a YAML blueprint into Python code.

### Function `serve_mcp`

```python
serve_mcp(http: Annotated[bool, {'arguments': ["'--http'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start MCP server in streamable-http mode'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, sse: Annotated[bool, {'arguments': ["'--sse'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start MCP server in SSE mode'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve_mcp', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Start the unified Forge MCP server (stdio mode by default).

### Function `setup_logging`

```python
setup_logging(level: str = 'INFO') -> None
```

Setup logging configuration.

## `contextunity.forge.lab.compiler`

Path: `services/forge/src/contextunity/forge/lab/compiler/__init__.py`

ContextForge lab compiler subpackage — Blueprint YAML → Python code.

## `contextunity.forge.lab.compiler.codegen`

Path: `services/forge/src/contextunity/forge/lab/compiler/codegen.py`

Code gen orchestrator for parsing Pipeline models into code.

### Function `generate_code`

```python
generate_code(pipeline: Pipeline) -> dict[str, str]
```

Generate Python files from a Pipeline model.

## `contextunity.forge.lab.compiler.parser`

Path: `services/forge/src/contextunity/forge/lab/compiler/parser.py`

Parse Workshop Blueprint YAML into structured Pipeline model.

### Class `Infrastructure`

```python
class Infrastructure
```

### Class `Pipeline`

```python
class Pipeline
```

Workshop Blueprint — the compiled schema of a pipeline.

### Class `Schedule`

```python
class Schedule
```

### Class `Stage`

```python
class Stage
```

### Function `parse_blueprint`

```python
parse_blueprint(yaml_content: str) -> Pipeline
```

Parse YAML blueprint into Pipeline model.

## `contextunity.forge.lab.core`

Path: `services/forge/src/contextunity/forge/lab/core/__init__.py`

ContextForge lab core subpackage — shared exceptions.

## `contextunity.forge.lab.core.exceptions`

Path: `services/forge/src/contextunity/forge/lab/core/exceptions.py`

Exception hierarchy for contextunity.forge.lab.

### Class `ContextForgeLabError`

```python
class ContextForgeLabError
```

Base exception for contextunity.forge.lab.

### Class `ForgeLabConnectorError`

```python
class ForgeLabConnectorError
```

Brain connectivity failure from Forge Lab.

## `contextunity.forge.lab.mcp`

Path: `services/forge/src/contextunity/forge/lab/mcp/__init__.py`

ContextForge lab MCP subpackage — tool registration.

## `contextunity.forge.lab.mcp.tools`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/__init__.py`

ContextForge lab MCP tools package.

## `contextunity.forge.lab.mcp.tools.devtools`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/devtools.py`

DevTools — filesystem and subprocess tools for ContextUnity services.

### Function `get_service_fulldoc`

```python
get_service_fulldoc(service: str) -> ServiceFulldocResult
```

Read the fulldoc file for a service (raw text, no vector search).

### Function `get_service_structure`

```python
get_service_structure(service: str, max_depth: int = 3) -> ServiceStructureResult
```

Get directory tree and key files for a service.

### Function `list_services`

```python
list_services() -> list[ServiceListing]
```

List all ContextUnity services with basic info.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register devtools tools on the MCP server.

### Function `run_ruff`

```python
run_ruff(service: str, fix: bool = False) -> RuffToolResult
```

Run ruff linter on a ContextUnity service.

### Function `run_tests`

```python
run_tests(service: str, path: str | None = None, timeout: int = 120) -> TestToolResult
```

Run pytest for a ContextUnity service.

## `contextunity.forge.lab.mcp.tools.docs`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/docs.py`

Documentation query tools — semantic search via Brain vectors.

### Function `doc_stats`

```python
doc_stats() -> JsonDict
```

Documentation index statistics.

### Function `get_doc`

```python
get_doc(source_path: str) -> JsonDict
```

Get all chunks for a doc by its source path.

### Function `list_docs`

```python
list_docs(service: str | None = None, doc_type: str | None = None) -> list[JsonDict]
```

List indexed documents grouped by source path.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register documentation query tools on the MCP server.

### Function `search_docs`

```python
search_docs(query: str, service: str | None = None, doc_type: str | None = None, limit: int = 5) -> list[JsonDict]
```

Semantic search across all indexed ContextUnity documentation.

## `contextunity.forge.lab.mcp.tools.ingestion`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/ingestion.py`

Ingestion & maintenance tools — smart indexing of documentation.

### Class `DiscoveredDoc`

```python
class DiscoveredDoc
```

### Class `RefreshStats`

```python
class RefreshStats
```

### Function `check_staleness`

```python
check_staleness() -> list[JsonDict]
```

Compare indexed docs vs filesystem to detect stale entries.

### Function `cleanup_stale`

```python
cleanup_stale(dry_run: bool = True) -> JsonDict
```

Remove vectors from Brain for deleted or moved source files.

### Function `refresh_docs`

```python
refresh_docs(service: str | None = None, force: bool = False) -> RefreshStats
```

Smart scan & re-index changed documentation.

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register ingestion tools on the MCP server.

## `contextunity.forge.lab.mcp.tools.schemas`

Path: `services/forge/src/contextunity/forge/lab/mcp/tools/schemas.py`

Shared schemas for contextunity.forge.lab tools.

### Class `CleanupResult`

```python
class CleanupResult
```

Result of a cleanup op.

### Class `CommandResult`

```python
class CommandResult
```

Result of a cmd exec.

### Class `DocItem`

```python
class DocItem
```

A doc item.

### Class `DocStats`

```python
class DocStats
```

Statistics about loaded documentation.

### Class `IngestionResult`

```python
class IngestionResult
```

Result of an ingestion op.

### Class `RuffToolResult`

```python
class RuffToolResult
```

Ruff linter MCP tool result.

### Class `ServiceFulldocResult`

```python
class ServiceFulldocResult
```

Fulldoc read result.

### Class `ServiceItem`

```python
class ServiceItem
```

Information about a ContextUnity service.

### Class `ServiceListing`

```python
class ServiceListing
```

Service dir listing entry.

### Class `ServiceStructureResult`

```python
class ServiceStructureResult
```

Directory tree for a service.

### Class `StalenessItem`

```python
class StalenessItem
```

A stale file record.

### Class `TestToolResult`

```python
class TestToolResult
```

Pytest MCP tool result.

## `contextunity.forge.mcp`

Path: `services/forge/src/contextunity/forge/mcp/__init__.py`

ContextForge mcp subpackage — unified FastMCP server (WS-2 + WS-3).

## `contextunity.forge.mcp.server`

Path: `services/forge/src/contextunity/forge/mcp/server.py`

ContextForge unified MCP server — Documentation, DevTools, and Forge read tools.

### Function `run`

```python
run(transport: str = 'stdio', *, port: int | None = None, host: str | None = None) -> None
```

Run the unified Forge MCP server.

## `contextunity.forge.mcp.tools`

Path: `services/forge/src/contextunity/forge/mcp/tools/__init__.py`

Forge MCP tool modules.

## `contextunity.forge.mcp.tools.observability`

Path: `services/forge/src/contextunity/forge/mcp/tools/observability.py`

Forge MCP observability tools — Brain Admin RPC wrappers (WS-3).

### Function `get_analytics_summary`

```python
get_analytics_summary(tenant_id: str | None = None, hours: int | None = 24) -> JsonDict
```

Rich analytics summary (AdminGetAnalyticsSummary).

### Function `get_cells`

```python
get_cells(tenant_id: str | None = None, kind: str | None = None, limit: int = 50) -> list[JsonDict]
```

List BrainCells (AdminGetCells).

### Function `get_filter_options`

```python
get_filter_options(tenant_id: str | None = None) -> JsonDict
```

Distinct filter values for admin UI dropdowns (AdminGetFilterOptions).

### Function `get_memory_layer_stats`

```python
get_memory_layer_stats(tenant_id: str | None = None) -> JsonDict
```

Memory layer statistics (AdminGetMemoryLayerStats).

### Function `get_system_analytics`

```python
get_system_analytics(tenant_id: str | None = None, hours: int | None = 24) -> JsonDict
```

Cheap system analytics aggregates (AdminGetSystemAnalytics).

### Function `get_trace_details`

```python
get_trace_details(trace_id: str) -> JsonDict | None
```

Get full trace details by ID (AdminGetTraceDetails).

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

List tenants visible to the admin token (ListTenants).

### Function `register`

```python
register(mcp: FastMCP) -> None
```

Register observability tools on the Forge MCP server.

### Function `search_episodes`

```python
search_episodes(tenant_id: str | None = None, user_id: str | None = None, session_id: str | None = None, hours: int | None = 24, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Search episodic events (AdminSearchEpisodes).

### Function `search_traces`

```python
search_traces(tenant_id: str | None = None, agent_id: str | None = None, hours: int | None = 24, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Search agent traces (AdminSearchTraces).

## `contextunity.forge.service`

Path: `services/forge/src/contextunity/forge/service/__init__.py`

ContextForge service subpackage — Admin gRPC servicer (WS-3).

## `contextunity.forge.store`

Path: `services/forge/src/contextunity/forge/store/__init__.py`

Forge-local SQLite stores (Agent configuration, etc.).

## `contextunity.forge.store.agents`

Path: `services/forge/src/contextunity/forge/store/agents.py`

SQLite-backed store for Agent configuration records.

### Class `AgentRecord`

```python
class AgentRecord
```

Agent configuration record.

### Class `AgentStore`

```python
class AgentStore
```

SQLite store for Agent records with thread-safe access.

### Function `default_store`

```python
default_store() -> AgentStore
```

Create a default AgentStore using the forge config data path.

## `contextunity.forge.store.agents.AgentStore`

Path: `services/forge/src/contextunity/forge/store/agents.py`

### Function `close`

```python
close() -> None
```

Close the database connection.

### Function `count`

```python
count(*, tenant_id: str | None = None, status: str | None = None) -> int
```

Count agents matching optional filters.

### Function `delete`

```python
delete(agent_id: str) -> bool
```

Delete an agent by ID.

### Function `get`

```python
get(agent_id: str) -> AgentRecord | None
```

Retrieve an agent by ID.

### Function `list`

```python
list(*, tenant_id: str | None = None, status: str | None = None, limit: int = 200, offset: int = 0) -> list[AgentRecord]
```

List agents with optional filtering.

### Function `tenants`

```python
tenants() -> list[str]
```

Get all distinct non-null tenant IDs, sorted.

### Function `upsert`

```python
upsert(record: AgentRecord) -> AgentRecord
```

Insert or update an agent record.


# ==========================================================================
# FILE: docs/reference/api/services-router.md
# ==========================================================================

# ContextRouter

Generated from Python AST and docstrings with Griffe.

Component: `services-router`
Package: `contextunity.router`
Code path: `services/router`
Role: Graph compiler/runtime, model/tool routing, federated execution, telemetry, privacy masking.

Modules: `379`
Public classes/functions/methods: `1028`

## `contextunity.router`

Path: `services/router/src/contextunity/router/__init__.py`

contextunity.router - Distributed AI routing layer.

## `contextunity.router.api`

Path: `services/router/src/contextunity/router/api/__init__.py`

Router HTTP/REST API module — Django views for webhook and admin endpoints.

## `contextunity.router.cli`

Path: `services/router/src/contextunity/router/cli/__init__.py`

CLI entrypoints.

## `contextunity.router.cli.__main__`

Path: `services/router/src/contextunity/router/cli/__main__.py`

Typer-enhanced CLI entrypoint for contextunity.router with beautiful error output.

## `contextunity.router.cli.app`

Path: `services/router/src/contextunity/router/cli/app.py`

Main Typer application root — registers all CLI subcommands (serve, local, token, etc.).

### Function `cli`

```python
cli(verbose: Annotated[bool, {'arguments': ["'--verbose'", "'-v'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Enable verbose logging'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, config_path: Annotated[Path | None, {'arguments': ["'--config'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to settings.toml'"}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'dir_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Bootstrap logging, suppress noisy libraries, and load layered config before any subcommand runs.

### Function `main`

```python
main() -> None
```

Main entrypoint.

## `contextunity.router.cli.commands`

Path: `services/router/src/contextunity/router/cli/commands/__init__.py`

Automatic CLI command discovery.

### Function `discover_builtin_commands`

```python
discover_builtin_commands() -> None
```

Discover and import all modules in the cli package to trigger registration.

## `contextunity.router.cli.models`

Path: `services/router/src/contextunity/router/cli/models.py`

Models CLI commands for testing and validation.

### Function `generate`

```python
generate(model: Annotated[str, {'arguments': ['...', {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Model key, e.g. vertex/gemini-2.5-flash'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], prompt: Annotated[str, {'arguments': ['...', {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Text prompt to send'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'Say hello in one short sentence.', stream: Annotated[bool, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Enable streaming output'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = True) -> None
```

Quick smoke test for an LLM model.

### Function `test_multimodal`

```python
test_multimodal(provider: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Test specific provider (default: all)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, modality: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'text, image, audio, video, or stream'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Run multimodal capability tests across LLM providers.

## `contextunity.router.cli.registry`

Path: `services/router/src/contextunity/router/cli/registry.py`

CLI command registry.

### Function `iter_commands`

```python
iter_commands() -> Iterator[tuple[str, | TyperCommand]]
```

Yield ``(name, app)`` pairs for all registered CLI command groups.

### Function `register_command`

```python
register_command(name: str, app: | TyperCommand) -> None
```

Add *app* to the global command map under *name* for later mounting by the CLI root.

## `contextunity.router.cli.serve`

Path: `services/router/src/contextunity/router/cli/serve.py`

CLI ``serve`` command — starts the ContextRouter gRPC server.

### Function `serve`

```python
serve()
```

Start the ContextRouter gRPC service.

## `contextunity.router.core`

Path: `services/router/src/contextunity/router/core/__init__.py`

Core framework primitives for contextunity.router.

## `contextunity.router.core.brain_token`

Path: `services/router/src/contextunity/router/core/brain_token.py`

Router → Brain service token factory.

### Function `get_brain_service_token`

```python
get_brain_service_token(*, allowed_tenants: Iterable[str]) -> ContextToken
```

Return a cached ContextToken for Router → Brain calls.

## `contextunity.router.core.config`

Path: `services/router/src/contextunity/router/core/config/__init__.py`

Modular configuration system for contextunity.router.

## `contextunity.router.core.config.main`

Path: `services/router/src/contextunity/router/core/config/main.py`

Main configuration class that combines all config modules.

### Class `RouterConfig`

```python
class RouterConfig
```

Main configuration class for contextunity.router.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> RouterConfig
```

Load router config through the unified config loader.

## `contextunity.router.core.config.models`

Path: `services/router/src/contextunity/router/core/config/models.py`

Model and LLM configuration — Pydantic schemas for provider selection, fallback chains, and response formats.

### Class `AutoExtractSettings`

```python
class AutoExtractSettings
```

Fire-and-forget conversation extraction rollout gate (Phase 3 M02).

### Class `LLMConfig`

```python
class LLMConfig
```

Provider-agnostic LLM request controls.

### Class `MemoryConfig`

```python
class MemoryConfig
```

Router-side memory rollout gates.

### Class `ModelSelector`

```python
class ModelSelector
```

Model selection + fallback for a single RAG component.

### Class `ModelsConfig`

```python
class ModelsConfig
```

Default model and embedding selection with optional fallback chain.

### Class `PrivacyConfig`

```python
class PrivacyConfig
```

Router-local privacy controls (PII session, encryption TTL).

### Class `RouterSection`

```python
class RouterSection
```

Router service instance configuration (tenants, feature flags, graph).

## `contextunity.router.core.config.providers`

Path: `services/router/src/contextunity/router/core/config/providers.py`

Provider configurations for external services.

### Class `AnthropicConfig`

```python
class AnthropicConfig
```

Anthropic API configuration (Claude models).

### Class `GeminiConfig`

```python
class GeminiConfig
```

Google AI Studio (Gemini) API configuration.

### Class `GoogleCSEConfig`

```python
class GoogleCSEConfig
```

Google Programmable Search Engine (CSE) configuration.

### Class `GroqConfig`

```python
class GroqConfig
```

Groq API configuration (LPU-accelerated inference).

### Class `HuggingFaceHubConfig`

```python
class HuggingFaceHubConfig
```

Hugging Face Inference API configuration.

### Class `InceptionConfig`

```python
class InceptionConfig
```

Inception Labs API configuration (Mercury-2 diffusion LLM).

### Class `LangfuseConfig`

```python
class LangfuseConfig
```

Langfuse observability platform configuration.

### Class `LocalOpenAIConfig`

```python
class LocalOpenAIConfig
```

Base URLs for local OpenAI-compatible servers.

### Class `OpenAIConfig`

```python
class OpenAIConfig
```

OpenAI API configuration (GPT and reasoning models).

### Class `OpenRouterConfig`

```python
class OpenRouterConfig
```

OpenRouter API configuration (multi-provider gateway).

### Class `PerplexityConfig`

```python
class PerplexityConfig
```

Perplexity API configuration (LLM with search).

### Class `PluginsConfig`

```python
class PluginsConfig
```

User plugin directories to scan eagerly (explicit opt-in).

### Class `PostgresConfig`

```python
class PostgresConfig
```

PostgreSQL connection and vector storage configuration.

### Class `RunPodConfig`

```python
class RunPodConfig
```

RunPod serverless endpoint configuration.

### Class `SerperConfig`

```python
class SerperConfig
```

Serper API configuration (Google Search).

### Class `VertexConfig`

```python
class VertexConfig
```

Google Cloud Vertex AI configuration (LLM and Discovery Engine).

## `contextunity.router.core.config.security`

Path: `services/router/src/contextunity/router/core/config/security.py`

Security configuration for contextunity.router.

### Class `SecurityConfig`

```python
class SecurityConfig
```

Security settings for contextunity.router.

### Class `SecurityPoliciesConfig`

```python
class SecurityPoliciesConfig
```

Security policies for data access control.

## `contextunity.router.core.context`

Path: `services/router/src/contextunity/router/core/context.py`

ContextVar-based runtime context for access tokens and provenance accumulation during graph execution.

### Function `append_provenance`

```python
append_provenance(item: str | tuple[str, ...]) -> None
```

Append a provenance step (node name, Shield path, or PII tag) to the active accumulator.

### Function `get_accumulated_provenance`

```python
get_accumulated_provenance() -> list[str | tuple[str, ...]]
```

Return a snapshot of all provenance entries collected in the current contextvar scope.

### Function `get_current_access_token`

```python
get_current_access_token() -> ContextToken | None
```

Return the active ``ContextToken`` from the ``_current_access_token`` contextvar, or ``None`` if unset.

### Function `init_provenance_accumulator`

```python
init_provenance_accumulator() -> Token[list[str | tuple[str, ...]] | None]
```

Set a fresh empty list into the ``_provenance_accumulator`` contextvar and return the reset token.

### Function `require_access_token`

```python
require_access_token() -> ContextToken
```

Get the current access token or raise SecurityError.

### Function `reset_current_access_token`

```python
reset_current_access_token(token_ref: Token[ContextToken | None]) -> None
```

Restore ``_current_access_token`` to its previous value via the contextvar reset token.

### Function `reset_provenance_accumulator`

```python
reset_provenance_accumulator(token_ref: Token[list[str | tuple[str, ...]] | None]) -> None
```

Restore ``_provenance_accumulator`` to its previous state via the contextvar reset token.

### Function `set_current_access_token`

```python
set_current_access_token(token: ContextToken) -> Token[ContextToken | None]
```

Set access token in current async context.

## `contextunity.router.core.exceptions`

Path: `services/router/src/contextunity/router/core/exceptions.py`

Exception hierarchy for contextunity.router.

### Class `ContextrouterError`

```python
class ContextrouterError
```

Base exception for contextunity.router.

### Class `RouterConnectorError`

```python
class RouterConnectorError
```

Data connector failure in router context.

### Class `RouterGraphBuilderError`

```python
class RouterGraphBuilderError
```

Graph compilation or validation failed.

### Class `RouterIntentDetectionError`

```python
class RouterIntentDetectionError
```

Intent classification failed.

### Class `RouterLLMError`

```python
class RouterLLMError
```

LLM invocation failed (model unavailable, rate-limited, malformed response).

### Class `RouterPIIError`

```python
class RouterPIIError
```

Privacy (PII/anonymization) service failure.

### Class `RouterPluginError`

```python
class RouterPluginError
```

Router plugin failed.

### Class `RouterRegistryError`

```python
class RouterRegistryError
```

Graph or agent registry operation failed.

### Class `RouterRetrievalError`

```python
class RouterRetrievalError
```

Knowledge retrieval pipeline failed.

### Class `RouterStorageError`

```python
class RouterStorageError
```

Storage/provider backend failure.

### Class `RouterStreamError`

```python
class RouterStreamError
```

Stream execution failed.

### Class `RouterToolTimeout`

```python
class RouterToolTimeout
```

Federated tool execution timed out.

### Class `RouterValidationError`

```python
class RouterValidationError
```

Input validation or configuration format failure.

## `contextunity.router.core.flow_manager`

Path: `services/router/src/contextunity/router/core/flow_manager.py`

Flow orchestration: Connector -> Transformer(s) -> Provider.

### Class `FlowConfig`

```python
class FlowConfig
```

Configuration for a specific data processing flow.

### Class `FlowManager`

```python
class FlowManager
```

Orchestrate a Connector → Transformer chain → Provider (sink) pipeline per ``FlowConfig``.

### Class `FlowResult`

```python
class FlowResult
```

Outcome of a flow execution — item count and per-item sink results.

## `contextunity.router.core.flow_manager.FlowManager`

Path: `services/router/src/contextunity/router/core/flow_manager.py`

### Function `run`

```python
run(flow: FlowConfig, *, token: ContextToken) -> FlowResult
```

Execute the connect → transform → sink pipeline for *flow* and return aggregated results.

## `contextunity.router.core.interfaces`

Path: `services/router/src/contextunity/router/core/interfaces.py`

Core interfaces (ABCs + Protocols).

### Class `BaseAgent`

```python
class BaseAgent
```

Base class for LangGraph nodes (strict: nodes are classes).

### Class `BaseProvider`

```python
class BaseProvider
```

Sinks: accept ContextUnit and persist/return it somewhere.

### Class `IRead`

```python
class IRead
```

Read interface for providers.

### Class `IWrite`

```python
class IWrite
```

Write interface for providers.

## `contextunity.router.core.interfaces.BaseAgent`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `process`

```python
process(state: GraphState) -> StateUpdate
```

Execute agent logic on the current graph state.

## `contextunity.router.core.interfaces.BaseProvider`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Persist a ContextUnit to the target storage.

## `contextunity.router.core.interfaces.IRead`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `read`

```python
read(query: str, *, limit: int = 5, filters: JsonDict | None = None) -> list[ContextUnit]
```

Retrieve ContextUnits matching a query.

## `contextunity.router.core.interfaces.IWrite`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `write`

```python
write(data: ContextUnit) -> None
```

Persist a ContextUnit to the underlying store.

## `contextunity.router.core.memory`

Path: `services/router/src/contextunity/router/core/memory.py`

Memory manager — orchestrates Semantic, Episodic, and Entity memory layers.

### Class `MemoryManager`

```python
class MemoryManager
```

Orchestrates Semantic, Episodic, and Entity memory layers.

## `contextunity.router.core.memory.MemoryManager`

Path: `services/router/src/contextunity/router/core/memory.py`

### Function `compile_context`

```python
compile_context(user_id: str, query: str, session_id: str | None = None, tenant_id: str = 'default') -> str
```

Assemble a system context block from multiple memory layers.

### Function `record_episode`

```python
record_episode(user_id: str, content: str, session_id: str, metadata: JsonDict | None = None, tenant_id: str = 'default') -> str
```

Persist a new interaction to episodic memory via Brain.

### Function `upsert_user_fact`

```python
upsert_user_fact(user_id: str, key: str, value: WireValue, confidence: float = 1.0, tenant_id: str = 'default') -> None
```

Store a persistent fact about the user as canonical BrainCell (cell_kind='user_fact').

## `contextunity.router.core.plugins`

Path: `services/router/src/contextunity/router/core/plugins.py`

Plugin manifest and context for contextunity.router plugin system.

### Class `PluginCapability`

```python
class PluginCapability
```

Capabilities a plugin can request.

### Class `PluginContext`

```python
class PluginContext
```

Mediated access to contextunity.router.services.

### Class `PluginManifest`

```python
class PluginManifest
```

Plugin manifest parsed from plugin.yaml.

### Function `get_loaded_plugins`

```python
get_loaded_plugins() -> dict[str, PluginContext]
```

Return all loaded plugins.

### Function `load_manifest`

```python
load_manifest(plugin_dir: Path) -> PluginManifest | None
```

Parse and validate ``plugin.yaml`` (or ``.yml``) from *plugin_dir*; return ``None`` if absent.

### Function `load_plugin`

```python
load_plugin(plugin_dir: Path) -> PluginContext | None
```

Load a plugin from a directory with manifest.

### Function `reset_plugins`

```python
reset_plugins() -> None
```

Reset the plugin registry (for testing).

## `contextunity.router.core.plugins.PluginContext`

Path: `services/router/src/contextunity/router/core/plugins.py`

### Function `register_connector`

```python
register_connector(name: str, cls: type[BaseConnector]) -> None
```

Register a connector class under *name* (requires the ``connectors`` capability).

### Function `register_graph`

```python
register_graph(name: str, builder: RunnableGraphFactory | ZeroArgGraphThunk) -> None
```

Register a graph builder under *name* (requires the ``graphs`` capability).

### Function `register_provider`

```python
register_provider(name: str, cls: type[BaseProvider]) -> None
```

Register a provider class under *name* (requires the ``providers`` capability).

### Function `register_tool`

```python
register_tool(tool_instance: BaseTool) -> None
```

Register a LangChain tool (requires the ``tools`` capability).

### Function `register_transformer`

```python
register_transformer(name: str, cls: type[BaseTransformer]) -> None
```

Register a transformer class under *name* (requires the ``transformers`` capability).

### Function `summary`

```python
summary() -> JsonDict
```

Return a summary of what this plugin registered.

## `contextunity.router.core.plugins.PluginManifest`

Path: `services/router/src/contextunity/router/core/plugins.py`

### Function `validate_entry_point`

```python
validate_entry_point(cls, v: str) -> str
```

Reject entry points with path traversal or non-``.py`` extensions.

## `contextunity.router.core.registry`

Path: `services/router/src/contextunity/router/core/registry.py`

Simplified registry system with factory pattern.

### Class `ComponentFactory`

```python
class ComponentFactory
```

Static factory resolving component names to instances via dynamic registries with built-in fallbacks.

### Class `ComponentFactoryFn`

```python
class ComponentFactoryFn
```

Dynamic plugin factory registered at import time (registry boundary).

### Class `Registry`

```python
class Registry
```

Key-value store for dynamic component hot-swapping.

### Class `ZeroArgGraphThunk`

```python
class ZeroArgGraphThunk
```

Legacy graph registration: bare ``def builder(): ...`` with no ``build()`` method.

### Function `as_runnable_graph_factory`

```python
as_runnable_graph_factory(builder: RunnableGraphFactory | ZeroArgGraphThunk) -> RunnableGraphFactory
```

Normalize registry entries to :class:`RunnableGraphFactory`.

### Function `register_agent`

```python
register_agent(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_agent', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_agent', 'name': 'BaseAgent'}}]}, type[BaseAgent]]
```

Decorator: register an agent class under *name* in ``agent_registry``.

### Function `register_connector`

```python
register_connector(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_connector', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_connector', 'name': 'BaseConnector'}}]}, type[BaseConnector]]
```

Decorator: register a connector class under *name* (accessible via ``select_connector``).

### Function `register_graph`

```python
register_graph(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'register_graph', 'name': 'RunnableGraphFactory'}, 'operator': '|', 'right': {'cls': 'ExprName', 'member': 'register_graph', 'name': 'ZeroArgGraphThunk'}}]}, RunnableGraphFactory]
```

Decorator: register a graph factory under *name* in ``graph_registry``.

### Function `register_provider`

```python
register_provider(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_provider', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_provider', 'name': 'BaseProvider'}}]}, type[BaseProvider]]
```

Decorator: register a storage provider class under *name* (accessible via ``select_provider``).

### Function `register_transformer`

```python
register_transformer(name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_transformer', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_transformer', 'name': 'BaseTransformer'}}]}, type[BaseTransformer]]
```

Decorator: register a transformer class under *name* (accessible via ``select_transformer``).

### Function `scan`

```python
scan(plugin_dir: Path) -> list[PluginContext]
```

Scan a directory for manifest-based plugins.

### Function `select_connector`

```python
select_connector(name: str, kwargs: object = {}) -> BaseConnector
```

Instantiate a connector: check the dynamic registry first, fall back to ``ComponentFactory``.

### Function `select_provider`

```python
select_provider(name: str, kwargs: object = {}) -> BaseProvider
```

Instantiate a provider: check the dynamic registry first, fall back to ``ComponentFactory``.

### Function `select_transformer`

```python
select_transformer(name: str, kwargs: object = {}) -> BaseTransformer
```

Instantiate a transformer: check the dynamic registry first, fall back to ``ComponentFactory``.

## `contextunity.router.core.registry.ComponentFactory`

Path: `services/router/src/contextunity/router/core/registry.py`

### Function `bind_connector`

```python
bind_connector(cls, name: str, connector_cls: type[BaseConnector]) -> None
```

Register a connector class for dynamic resolution.

### Function `bind_provider`

```python
bind_provider(cls, name: str, provider_cls: type[BaseProvider]) -> None
```

Register a provider class for dynamic resolution.

### Function `bind_transformer`

```python
bind_transformer(cls, name: str, transformer_cls: type[BaseTransformer]) -> None
```

Register a transformer class for dynamic resolution.

### Function `create_connector`

```python
create_connector(name: str, kwargs: object = {}) -> BaseConnector
```

Instantiate a data connector by *name*, checking dynamic factories first, then built-in fallbacks.

### Function `create_provider`

```python
create_provider(name: str, kwargs: object = {}) -> BaseProvider
```

Instantiate a storage provider by *name*, checking dynamic factories first, then built-in fallbacks.

### Function `create_transformer`

```python
create_transformer(name: str, kwargs: object = {}) -> BaseTransformer
```

Instantiate a transformer by *name*, checking dynamic factories first, then built-in fallbacks.

## `contextunity.router.core.registry.Registry`

Path: `services/router/src/contextunity/router/core/registry.py`

### Function `get`

```python
get(key: str) -> _VT
```

Look up *key*. Raises ``KeyError`` on miss.

### Function `has`

```python
has(key: str) -> bool
```

Return ``True`` if *key* is registered.

### Function `list_keys`

```python
list_keys() -> list[str]
```

List all available keys in the registry.

### Function `register`

```python
register(key: str, value: _VT, *, overwrite: bool = False) -> None
```

Add *value* under *key*. Raises ``KeyError`` if already registered and *overwrite* is ``False``.

### Function `unregister`

```python
unregister(key: str) -> bool
```

Remove *key* from the registry; return ``True`` if it was present.

## `contextunity.router.core.types`

Path: `services/router/src/contextunity/router/core/types.py`

Shared, vendor-neutral types used across contextunity.router.

### Class `QueryPayload`

```python
class QueryPayload
```

Generic structured query payload for custom retrievers/providers.

### Class `SqlQuery`

```python
class SqlQuery
```

A structured SQL query.

### Class `TextQuery`

```python
class TextQuery
```

A plain text query.

### Class `UserCtx`

```python
class UserCtx
```

Authenticated user context passed from host apps (api/telegram) to the brain.

### Function `normalize_query`

```python
normalize_query(query: object) -> tuple[str, JsonDict | None]
```

Normalize QueryLike into `(query_text, extra_filters)` without breaking IRead/IWrite.

## `contextunity.router.cortex`

Path: `services/router/src/contextunity/router/cortex/__init__.py`

RAG cortex - LangGraph agent implementation.

## `contextunity.router.cortex.builder`

Path: `services/router/src/contextunity/router/cortex/builder.py`

Graph Dispatcher — Centralized Selection and Registry for LangGraph Topologies.

### Function `build_graph`

```python
build_graph(graph_name: str | None = None) -> _AnyGraph
```

Resolve, load, and build an uncompiled StateGraph configuration.

### Function `compile_graph`

```python
compile_graph(graph_name: str | None = None) -> _AnyCompiled
```

Compile the resolved StateGraph and cache the compiled result.

### Function `reset_graph`

```python
reset_graph() -> None
```

Reset the module-level compiled graph cache.

## `contextunity.router.cortex.checkpoint_guards`

Path: `services/router/src/contextunity/router/cortex/checkpoint_guards.py`

LangGraph checkpoint shape guards for untrusted persistence payloads.

## `contextunity.router.cortex.config_resolution`

Path: `services/router/src/contextunity/router/cortex/config_resolution.py`

Node-level config lookup from registered project configs — linear scan by node name.

### Class `GraphRuntimeConfig`

```python
class GraphRuntimeConfig
```

Merged graph-level runtime settings from registered graph entries.

### Function `get_graph_runtime_config`

```python
get_graph_runtime_config(project_config: RegisteredProjectConfig) -> GraphRuntimeConfig
```

Merge graph-level runtime config blobs from all registered graph entries.

### Function `get_node_attr`

```python
get_node_attr(project_config: RegisteredProjectConfig, node_name: str, attr: str, default: object = None) -> object
```

Return ``get_node_config(…)[attr]`` with a *default* fallback.

### Function `get_node_config`

```python
get_node_config(project_config: RegisteredProjectConfig, node_name: str) -> CompilerNodeSpec
```

Scan denormalized ``project_config["nodes"]`` for *node_name*.

### Function `get_node_manifest_config`

```python
get_node_manifest_config(state: GraphState, node_name: str) -> CompilerNodeSpec
```

Extract node config from ``state["metadata"]["project_config"]`` — convenience wrapper for node executors.

### Function `make_shield_path`

```python
make_shield_path(node_name: str) -> str
```

Return the Shield secret subpath for a node's LLM API key (e.g. ``"node_name/model_secret_ref"``).

### Function `metadata_project_config`

```python
metadata_project_config(state: GraphState) -> RegisteredProjectConfig
```

Return ``state.metadata.project_config`` when execution injected L4 config.

### Function `metadata_project_id`

```python
metadata_project_id(state: GraphState) -> str
```

Return the trusted project id injected in runtime project config.

## `contextunity.router.cortex.core_state`

Path: `services/router/src/contextunity/router/cortex/core_state.py`

LangGraph state message extraction — last-user-query lookup for node executors.

### Function `get_last_user_query`

```python
get_last_user_query(messages: Sequence[BaseMessage]) -> str
```

Walk *messages* in reverse and return the text of the last user message.

## `contextunity.router.cortex.dispatcher`

Path: `services/router/src/contextunity/router/cortex/dispatcher.py`

Runner entrypoint for the dispatcher agent.

### Function `invoke_dispatcher`

```python
invoke_dispatcher(messages: Sequence[BaseMessage] | list[MessageDict], tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None, access_token: ContextToken | None = None) -> DispatcherState
```

Invoke the dispatcher agent synchronously to obtain the final execution state.

### Function `stream_dispatcher`

```python
stream_dispatcher(messages: Sequence[BaseMessage] | list[MessageDict], tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None, access_token: ContextToken | None = None) -> AsyncIterator[StateUpdate]
```

Stream execution updates and events from the dispatcher agent.

## `contextunity.router.cortex.dispatcher_agent`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/__init__.py`

Dispatcher Agent Graph — always-active agent with all tools connected.

## `contextunity.router.cortex.dispatcher_agent.builder`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/builder.py`

Builder for the dispatcher agent graph.

### Function `build_dispatcher_graph`

```python
build_dispatcher_graph() -> CortexGraph[DispatcherState]
```

Build the dispatcher agent graph with security guard and all tools.

### Function `compile_dispatcher_graph`

```python
compile_dispatcher_graph(checkpointer: BaseCheckpointSaver[str] | None = None) -> RunnableGraph
```

Build and compile the dispatcher graph, optionally attaching a *checkpointer* for state persistence.

## `contextunity.router.cortex.dispatcher_agent.llm_tool_binding`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/llm_tool_binding.py`

Protocol bridge: router ``BaseModel`` LLMs expose LangChain ``bind_tools`` / ``ainvoke``.

### Class `LLMWithToolBind`

```python
class LLMWithToolBind
```

LLM surface used by dispatcher ``agent_node`` (implemented by LangChain-backed providers).

### Class `RunnableToolBinding`

```python
class RunnableToolBinding
```

Return type of ``bind_tools`` — LangChain runnable with async invoke.

## `contextunity.router.cortex.dispatcher_agent.llm_tool_binding.LLMWithToolBind`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/llm_tool_binding.py`

### Function `bind_tools`

```python
bind_tools(tools: Sequence[BaseTool]) -> RunnableToolBinding
```

Bind a sequence of tools to the LLM for function-calling.

## `contextunity.router.cortex.dispatcher_agent.llm_tool_binding.RunnableToolBinding`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/llm_tool_binding.py`

### Function `ainvoke`

```python
ainvoke(input: object, kwargs: object = {}) -> object
```

Asynchronously invoke the LLM with bound tools.

## `contextunity.router.cortex.dispatcher_agent.nodes`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/__init__.py`

Dispatcher agent graph nodes -- planning, execution, and observation steps for the meta-agent.

## `contextunity.router.cortex.dispatcher_agent.nodes.agent`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/agent.py`

Agent node — LLM reasoning with tool binding.

### Function `agent_node`

```python
agent_node(state: GraphState, config: RunnableConfig) -> StateUpdate
```

LLM reasoning node — decides which tools to use.

## `contextunity.router.cortex.dispatcher_agent.nodes.security`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/security.py`

Security guard node — enforces tool access control.

### Function `security_guard_node`

```python
security_guard_node(state: GraphState, config: RunnableConfig) -> StateUpdate
```

Check requested tool calls against discovery, permissions, and risk policy.

## `contextunity.router.cortex.dispatcher_agent.nodes.tools`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/tools.py`

Dispatcher tool execution node — runs approved tool calls inside secure_node.

### Function `tools_executor_node`

```python
tools_executor_node(state: GraphState, config: RunnableConfig) -> StateUpdate
```

Execute tool calls from the last agent message using LangGraph ToolNode.

## `contextunity.router.cortex.dispatcher_agent.nodes.trace`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/trace.py`

Trace reflection node — logs execution timeline to Brain.

### Function `reflect_dispatcher`

```python
reflect_dispatcher(state: GraphState, config: RunnableConfig) -> StateUpdate
```

Log a detailed execution trace at the end of the dispatcher flow.

## `contextunity.router.cortex.dispatcher_agent.prompts`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/prompts.py`

System prompt for the dispatcher agent -- orchestrates multi-graph routing and tool delegation.

## `contextunity.router.cortex.dispatcher_agent.routing`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/routing.py`

Routing functions for dispatcher agent graph edges.

### Function `should_continue`

```python
should_continue(state: GraphState) -> Literal['tools', 'end']
```

Decide whether to continue tool execution or end.

### Function `should_execute_tools`

```python
should_execute_tools(state: GraphState) -> Literal['execute', 'blocked', 'end']
```

Decide whether to execute tools or handle security violations.

## `contextunity.router.cortex.dispatcher_agent.tool_resolution`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/tool_resolution.py`

Shared dispatcher tool allow-list resolution for agent and tools nodes.

### Function `dispatcher_available_tools_for_state`

```python
dispatcher_available_tools_for_state(state: GraphState) -> list[BaseTool]
```

Resolve tools visible to the trusted project on dispatcher state.

### Function `dispatcher_tools_for_state`

```python
dispatcher_tools_for_state(state: GraphState) -> list[BaseTool]
```

Resolve executable tools from ``allowed_tools`` on dispatcher state.

## `contextunity.router.cortex.dispatcher_agent.types`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/types.py`

Dispatcher agent graph state types.

### Class `DispatcherState`

```python
class DispatcherState
```

Full dispatcher state — all fields required.

### Function `is_dispatcher_state`

```python
is_dispatcher_state(value: object) -> TypeGuard[DispatcherState]
```

Return whether ``value`` is a complete, well-typed dispatcher graph state.

### Function `make_dispatcher_state`

```python
make_dispatcher_state(*, messages: Sequence[BaseMessage], access_token: ContextToken, tenant_id: str, session_id: str, platform: str, trace_id: str, max_iterations: int, allowed_tools: list[str], denied_tools: list[str], metadata: ExecutionMetadata | None = None) -> DispatcherState
```

Create a fully initialized ``DispatcherState`` with zero-value defaults.

### Function `validated_dispatcher_stream_event`

```python
validated_dispatcher_stream_event(event: object) -> StateUpdate
```

Validate a LangGraph stream chunk and return it as a plain ``StateUpdate``.

## `contextunity.router.cortex.events`

Path: `services/router/src/contextunity/router/cortex/events.py`

Internal brain event types (host-neutral).

### Class `BrainEvent`

```python
class BrainEvent
```

A standardized, host-neutral telemetry event emitted during graph execution.

## `contextunity.router.cortex.graph_boundary`

Path: `services/router/src/contextunity/router/cortex/graph_boundary.py`

LangGraph vendor boundary — narrow Protocol surfaces for graph construction.

### Function `graph_add_typed_conditional_edges`

```python
graph_add_typed_conditional_edges(graph: _GraphConditionalRouter, source: str, path: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'graph_add_typed_conditional_edges', 'name': 'GraphState'}]}, Hashable | Sequence[Hashable]], path_map: Mapping[str, str]) -> None
```

Add conditional routing through the vendor boundary.

### Function `graph_add_typed_node`

```python
graph_add_typed_node(graph: _GraphNodeAdder, node: str, action: NodeFunc | Runnable[object, object]) -> None
```

Add a named node through the vendor boundary.

### Function `graph_compile_typed`

```python
graph_compile_typed(graph: _GraphCompiler, checkpointer: BaseCheckpointSaver[str] | None = None) -> RunnableGraph
```

Compile a graph through the vendor boundary.

## `contextunity.router.cortex.graphs`

Path: `services/router/src/contextunity/router/cortex/graphs/__init__.py`

Compiled and legacy graph entrypoints outside the YAML compiler.

## `contextunity.router.cortex.graphs.self_healing`

Path: `services/router/src/contextunity/router/cortex/graphs/self_healing.py`

Self-healing graph entrypoint (stub until YAML compiler template lands).

### Class `SelfHealingGraph`

```python
class SelfHealingGraph
```

Minimal invoke surface used by View notification handler.

### Function `build_self_healing_graph`

```python
build_self_healing_graph() -> SelfHealingGraph
```

Return the self-healing runnable graph.

## `contextunity.router.cortex.graphs.self_healing.SelfHealingGraph`

Path: `services/router/src/contextunity/router/cortex/graphs/self_healing.py`

### Function `ainvoke`

```python
ainvoke(state: ContextUnitPayload) -> ContextUnitPayload
```

## `contextunity.router.cortex.memory`

Path: `services/router/src/contextunity/router/cortex/memory/__init__.py`

Router-side memory workflows (Phase 3 auto-extract).

## `contextunity.router.cortex.memory.auto_extract`

Path: `services/router/src/contextunity/router/cortex/memory/auto_extract.py`

Fire-and-forget auto-extract of BrainCells from conversations (Phase 3 M02).

### Class `AutoExtractJob`

```python
class AutoExtractJob
```

### Class `CandidateExtractor`

```python
class CandidateExtractor
```

### Class `ConversationMessage`

```python
class ConversationMessage
```

### Class `ExtractedCellCandidate`

```python
class ExtractedCellCandidate
```

### Function `compute_content_hash`

```python
compute_content_hash(*, tenant_id: str, user_id: str, content: str) -> str
```

Per-candidate idempotency hash.

### Function `compute_conversation_hash`

```python
compute_conversation_hash(messages: list[ConversationMessage]) -> str
```

Stable hash for cooldown and idempotency keys.

### Function `drain_auto_extract_background_tasks`

```python
drain_auto_extract_background_tasks() -> None
```

Await in-flight auto-extract background tasks (tests only).

### Function `enqueue_embedding_enrichment`

```python
enqueue_embedding_enrichment(*, cell_id: str, tenant_id: str) -> None
```

Queue async embedding enrichment without blocking the extract write path.

### Function `extract_candidates`

```python
extract_candidates(messages: list[ConversationMessage], *, model_id: str, tenant_id: str, user_id: str, episode_id: str, extractor: CandidateExtractor | None = None) -> list[ExtractedCellCandidate]
```

Extract candidate BrainCells from a conversation transcript.

### Function `maybe_schedule_auto_extract`

```python
maybe_schedule_auto_extract(*, state: GraphState, episode_id: str) -> None
```

Schedule fire-and-forget extraction after a successful memory save.

### Function `reset_auto_extract_cooldowns`

```python
reset_auto_extract_cooldowns() -> None
```

Clear in-process cooldown state (tests only).

### Function `run_auto_extract`

```python
run_auto_extract(job: AutoExtractJob, *, access_token: ContextToken, brain_client: BrainClientProtocol | None = None, extractor: CandidateExtractor | None = None) -> dict[str, object]
```

Execute one auto-extract job and persist accepted BrainCells.

## `contextunity.router.cortex.memory.model_catalog`

Path: `services/router/src/contextunity/router/cortex/memory/model_catalog.py`

Minimal model catalog loader for Phase 3 M02 extraction (M05 expands this).

### Class `ModelCatalogEntry`

```python
class ModelCatalogEntry
```

### Function `estimate_cost_usd`

```python
estimate_cost_usd(entry: ModelCatalogEntry, *, input_tokens: int = 500, output_tokens: int = 200) -> float
```

### Function `load_model_catalog`

```python
load_model_catalog(path: str | Path) -> list[ModelCatalogEntry]
```

Load a versioned ``models.yml`` catalog for deterministic tests.

### Function `select_cheapest_extract_model`

```python
select_cheapest_extract_model(catalog: list[ModelCatalogEntry], *, max_cost_usd: float, pinned_model: str | None = None) -> ModelCatalogEntry | None
```

Pick the cheapest catalog row that supports extraction within budget.

## `contextunity.router.cortex.memory.policy`

Path: `services/router/src/contextunity/router/cortex/memory/policy.py`

PII and policy gates for auto-extracted BrainCell candidates.

### Class `PolicyVerdict`

```python
class PolicyVerdict
```

### Function `contains_pii`

```python
contains_pii(text: str) -> bool
```

Return True when obvious PII patterns are present in candidate content.

### Function `policy_filter_candidate`

```python
policy_filter_candidate(*, content: str, tenant_id: str, source_tenant_id: str | None = None) -> PolicyVerdict
```

Apply durable-write policy before upserting an auto-extracted BrainCell.

## `contextunity.router.cortex.node_observation`

Path: `services/router/src/contextunity/router/cortex/node_observation.py`

Typed post-node execution observations for BrainSynapse evidence.

### Class `NodeExecutionObservation`

```python
class NodeExecutionObservation
```

Canonical Router node-completion evidence recorded as a BrainSynapse.

### Function `build_node_execution_observation`

```python
build_node_execution_observation(*, node_name: str, node_spec: CompilerNodeSpec, state: GraphState, token: ContextToken, started_at: float, result: StateUpdate | None, error: BaseException | None) -> NodeExecutionObservation
```

Build sanitized, bounded evidence for a completed secure-node execution.

### Function `is_node_role`

```python
is_node_role(value: object) -> TypeGuard[NodeRole]
```

## `contextunity.router.cortex.prompt_source`

Path: `services/router/src/contextunity/router/cortex/prompt_source.py`

Runtime prompt resolution for Router node executors.

### Function `project_uses_shield_prompts`

```python
project_uses_shield_prompts(project_config: RegisteredProjectConfig) -> bool
```

Return true only when the registered project manifest enables Shield.

### Function `resolve_node_prompt`

```python
resolve_node_prompt(state: GraphState, node_name: str, fallback_prompt: object = None) -> str | None
```

Resolve a node prompt from Shield when enabled, otherwise from manifest config.

### Function `shield_prompt_path`

```python
shield_prompt_path(project_id: str, node_name: str) -> str
```

Return the canonical Shield path for a node prompt.

## `contextunity.router.cortex.secure_node`

Path: `services/router/src/contextunity/router/cortex/secure_node.py`

Capability stripping wrapper for LangGraph nodes.

### Function `make_secure_node`

```python
make_secure_node(node_name: str, node_func: NodeFunc, node_spec: CompilerNodeSpec | None = None, *, requires_llm: bool = True, prompt_signature: str | None = None, _schema_tools: list[str] | None = None, execute_tools: list[str] | None = None, service_scopes: list[str] | None = None, pass_through_token: bool = False) -> NodeFunc
```

Wrap a LangGraph node to enforce strict capability stripping and security invariants.

## `contextunity.router.cortex.services`

Path: `services/router/src/contextunity/router/cortex/services/__init__.py`

Brain services for runtime knowledge access.

## `contextunity.router.cortex.services.cache`

Path: `services/router/src/contextunity/router/cortex/services/cache.py`

In-memory cache for dispatcher agent settings, sessions, and query results.

### Class `CacheEntry`

```python
class CacheEntry
```

A single cache entry wrapping a value with an optional time-to-live.

### Class `InMemoryCache`

```python
class InMemoryCache
```

In-memory cache with optional Redis backing.

### Function `get_query_cache`

```python
get_query_cache() -> InMemoryCache
```

Get or create the singleton cache instance for query result caching.

### Function `get_session_cache`

```python
get_session_cache() -> InMemoryCache
```

Get or create the singleton cache instance for session state.

### Function `get_settings_cache`

```python
get_settings_cache() -> InMemoryCache
```

Get or create the singleton cache instance for agent/dispatcher settings.

### Function `make_query_cache_key`

```python
make_query_cache_key(query: str, tenant_id: str | None = None) -> str
```

Build a deterministic cache key from a query string and optional tenant.

### Function `make_session_cache_key`

```python
make_session_cache_key(session_id: str, tenant_id: str | None = None) -> str
```

Build a cache key for session data.

### Function `make_settings_cache_key`

```python
make_settings_cache_key(setting_name: str, tenant_id: str | None = None) -> str
```

Build a cache key for a named configuration setting.

## `contextunity.router.cortex.services.cache.CacheEntry`

Path: `services/router/src/contextunity/router/cortex/services/cache.py`

### Function `is_expired`

```python
is_expired() -> bool
```

Check whether the entry has exceeded its TTL.

## `contextunity.router.cortex.services.cache.InMemoryCache`

Path: `services/router/src/contextunity/router/cortex/services/cache.py`

### Function `cleanup_expired`

```python
cleanup_expired() -> None
```

Scan and remove all expired entries from the in-memory cache.

### Function `clear`

```python
clear() -> None
```

Clear all entries from the in-memory cache (does not affect Redis).

### Function `delete`

```python
delete(key: str) -> None
```

Remove a key from both in-memory and Redis caches.

### Function `get`

```python
get(key: str) -> JsonValue | None
```

Retrieve a value by key, checking in-memory cache first, then Redis.

### Function `set`

```python
set(key: str, value: JsonValue, ttl_seconds: int | None = None) -> None
```

Store a value in both the in-memory cache and the Redis backing store.

## `contextunity.router.cortex.services.dispatcher`

Path: `services/router/src/contextunity/router/cortex/services/dispatcher.py`

Background service for always-active dispatcher agent.

### Class `DispatcherService`

```python
class DispatcherService
```

Always-active dispatcher agent service.

### Function `get_dispatcher_service`

```python
get_dispatcher_service() -> DispatcherService
```

Get or create the singleton dispatcher service.

### Function `reset_dispatcher_service`

```python
reset_dispatcher_service() -> None
```

Reset and destroy the singleton dispatcher service.

## `contextunity.router.cortex.services.dispatcher.DispatcherService`

Path: `services/router/src/contextunity/router/cortex/services/dispatcher.py`

### Function `invoke`

```python
invoke(messages: Sequence[BaseMessage], *, access_token: ContextToken, tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None) -> DispatcherState
```

Invoke the dispatcher agent.

### Function `reset`

```python
reset() -> None
```

Reset the compiled graph, forcing recompilation on next use.

### Function `stream`

```python
stream(messages: Sequence[BaseMessage], *, access_token: ContextToken, tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None) -> AsyncIterator[StateUpdate]
```

Stream results from the dispatcher agent.

## `contextunity.router.cortex.services.graph`

Path: `services/router/src/contextunity/router/cortex/services/graph/__init__.py`

Graph Manager Service for runtime knowledge graph access.

### Function `get_graph_service`

```python
get_graph_service(graph_path: Path | None = None, taxonomy_path: Path | None = None, ontology_path: Path | None = None) -> GraphService
```

Get or create the singleton GraphService instance.

### Function `reset_graph_service`

```python
reset_graph_service() -> None
```

Reset the singleton (mainly for testing).

## `contextunity.router.cortex.services.graph.local`

Path: `services/router/src/contextunity/router/cortex/services/graph/local.py`

GraphService - file-based knowledge graph access.

### Class `GraphService`

```python
class GraphService
```

Singleton service for knowledge graph access at runtime.

### Function `load_graph_secure`

```python
load_graph_secure(file_path: Path, hash_file_path: Path | None = None) -> [str]
```

Fallback implementation if contextunity.brain is not available.

## `contextunity.router.cortex.services.graph.local.GraphService`

Path: `services/router/src/contextunity/router/cortex/services/graph/local.py`

### Function `get_all_categories`

```python
get_all_categories() -> list[str]
```

Return all taxonomy category names.

### Function `get_canonical_map`

```python
get_canonical_map() -> dict[str, str]
```

Return the synonym-to-canonical-term mapping from the taxonomy.

### Function `get_category_for_concept`

```python
get_category_for_concept(concept: str) -> str | None
```

Resolve a concept to its taxonomy category.

### Function `get_context`

```python
get_context(concept: str) -> str
```

Get a compact graph context string for a single concept.

### Function `get_context_for_concepts`

```python
get_context_for_concepts(concepts: list[str]) -> str
```

Get graph context for multiple concepts in a single call.

### Function `get_facts`

```python
get_facts(concepts: list[str]) -> list[str]
```

Extract explicit relationship facts for a list of concepts.

## `contextunity.router.cortex.services.graph.postgres`

Path: `services/router/src/contextunity/router/cortex/services/graph/postgres.py`

PostgresGraphService - Postgres-backed knowledge graph access.

### Class `PostgresGraphService`

```python
class PostgresGraphService
```

PostgreSQL-backed knowledge graph service.

## `contextunity.router.cortex.services.graph.postgres.PostgresGraphService`

Path: `services/router/src/contextunity/router/cortex/services/graph/postgres.py`

### Function `get_facts`

```python
get_facts(concepts: list[str]) -> list[str]
```

Retrieve relationship facts from the PostgreSQL knowledge graph.

## `contextunity.router.cortex.services.graph.tenant_context`

Path: `services/router/src/contextunity/router/cortex/services/graph/tenant_context.py`

Request-scoped tenant id for Postgres-backed graph reads.

### Function `get_request_tenant_id`

```python
get_request_tenant_id() -> str | None
```

Return the request-scoped tenant id when set.

### Function `set_request_tenant_id`

```python
set_request_tenant_id(tenant_id: str) -> None
```

Bind the active tenant for the current async/thread context.

## `contextunity.router.cortex.services.redis_saver`

Path: `services/router/src/contextunity/router/cortex/services/redis_saver.py`

Redis-based checkpoint saver for LangGraph.

### Class `RedisCheckpointSaver`

```python
class RedisCheckpointSaver
```

Redis-based checkpoint saver for LangGraph state persistence.

## `contextunity.router.cortex.services.redis_saver.RedisCheckpointSaver`

Path: `services/router/src/contextunity/router/cortex/services/redis_saver.py`

### Function `aget_tuple`

```python
aget_tuple(config: RunnableConfig) -> CheckpointTuple | None
```

Fetch the latest checkpoint tuple for a thread from Redis.

### Function `alist`

```python
alist(config: RunnableConfig | None, *, filter: dict[str, object] | None = None, before: RunnableConfig | None = None, limit: int | None = None) -> AsyncIterator[CheckpointTuple]
```

List available checkpoints. Returns only the current checkpoint (minimal implementation).

### Function `aput`

```python
aput(config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata, new_versions: ChannelVersions) -> RunnableConfig
```

Persist a checkpoint to Redis with the configured TTL.

### Function `aput_writes`

```python
aput_writes(config: RunnableConfig, writes: Sequence[tuple[str, object]], task_id: str, task_path: str = '') -> None
```

Append intermediate channel writes to a checkpoint's pending writes in Redis.

## `contextunity.router.cortex.shadower`

Path: `services/router/src/contextunity/router/cortex/shadower/__init__.py`

contextunity.router Privacy — PII anonymization and persona engine.

## `contextunity.router.cortex.shadower.anonymizer`

Path: `services/router/src/contextunity/router/cortex/shadower/anonymizer.py`

contextunity.router.cortex.shadower Anonymizer — the core privacy proxy pipeline.

### Class `AnonymizationResult`

```python
class AnonymizationResult
```

Result of an anonymization or deanonymization operation.

### Class `Anonymizer`

```python
class Anonymizer
```

Privacy proxy that masks PII before LLM calls and restores it after.

## `contextunity.router.cortex.shadower.anonymizer.Anonymizer`

Path: `services/router/src/contextunity/router/cortex/shadower/anonymizer.py`

### Function `anonymize`

```python
anonymize(text: str) -> AnonymizationResult
```

Mask PII in text before sending to an external LLM.

### Function `anonymize_dict`

```python
anonymize_dict(data: dict[str, object]) -> dict[str, object]
```

Mask PII in a dictionary (e.g. ContextUnit payload).

### Function `deanonymize`

```python
deanonymize(text: str) -> str
```

Restore PII in LLM response text.

### Function `get_stats`

```python
get_stats() -> dict[str, int]
```

Return cumulative anonymization statistics for this session.

### Function `reset`

```python
reset() -> None
```

Clear all stored mappings and stats. Useful for testing.

## `contextunity.router.cortex.shadower.masking`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/__init__.py`

Router Privacy Masking — PII masking gateway (business-agnostic).

## `contextunity.router.cortex.shadower.masking.config`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/config.py`

Masking configuration — business-agnostic entity rules.

### Class `EntityRule`

```python
class EntityRule
```

Rule for a single entity type.

### Class `MaskingConfig`

```python
class MaskingConfig
```

Configuration for PII masking.

## `contextunity.router.cortex.shadower.masking.config.EntityRule`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/config.py`

### Function `compiled_pattern`

```python
compiled_pattern() -> [str] | None
```

Return compiled regex if pattern is set.

## `contextunity.router.cortex.shadower.masking.config.MaskingConfig`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/config.py`

### Function `from_yaml`

```python
from_yaml(cls, path: str | Path) -> MaskingConfig
```

Load configuration from a YAML file.

## `contextunity.router.cortex.shadower.masking.contracts`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/contracts.py`

Runtime-checked contracts for optional masking dependencies.

### Class `PandasFrameLike`

```python
class PandasFrameLike
```

Minimal pandas DataFrame interface used by masking and scanning utilities.

### Class `PandasSeriesLike`

```python
class PandasSeriesLike
```

Minimal pandas Series interface used by masking and scanning utilities.

### Class `PresidioAnalyzerLike`

```python
class PresidioAnalyzerLike
```

Minimal Presidio AnalyzerEngine interface used by the PII scanner.

### Class `PresidioResultLike`

```python
class PresidioResultLike
```

Minimal interface matching a Presidio AnalyzerEngine recognition result.

### Function `as_pandas_frame`

```python
as_pandas_frame(df: object) -> PandasFrameLike
```

Validate that an object is a pandas DataFrame and cast it to our protocol.

### Function `load_presidio_analyzer`

```python
load_presidio_analyzer() -> PresidioAnalyzerLike
```

Import ``presidio_analyzer`` at runtime and return a fresh ``AnalyzerEngine`` instance.

## `contextunity.router.cortex.shadower.masking.contracts.PandasFrameLike`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/contracts.py`

### Function `copy`

```python
copy() -> PandasFrameLike
```

Create a deep copy of this dataframe.

### Function `drop`

```python
drop(*, columns: list[str]) -> PandasFrameLike
```

Return a new dataframe with the specified columns dropped.

### Function `select_dtypes`

```python
select_dtypes(*, include: list[str]) -> PandasFrameLike
```

Select a subset of columns matching specified data types.

## `contextunity.router.cortex.shadower.masking.contracts.PandasSeriesLike`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/contracts.py`

### Function `apply`

```python
apply(func: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'apply', 'name': 'object'}]}, object]) -> PandasSeriesLike
```

Apply a function element-wise to the series values.

### Function `items`

```python
items() -> Iterable[tuple[object, object]]
```

Iterate over (index, value) tuples.

## `contextunity.router.cortex.shadower.masking.contracts.PresidioAnalyzerLike`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/contracts.py`

### Function `analyze`

```python
analyze(text: str, *, language: str) -> list[PresidioResultLike]
```

Analyze text to identify personally identifiable information (PII) entities.

## `contextunity.router.cortex.shadower.masking.defaults`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/defaults.py`

Default PII entity rules for contextunity.router.cortex.shadower.

## `contextunity.router.cortex.shadower.masking.encryption`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/encryption.py`

Encryption backends for real_value storage.

### Class `EncryptionBackend`

```python
class EncryptionBackend
```

Protocol defining the encryption contract for PII value storage.

### Class `EphemeralAES256Backend`

```python
class EphemeralAES256Backend
```

AES-256-GCM encryption with ephemeral keys stored ONLY in RAM.

### Class `FernetBackend`

```python
class FernetBackend
```

Production encryption using cryptography.fernet.

### Class `PlaintextBackend`

```python
class PlaintextBackend
```

Development/testing only — NO real encryption.

## `contextunity.router.cortex.shadower.masking.encryption.EncryptionBackend`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decrypt a ciphertext blob back to the original plaintext value.

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Encrypt a plaintext PII value into an opaque ciphertext blob.

## `contextunity.router.cortex.shadower.masking.encryption.EphemeralAES256Backend`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decrypt ciphertext by extracting the key_id prefix and looking up the key.

### Function `destroy_all_keys`

```python
destroy_all_keys() -> None
```

Wipe all keys from RAM. After this, NO decryption is possible.

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Encrypt plaintext with AES-256-GCM.

## `contextunity.router.cortex.shadower.masking.encryption.FernetBackend`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decrypt a Fernet token back to the original plaintext.

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Encrypt plaintext using Fernet (AES-128-CBC + HMAC-SHA256).

## `contextunity.router.cortex.shadower.masking.encryption.PlaintextBackend`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decode UTF-8 bytes back to string (no actual decryption).

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Return plaintext as UTF-8 bytes (no actual encryption).

## `contextunity.router.cortex.shadower.masking.masker`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/masker.py`

PIIMasker — mask PII in text and DataFrames.

### Class `PIIMasker`

```python
class PIIMasker
```

Mask PII values in text and DataFrames.

## `contextunity.router.cortex.shadower.masking.masker.PIIMasker`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/masker.py`

### Function `mask_dataframe`

```python
mask_dataframe(df: object) -> PandasFrameLike
```

Mask PII columns in a pandas DataFrame.

### Function `mask_dict`

```python
mask_dict(data: dict[str, object], column_rules: dict[str, EntityRule] | None = None) -> dict[str, object]
```

Mask PII values in a dict using column_rules.

### Function `mask_text`

```python
mask_text(text: str) -> str
```

Mask PII patterns in free text.

### Function `mask_value`

```python
mask_value(value: str, entity_type: str, prefix: str) -> str
```

Mask a single known PII value.

## `contextunity.router.cortex.shadower.masking.scanner`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/scanner.py`

PostMaskScanner — validates no PII leaked through masking.

### Class `PIILeak`

```python
class PIILeak
```

A detected PII leak in masked data.

### Class `PIILeakageError`

```python
class PIILeakageError
```

Raised when PII is detected in masked data.

### Class `PostMaskScanner`

```python
class PostMaskScanner
```

Scan masked data for residual PII.

## `contextunity.router.cortex.shadower.masking.scanner.PostMaskScanner`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/scanner.py`

### Function `scan_dataframe`

```python
scan_dataframe(df: object) -> list[PIILeak]
```

Scan all string columns of a masked DataFrame for residual PII.

### Function `scan_text`

```python
scan_text(text: str, source: str = 'text') -> list[PIILeak]
```

Scan free text for residual PII using both detection strategies.

## `contextunity.router.cortex.shadower.masking.store`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/store.py`

MappingStore — encrypted storage for PII ↔ token mappings.

### Class `MappingStore`

```python
class MappingStore
```

Encrypted storage for PII value ↔ token mappings.

## `contextunity.router.cortex.shadower.masking.store.MappingStore`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/store.py`

### Function `close`

```python
close() -> None
```

Close the database connection.

### Function `destroy_session`

```python
destroy_session() -> None
```

Permanently delete all mappings for this session.

### Function `get_all_real_values_hashed`

```python
get_all_real_values_hashed() -> set[str]
```

Return SHA-256 hashes of all real values in this session.

### Function `get_or_create_token`

```python
get_or_create_token(real_value: str, entity_type: str, prefix: str) -> str
```

Return existing token or create a new one. Consistent within session.

### Function `get_session_stats`

```python
get_session_stats() -> dict[str, int]
```

Return per-entity-type counts of masked values in this session.

### Function `log_audit`

```python
log_audit(operation: MaskingOperation, entity_counts: MaskingEntityCounts | None = None, rows_processed: int = 0, leaks_detected: int = 0, metadata: MaskingAuditMetadata | None = None) -> None
```

Write an entry to the ``shield_masking_audit`` table.

### Function `resolve_all_tokens`

```python
resolve_all_tokens(text: str) -> str
```

Find all masking tokens in text and replace them with real values.

### Function `resolve_token`

```python
resolve_token(token: str) -> str | None
```

Decrypt and return the real PII value for a masking token.

## `contextunity.router.cortex.shadower.masking.tokens`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/tokens.py`

Token generation strategies.

### Class `TokenGenerator`

```python
class TokenGenerator
```

Generate PII replacement tokens with configurable style.

## `contextunity.router.cortex.shadower.masking.tokens.TokenGenerator`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/tokens.py`

### Function `generate`

```python
generate(prefix: str) -> str
```

Generate a new token with the given prefix.

## `contextunity.router.cortex.shadower.masking.unmasker`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/unmasker.py`

PIIUnmasker — unmask PII tokens back to real values.

### Class `PIIUnmasker`

```python
class PIIUnmasker
```

Unmask PII tokens in LLM responses.

## `contextunity.router.cortex.shadower.masking.unmasker.PIIUnmasker`

Path: `services/router/src/contextunity/router/cortex/shadower/masking/unmasker.py`

### Function `has_tokens`

```python
has_tokens(text: str) -> bool
```

Check whether text contains any PII masking tokens.

### Function `unmask_dict`

```python
unmask_dict(data: dict[str, object]) -> dict[str, object]
```

Recursively unmask PII tokens in a dict.

### Function `unmask_list`

```python
unmask_list(data: list[object]) -> list[object]
```

Recursively unmask PII tokens in a list structure.

### Function `unmask_text`

```python
unmask_text(text: str) -> str
```

Find and replace all PII tokens in text with real values.

## `contextunity.router.cortex.shadower.persona`

Path: `services/router/src/contextunity/router/cortex/shadower/persona.py`

contextunity.router.cortex.shadower Persona Engine — synthetic identity injection.

### Class `Persona`

```python
class Persona
```

An active persona instance — a template bound to a session.

### Class `PersonaEngine`

```python
class PersonaEngine
```

Manage persona templates and create active persona instances.

### Class `PersonaTemplate`

```python
class PersonaTemplate
```

A reusable persona template.

## `contextunity.router.cortex.shadower.persona.Persona`

Path: `services/router/src/contextunity/router/cortex/shadower/persona.py`

### Function `get_trait`

```python
get_trait(key: str, default: str = '') -> str
```

Look up a trait value, preferring session overrides.

### Function `inject_into_prompt`

```python
inject_into_prompt(user_prompt: str) -> str
```

Prepend the persona's system prompt to a user message.

## `contextunity.router.cortex.shadower.persona.PersonaEngine`

Path: `services/router/src/contextunity/router/cortex/shadower/persona.py`

### Function `create_persona`

```python
create_persona(template_name: str, session_id: str = '', custom_traits: dict[str, str] | None = None) -> Persona
```

Create an active persona from a template.

### Function `deactivate_persona`

```python
deactivate_persona(session_id: str) -> None
```

Remove the active persona binding for a session.

### Function `get_active_persona`

```python
get_active_persona(session_id: str) -> Persona | None
```

Retrieve the currently active persona for a session.

### Function `get_template`

```python
get_template(name: str) -> PersonaTemplate | None
```

Retrieve a template by its unique name.

### Function `list_templates`

```python
list_templates() -> list[str]
```

List all registered template names in sorted order.

### Function `register_template`

```python
register_template(template: PersonaTemplate) -> None
```

Register a custom persona template, making it available for activation.

### Function `switch_persona`

```python
switch_persona(session_id: str, new_template_name: str, custom_traits: dict[str, str] | None = None) -> Persona
```

Switch the active persona for a session.

## `contextunity.router.cortex.subagents`

Path: `services/router/src/contextunity/router/cortex/subagents/__init__.py`

Sub-agent orchestration -- spawn, manage, and aggregate results from child agent instances.

## `contextunity.router.cortex.subagents.orchestrator`

Path: `services/router/src/contextunity/router/cortex/subagents/orchestrator.py`

Sub-agent orchestrator -- coordinates parallel child agent execution with result aggregation.

### Class `SubAgentOrchestrator`

```python
class SubAgentOrchestrator
```

Coordinates multi-strategy sub-agent execution with result aggregation.

## `contextunity.router.cortex.subagents.orchestrator.SubAgentOrchestrator`

Path: `services/router/src/contextunity/router/cortex/subagents/orchestrator.py`

### Function `orchestrate_subagents`

```python
orchestrate_subagents(parent_agent_id: str, tasks: list[SpawnTask], strategy: str = 'parallel', tenant_id: str | None = None, session_id: str | None = None, trace_id: str | None = None) -> OrchestrationResult
```

Orchestrate multiple sub-agents.

## `contextunity.router.cortex.subagents.prompt_generator`

Path: `services/router/src/contextunity/router/cortex/subagents/prompt_generator.py`

Sub-Agent Prompt Generator - Generates system prompts using Brain Semantic Memory.

### Class `SubAgentPromptGenerator`

```python
class SubAgentPromptGenerator
```

Generate system prompts for sub-agents using Brain Semantic Memory.

## `contextunity.router.cortex.subagents.prompt_generator.SubAgentPromptGenerator`

Path: `services/router/src/contextunity/router/cortex/subagents/prompt_generator.py`

### Function `generate_manifest`

```python
generate_manifest(task: SpawnTask, agent_type: str, tenant_id: str = 'default', limit: int = 5) -> str
```

Generate sub-agent manifest (system prompt) from Brain knowledge.

## `contextunity.router.cortex.subagents.spawner`

Path: `services/router/src/contextunity/router/cortex/subagents/spawner.py`

Sub-agent spawner -- instantiates child agent graphs with scoped tokens and tool subsets.

### Class `SubAgentSpawner`

```python
class SubAgentSpawner
```

Instantiates child agent graphs with scoped tokens and tool subsets.

## `contextunity.router.cortex.subagents.spawner.SubAgentSpawner`

Path: `services/router/src/contextunity/router/cortex/subagents/spawner.py`

### Function `spawn_subagent`

```python
spawn_subagent(parent_agent_id: str, task: SpawnTask, tenant_id: str | None = None, session_id: str | None = None, trace_id: str | None = None, agent_type: str = 'task_executor', config: SubAgentConfig | None = None, parent_trace_id: str | None = None, token: ContextToken | None = None) -> str
```

Spawn a new sub-agent.

## `contextunity.router.cortex.subagents.types`

Path: `services/router/src/contextunity/router/cortex/subagents/types.py`

Type definitions for sub-agents -- state schemas, result containers, and orchestration contracts.

### Class `IsolationContext`

```python
class IsolationContext
```

Multi-tenant isolation context propagated to child sub-agents.

### Class `KnowledgeChunk`

```python
class KnowledgeChunk
```

A single chunk of knowledge retrieved from Brain semantic or procedural memory.

### Class `OrchestrationResult`

```python
class OrchestrationResult
```

Aggregated results from an orchestrated batch of sub-agent executions.

### Class `SpawnTask`

```python
class SpawnTask
```

Task descriptor passed to the sub-agent spawner.

### Class `SubAgentConfig`

```python
class SubAgentConfig
```

Configuration dictionary controlling sub-agent behavior.

### Class `SubAgentResult`

```python
class SubAgentResult
```

Result container from a single sub-agent execution.

## `contextunity.router.cortex.subagents.types.IsolationContext`

Path: `services/router/src/contextunity/router/cortex/subagents/types.py`

### Function `from_dict`

```python
from_dict(cls, data: dict[str, str | None]) -> IsolationContext
```

Reconstruct an IsolationContext from a serialized dictionary.

### Function `to_dict`

```python
to_dict() -> dict[str, str | None]
```

Serialize the isolation context to a plain dictionary.

## `contextunity.router.cortex.synapse_recorder`

Path: `services/router/src/contextunity/router/cortex/synapse_recorder.py`

BrainSynapse recording side effects owned by the secure-node boundary.

### Function `record_node_execution_observation`

```python
record_node_execution_observation(observation: NodeExecutionObservation, *, access_token: ContextToken) -> None
```

Record post-node evidence, falling back to DLQ-0 when Brain is unavailable.

## `contextunity.router.cortex.tenant_scope`

Path: `services/router/src/contextunity/router/cortex/tenant_scope.py`

Runtime tenant scope resolution for secure nodes and tools.

### Function `resolve_node_effective_tenants`

```python
resolve_node_effective_tenants(state: GraphState, node_name: str, *, token: ContextToken | None = None, node_spec: CompilerNodeSpec | None = None) -> tuple[str, ...]
```

Resolve effective tenant scope for a graph node at execution time.

## `contextunity.router.cortex.types`

Path: `services/router/src/contextunity/router/cortex/types.py`

Cortex-wide shared types.

### Class `BaseGraphStateUpdate`

```python
class BaseGraphStateUpdate
```

Minimal state update contract shared by all cortex graphs.

### Class `BlockedToolCall`

```python
class BlockedToolCall
```

A tool call that was denied by the security guard.

### Class `ConfirmToolCall`

```python
class ConfirmToolCall
```

A tool call that requires human-in-the-loop confirmation.

### Class `CortexGraph`

```python
class CortexGraph
```

StateGraph subclass bound to ``GraphState``.

### Class `ExecutionMetadata`

```python
class ExecutionMetadata
```

Metadata passed from client request for execution and observability.

### Class `GraphNodeExecutor`

```python
class GraphNodeExecutor
```

Single compiled-graph node runnable (``ExecuteNode`` path).

### Class `GraphState`

```python
class GraphState
```

Minimal full state contract shared by all cortex graphs.

### Class `LLMStartEventData`

```python
class LLMStartEventData
```

Model identifier and prompt version sent with ``llm_start`` telemetry events.

### Class `LLMUsageData`

```python
class LLMUsageData
```

Token counts, cost estimate, and model identifier attached to ``llm_end`` telemetry events.

### Class `LegacyMessageDumpable`

```python
class LegacyMessageDumpable
```

Pydantic v1 ``dict()`` surface for LangChain messages.

### Class `MessageDict`

```python
class MessageDict
```

Dict-format message input (alternative to BaseMessage).

### Class `MessageDumpable`

```python
class MessageDumpable
```

Pydantic v2 ``model_dump`` surface for LangChain messages.

### Class `MessageRoleContent`

```python
class MessageRoleContent
```

Message object exposing ``role`` and ``content`` attributes.

### Class `NodeEventData`

```python
class NodeEventData
```

Payload for ``node_start`` / ``node_end`` events identifying the executing node.

### Class `NodeFunc`

```python
class NodeFunc
```

Protocol for graph node executor functions.

### Class `OntologyData`

```python
class OntologyData
```

Schema of ontology.json.

### Class `OntologyRelations`

```python
class OntologyRelations
```

Relations section of ontology.json.

### Class `RegisteredProjectConfig`

```python
class RegisteredProjectConfig
```

Runtime projection stored in ``_project_configs[project_id]`` after RegisterManifest.

### Class `RegisteredToolEntry`

```python
class RegisteredToolEntry
```

Inline tool registration entry persisted in ``RegisteredProjectConfig.tools``.

### Class `RunnableGraph`

```python
class RunnableGraph
```

Compiled LangGraph boundary used by execution mixins (``ainvoke`` / ``astream_events``).

### Class `RunnableGraphFactory`

```python
class RunnableGraphFactory
```

Registry graph factory (distinct from Brain ``GraphBuilder`` / ``RouterGraphBuilderError``).

### Class `SecurityFlag`

```python
class SecurityFlag
```

Event emitted by security_guard_node when a tool call is intercepted.

### Class `TaxonomyCategoryData`

```python
class TaxonomyCategoryData
```

Single category entry in taxonomy.json.

### Class `TaxonomyData`

```python
class TaxonomyData
```

Schema of taxonomy.json.

### Class `TokenEventData`

```python
class TokenEventData
```

Payload for incremental ``token`` events carrying streamed LLM output chunks.

### Class `TokenInfoDict`

```python
class TokenInfoDict
```

Metadata dictionary for tracking token access usage in traces.

### Class `ToolErrorData`

```python
class ToolErrorData
```

Error details attached to ``tool_error`` telemetry events with retry eligibility flag.

### Class `ToolTelemetryData`

```python
class ToolTelemetryData
```

Aggregated tool execution metrics written to trace spans — timing, provenance, and outcome.

### Class `ToolTelemetryPayload`

```python
class ToolTelemetryPayload
```

Full tool invocation record: status, timing, binding provenance, and result/error payload.

### Function `extract_message_content`

```python
extract_message_content(message: object) -> str
```

Extract plain-text content from LangChain or dict messages.

_Module has 6 more public symbols; see JSON index for the complete list._

## `contextunity.router.cortex.types.CortexGraph`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `add_typed_conditional_edges`

```python
add_typed_conditional_edges(source: str, path: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'add_typed_conditional_edges', 'name': 'GraphState'}]}, Hashable | Sequence[Hashable]], path_map: Mapping[str, str]) -> None
```

Add conditional routing with a simple string path map.

### Function `add_typed_edge`

```python
add_typed_edge(start_key: str, end_key: str) -> None
```

Add a fixed edge between two nodes.

### Function `add_typed_node`

```python
add_typed_node(node: str, action: NodeFunc | Runnable[object, object]) -> None
```

Add a named node without leaking LangGraph overload details.

### Function `compile_typed`

```python
compile_typed(checkpointer: BaseCheckpointSaver[str] | None = None) -> RunnableGraph
```

Compile the graph behind a target-local typed wrapper.

### Function `set_typed_entry_point`

```python
set_typed_entry_point(key: str) -> None
```

Set the graph entry point using a narrow signature.

## `contextunity.router.cortex.types.GraphNodeExecutor`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `ainvoke`

```python
ainvoke(input: object, *, config: RunnableConfig | None = None) -> object
```

Execute this node only.

## `contextunity.router.cortex.types.LegacyMessageDumpable`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `dict`

```python
dict() -> dict[str, object]
```

Serialize to a plain dict.

## `contextunity.router.cortex.types.MessageDumpable`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `model_dump`

```python
model_dump() -> dict[str, object]
```

Serialize to a plain dict.

## `contextunity.router.cortex.types.RunnableGraph`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `ainvoke`

```python
ainvoke(input: object, kwargs: object = {}, *, config: RunnableConfig | None = None) -> object
```

Run the graph to completion.

### Function `astream_events`

```python
astream_events(input: object, kwargs: object = {}, *, config: RunnableConfig | None = None, version: str = 'v2') -> AsyncIterator[dict[str, object]]
```

Stream LangGraph v2 events.

## `contextunity.router.cortex.types.RunnableGraphFactory`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `build`

```python
build() -> GraphFactoryProduct
```

Build or return a graph topology for registry resolution.

## `contextunity.router.cortex.utils`

Path: `services/router/src/contextunity/router/cortex/utils/__init__.py`

Cortex utilities -- JSON helpers, formatting, and shared constants for graph nodes.

## `contextunity.router.cortex.utils.json`

Path: `services/router/src/contextunity/router/cortex/utils/json.py`

JSON helpers -- safe parsing, extraction, and repair for LLM-generated JSON outputs.

### Function `safe_json_loads`

```python
safe_json_loads(text: str, default: _DefaultT | None = None) -> WireValue | _DefaultT | None
```

Safely parse a JSON string, stripping markdown fences and returning a default value on failure.

### Function `strip_json_fence`

```python
strip_json_fence(text: str) -> str
```

Remove common markdown code fences (e.g. ```json ... ```) from LLM output.

## `contextunity.router.cortex.utils.messages`

Path: `services/router/src/contextunity/router/cortex/utils/messages.py`

Message helpers shared across cortex graph nodes.

### Function `format_conversation_history`

```python
format_conversation_history(messages: Sequence[BaseMessage | MessageDict] | None, *, last_n: int = 10, max_content_len: int = 500, exclude_last: bool = False) -> str
```

Format recent conversation messages as simplified ``Role: content`` text lines.

### Function `get_last_human_text`

```python
get_last_human_text(messages: Sequence[BaseMessage] | None) -> str
```

Return the text content of the most recent human message in the history.

## `contextunity.router.cortex.utils.pii`

Path: `services/router/src/contextunity/router/cortex/utils/pii.py`

PII helpers — anonymize/deanonymize text around LLM calls.

### Class `PiiSession`

```python
class PiiSession
```

Infrastructure-level PII anonymization session around LLM nodes.

### Function `should_apply_prompt_pii`

```python
should_apply_prompt_pii() -> bool
```

Return true when the active node token has permissions to use Router privacy masking.

## `contextunity.router.cortex.utils.pii.PiiSession`

Path: `services/router/src/contextunity/router/cortex/utils/pii.py`

### Function `destroy`

```python
destroy() -> None
```

Destroy the session, wiping PII mappings and ephemeral keys from RAM.

### Function `emit_tool_result`

```python
emit_tool_result(tool_name: str, result: dict[str, object], *, node_name: str | None = None) -> None
```

Emits prompt-level privacy operations as tool_result events in the Graph Journey.

### Function `entities_masked_total`

```python
entities_masked_total() -> int
```

Return the total number of unique PII entities masked in this session.

### Function `hide_dict`

```python
hide_dict(data: dict[str, object]) -> dict[str, object]
```

Anonymize PII inside a dictionary, recursing into nested JSON structures.

### Function `hide_messages`

```python
hide_messages(messages: list[object]) -> list[object]
```

Anonymize a list of conversation messages by masking user string content.

### Function `hide_model_request`

```python
hide_model_request(request: ModelRequest) -> ModelRequest
```

Anonymize the ModelRequest payload before emitting telemetry or calling the provider.

### Function `hide_text`

```python
hide_text(text: str) -> str
```

Anonymize a single string by replacing PII with generated placeholders.

### Function `hide_trace_messages`

```python
hide_trace_messages(messages: list[BaseMessage]) -> list[BaseMessage]
```

Anonymize a list of BaseMessage objects for tracing visibility.

### Function `hide_value`

```python
hide_value(value: object) -> object
```

Anonymize PII inside arbitrary JSON-like values (scalars, lists, dicts).

### Function `reveal_dict`

```python
reveal_dict(data: dict[str, object]) -> dict[str, object]
```

Deanonymize surrogate PII tokens inside a dictionary.

### Function `reveal_text`

```python
reveal_text(text: str) -> str
```

Deanonymize surrogate PII tokens inside a string.

## `contextunity.router.cortex.utils.pipeline`

Path: `services/router/src/contextunity/router/cortex/utils/pipeline.py`

Small utilities shared by LangGraph nodes.

### Function `pipeline_log`

```python
pipeline_log(event: str, fields: object = {}) -> None
```

Log a structured pipeline event when debug logging is enabled.

### Function `safe_preview`

```python
safe_preview(val: object, limit: int = 240) -> str
```

Create a single-line preview of a value for logs, truncating if it exceeds the limit.

## `contextunity.router.cortex.utils.taxonomy_loader`

Path: `services/router/src/contextunity/router/cortex/utils/taxonomy_loader.py`

Runtime taxonomy loader utilities.

### Function `get_taxonomy_canonical_map`

```python
get_taxonomy_canonical_map(*, taxonomy_path: str | None = None) -> dict[str, str]
```

Build a mapping from lowercased synonyms to their canonical category names.

### Function `get_taxonomy_top_level_categories`

```python
get_taxonomy_top_level_categories(*, taxonomy_path: str | None = None, limit: int = 20) -> str
```

Retrieve and format a list of top-level taxonomy categories for prompt injection.

### Function `load_taxonomy`

```python
load_taxonomy(taxonomy_path: str | None = None) -> JsonDict | None
```

Load and parse the taxonomy JSON file, caching the result.

## `contextunity.router.langchain_boundaries`

Path: `services/router/src/contextunity/router/langchain_boundaries.py`

LangChain vendor boundaries — shared by cortex, modules, and tools.

### Function `invoke_runnable_ainvoke`

```python
invoke_runnable_ainvoke(runnable: object, input: object, *, config: RunnableConfig | None = None) -> object
```

Invoke ``ainvoke`` on a LangGraph/LangChain runnable at the vendor boundary.

### Function `invoke_tool_arun`

```python
invoke_tool_arun(tool: BaseTool, args: object = (), kwargs: object = {}) -> object
```

Run a LangChain tool asynchronously at the vendor boundary.

### Function `invoke_tool_run`

```python
invoke_tool_run(tool: BaseTool, args: object = (), kwargs: object = {}) -> object
```

Run a LangChain tool synchronously at the vendor boundary.

### Function `langchain_tool`

```python
langchain_tool(args: object = (), kwargs: object = {}) -> StructuredTool | Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'langchain_tool', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'langchain_tool', 'name': 'object'}], 'implicit': True}}]}, StructuredTool]
```

Typed facade over LangChain's ``tool`` decorator factory.

### Function `structured_tool_from_function`

```python
structured_tool_from_function(*, func: Callable[..., object], name: str, description: str, tags: list[str], handle_tool_error: bool) -> StructuredTool
```

Build a LangChain ``StructuredTool`` with inferred ``args_schema``.

### Function `tool_arun_method`

```python
tool_arun_method(tool: BaseTool) -> Callable[..., object]
```

Return the vendor private async runner for wrapped tool delegation.

### Function `tool_run_method`

```python
tool_run_method(tool: BaseTool) -> Callable[..., object]
```

Return the vendor private sync runner for wrapped tool delegation.

## `contextunity.router.modules`

Path: `services/router/src/contextunity/router/modules/__init__.py`

Pluggable capabilities for contextunity.router.

## `contextunity.router.modules.connectors`

Path: `services/router/src/contextunity/router/modules/connectors/__init__.py`

Data connectors (sources) -- pluggable adapters for ingesting external data into the pipeline.

## `contextunity.router.modules.connectors.api`

Path: `services/router/src/contextunity/router/modules/connectors/api.py`

API connector -- HTTP/REST data source adapter (stub, extend per integration).

### Class `APIConnector`

```python
class APIConnector
```

Stub connector for HTTP/REST APIs — subclass and implement ``connect()`` per integration.

## `contextunity.router.modules.connectors.api.APIConnector`

Path: `services/router/src/contextunity/router/modules/connectors/api.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.file`

Path: `services/router/src/contextunity/router/modules/connectors/file.py`

File connector -- local and cloud file ingestion adapter (PDF, DOCX, CSV, etc.).

### Class `FileConnector`

```python
class FileConnector
```

Walk a directory tree and yield each matching file as a binary ``ContextUnit``.

## `contextunity.router.modules.connectors.file.FileConnector`

Path: `services/router/src/contextunity/router/modules/connectors/file.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.rss`

Path: `services/router/src/contextunity/router/modules/connectors/rss.py`

RSS connector -- feed polling and article extraction adapter (stub, extend per integration).

### Class `RSSConnector`

```python
class RSSConnector
```

Stub connector for RSS/Atom feeds — subclass and implement ``connect()`` to parse entries.

## `contextunity.router.modules.connectors.rss.RSSConnector`

Path: `services/router/src/contextunity/router/modules/connectors/rss.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.serper`

Path: `services/router/src/contextunity/router/modules/connectors/serper.py`

Serper Search Connector.

### Class `SerperSearchConnector`

```python
class SerperSearchConnector
```

Connector for Serper.dev search API.

## `contextunity.router.modules.connectors.serper.SerperSearchConnector`

Path: `services/router/src/contextunity/router/modules/connectors/serper.py`

### Function `search`

```python
search() -> list[dict[str, str]]
```

Execute search and return normalized results.

### Function `search_raw`

```python
search_raw() -> list[dict[str, object]]
```

Execute search and return raw results.

## `contextunity.router.modules.connectors.web`

Path: `services/router/src/contextunity/router/modules/connectors/web.py`

Web connectors (raw sources).

### Class `WebScraperConnector`

```python
class WebScraperConnector
```

Stub connector for full-page scraping — subclass and implement ``connect()``.

### Class `WebSearchConnector`

```python
class WebSearchConnector
```

Google CSE connector (site-limited) that yields RetrievedDoc units.

## `contextunity.router.modules.connectors.web.WebScraperConnector`

Path: `services/router/src/contextunity/router/modules/connectors/web.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.web.WebSearchConnector`

Path: `services/router/src/contextunity/router/modules/connectors/web.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.grpc`

Path: `services/router/src/contextunity/router/modules/grpc.py`

gRPC client utilities -- channel creation, stub caching, and health-check helpers for Router.

### Function `get_worker_client`

```python
get_worker_client(token: ContextToken | None = None) -> WorkerClient
```

Get or create Worker gRPC client.

## `contextunity.router.modules.models`

Path: `services/router/src/contextunity/router/modules/models/__init__.py`

Model layer (LLM + embeddings) decoupled from agents.

## `contextunity.router.modules.models.base`

Path: `services/router/src/contextunity/router/modules/models/base.py`

Base interfaces for model providers (multimodal LLM + embeddings).

### Class `BaseEmbeddings`

```python
class BaseEmbeddings
```

Vectorization model interface.

### Class `BaseLLM`

```python
class BaseLLM
```

Multimodal LLM interface.

### Class `BaseModel`

```python
class BaseModel
```

Type-agnostic model base class.

## `contextunity.router.modules.models.base.BaseEmbeddings`

Path: `services/router/src/contextunity/router/modules/models/base.py`

### Function `embed_documents`

```python
embed_documents(texts: list[str]) -> list[list[float]]
```

Return embedding vectors for a batch of document strings.

### Function `embed_query`

```python
embed_query(text: str) -> list[float]
```

Return a dense embedding vector for a single query string.

## `contextunity.router.modules.models.base.BaseLLM`

Path: `services/router/src/contextunity/router/modules/models/base.py`

### Function `generate`

```python
generate(request: ModelRequest, kwargs: object = {}, *, retry_policy: RetryPolicy | None = None) -> ModelResponse
```

Generate a response with automatic retry.

### Function `generate_batch`

```python
generate_batch(requests: list[ModelRequest]) -> list[ModelResponse]
```

Generate responses for multiple requests.

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Count tokens in text.

### Function `stream`

```python
stream(request: ModelRequest) -> AsyncIterator[ModelStreamEvent]
```

Stream tokens from the model.

## `contextunity.router.modules.models.boundary_common`

Path: `services/router/src/contextunity/router/modules/models/boundary_common.py`

Shared helpers for optional third-party SDK boundary modules.

### Function `await_call`

```python
await_call(fn: object, args: object = (), kwargs: object = {}) -> object
```

Invoke *fn* and await the result when it returns an awaitable.

### Function `await_method`

```python
await_method(target: object, name: str, args: object = (), kwargs: object = {}) -> object
```

Call ``getattr(target, name)(*args, **kwargs)`` through :func:`await_call`.

### Function `build_kwargs`

```python
build_kwargs(kwargs: object = {}) -> dict[str, object]
```

Drop ``None`` values so SDK optional params are omitted, not sent as null.

### Function `ensure_json_hint_in_openai_messages`

```python
ensure_json_hint_in_openai_messages(messages: Sequence[object]) -> None
```

OpenAI requires the word ``json`` in messages when using json_object format.

### Function `first_list_item`

```python
first_list_item(items: object) -> object | None
```

Return the first element when *items* is a non-empty list.

### Function `invoke_openai_chat_create`

```python
invoke_openai_chat_create(client: object, kwargs: object = {}) -> object
```

Call ``client.chat.completions.create`` with None-stripped kwargs.

### Function `iter_openai_stream_text`

```python
iter_openai_stream_text(stream: object) -> AsyncIterator[str]
```

Yield non-empty text deltas from an OpenAI-compatible stream.

### Function `load_sdk_attribute`

```python
load_sdk_attribute(*, module_names: tuple[str, ...], attribute_name: str, error_message: str) -> object
```

Import the first available module and return ``attribute_name``.

### Function `load_sdk_factory`

```python
load_sdk_factory(kwargs: object = {}, *, module_names: tuple[str, ...], factory_name: str, error_message: str) -> object
```

Import the first available module and construct ``factory_name(**kwargs)``.

### Function `openai_choice_text`

```python
openai_choice_text(choice: object) -> str
```

Extract assistant text from a single OpenAI-compatible completion choice.

### Function `openai_finish_reason`

```python
openai_finish_reason(choice: object) -> str | None
```

Read ``finish_reason`` from an OpenAI-compatible completion choice.

### Function `openai_first_choice_text`

```python
openai_first_choice_text(response: object) -> str
```

Extract assistant text from an OpenAI-compatible chat completion response.

### Function `openai_stream_delta_text`

```python
openai_stream_delta_text(chunk: object) -> str | None
```

Extract incremental text from an OpenAI-compatible stream chunk.

### Function `resolve_json_object_mode`

```python
resolve_json_object_mode(*, request_response_format: object, provider_response_format: object) -> bool
```

Return True when either request or provider config requests JSON output.

### Function `resolve_max_output_tokens`

```python
resolve_max_output_tokens(*, request_max_output_tokens: int | None, provider_max_tokens: int | None) -> int | None
```

Prefer ``ModelRequest.max_output_tokens`` over provider config.

### Function `resolve_request_field`

```python
resolve_request_field(request_value: T | None, provider_value: T | None) -> T | None
```

Prefer ``ModelRequest`` field over ``provider_config`` when set.

### Function `resolve_temperature`

```python
resolve_temperature(*, request_temperature: float | None, provider_temperature: float | None) -> float | None
```

Prefer ``ModelRequest.temperature`` over provider config.

## `contextunity.router.modules.models.embeddings`

Path: `services/router/src/contextunity/router/modules/models/embeddings/__init__.py`

Embedding providers -- OpenAI, Vertex AI, and custom embedding model adapters.

## `contextunity.router.modules.models.embeddings.boundary`

Path: `services/router/src/contextunity/router/modules/models/embeddings/boundary.py`

Typed Protocol boundaries for optional embedding SDKs.

### Class `SentenceTransformerModel`

```python
class SentenceTransformerModel
```

### Class `VertexEmbeddingValues`

```python
class VertexEmbeddingValues
```

### Class `VertexTextEmbeddingModel`

```python
class VertexTextEmbeddingModel
```

### Function `first_encode_row`

```python
first_encode_row(batch: object) -> object
```

Return the first embedding row from a batch ``encode`` result.

### Function `float_vector_from_encode`

```python
float_vector_from_encode(result: object) -> list[float]
```

Normalize a single ``encode`` result row to ``list[float]``.

### Function `float_vectors_from_encode_batch`

```python
float_vectors_from_encode_batch(result: object) -> list[list[float]]
```

Normalize a batch ``encode`` result to ``list[list[float]]``.

### Function `init_vertexai`

```python
init_vertexai(project_id: str, location: str) -> None
```

Initialize the Vertex AI SDK for the given project and region.

### Function `load_sentence_transformer`

```python
load_sentence_transformer(model_name: str) -> SentenceTransformerModel
```

Load ``SentenceTransformer`` when the optional dependency is installed.

### Function `load_vertex_text_embedding_model`

```python
load_vertex_text_embedding_model(model_name: str) -> VertexTextEmbeddingModel
```

Load Vertex ``TextEmbeddingModel`` when the optional SDK is installed.

### Function `vertex_embedding_values`

```python
vertex_embedding_values(model: VertexTextEmbeddingModel, texts: list[str]) -> list[list[float]]
```

Return embedding value rows from a Vertex text embedding model.

## `contextunity.router.modules.models.embeddings.boundary.SentenceTransformerModel`

Path: `services/router/src/contextunity/router/modules/models/embeddings/boundary.py`

### Function `encode`

```python
encode(sentences: list[str]) -> object
```

## `contextunity.router.modules.models.embeddings.boundary.VertexTextEmbeddingModel`

Path: `services/router/src/contextunity/router/modules/models/embeddings/boundary.py`

### Function `from_pretrained`

```python
from_pretrained(cls, model_name: str) -> VertexTextEmbeddingModel
```

### Function `get_embeddings`

```python
get_embeddings(texts: list[str]) -> list[VertexEmbeddingValues]
```

## `contextunity.router.modules.models.embeddings.huggingface`

Path: `services/router/src/contextunity/router/modules/models/embeddings/huggingface.py`

HuggingFace embeddings provider.

### Class `HuggingFaceEmbeddings`

```python
class HuggingFaceEmbeddings
```

HuggingFace Sentence Transformers embeddings provider.

## `contextunity.router.modules.models.embeddings.huggingface.HuggingFaceEmbeddings`

Path: `services/router/src/contextunity/router/modules/models/embeddings/huggingface.py`

### Function `embed_documents`

```python
embed_documents(texts: list[str]) -> list[list[float]]
```

Return embedding vectors for a batch of documents.

### Function `embed_query`

```python
embed_query(text: str) -> list[float]
```

Return the embedding vector for a single query string.

## `contextunity.router.modules.models.embeddings.vertex`

Path: `services/router/src/contextunity/router/modules/models/embeddings/vertex.py`

Vertex AI embedding provider -- Google Cloud text-embedding model adapter.

### Class `VertexEmbeddings`

```python
class VertexEmbeddings
```

Vertex AI ``TextEmbeddingModel`` adapter — delegates to the Google Cloud SDK via a thread executor.

## `contextunity.router.modules.models.embeddings.vertex.VertexEmbeddings`

Path: `services/router/src/contextunity/router/modules/models/embeddings/vertex.py`

### Function `embed_documents`

```python
embed_documents(texts: list[str]) -> list[list[float]]
```

Return embedding vectors for a batch of documents.

### Function `embed_query`

```python
embed_query(text: str) -> list[float]
```

Return the embedding vector for a single query string.

## `contextunity.router.modules.models.langchain_boundary`

Path: `services/router/src/contextunity/router/modules/models/langchain_boundary.py`

Typed Protocol boundary for LangChain runnable tool-binding.

### Class `LangchainToolBinder`

```python
class LangchainToolBinder
```

### Function `is_langchain_tool_binder`

```python
is_langchain_tool_binder(model: object) -> TypeGuard[LangchainToolBinder]
```

Return True when *model* exposes LangChain tool-binding methods.

### Function `langchain_tool_binder`

```python
langchain_tool_binder(model: object) -> LangchainToolBinder | None
```

Return *model* when it implements LangChain tool binding.

## `contextunity.router.modules.models.langchain_boundary.LangchainToolBinder`

Path: `services/router/src/contextunity/router/modules/models/langchain_boundary.py`

### Function `bind_tools`

```python
bind_tools(tools: Sequence[object], kwargs: object = {}) -> object
```

Return a runnable with tools bound.

### Function `with_fallbacks`

```python
with_fallbacks(fallbacks: Sequence[object]) -> object
```

Return a runnable with fallback models chained.

## `contextunity.router.modules.models.llm`

Path: `services/router/src/contextunity/router/modules/models/llm/__init__.py`

LLM providers -- OpenAI, Anthropic, Google, Mistral, and custom model adapters.

## `contextunity.router.modules.models.llm._openai_compat`

Path: `services/router/src/contextunity/router/modules/models/llm/_openai_compat.py`

Shared utilities for OpenAI-compatible providers.

### Function `build_native_openai_messages`

```python
build_native_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[dict[str, object]]
```

Build native OpenAI API compatible messages with multimodal support.

### Function `build_openai_messages`

```python
build_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[object]
```

Build OpenAI-compatible messages with multimodal support.

### Function `generate_asr_openai_compat`

```python
generate_asr_openai_compat(request: 'ModelRequest', *, base_url: str, api_key: str | None, provider: str, whisper_model: str = 'whisper-1') -> 'ModelResponse'
```

Generate ASR (speech-to-text) using OpenAI-compatible /audio/transcriptions.

## `contextunity.router.modules.models.llm.anthropic`

Path: `services/router/src/contextunity/router/modules/models/llm/anthropic.py`

Anthropic LLM provider (Claude) via `langchain-anthropic`.

### Class `AnthropicLLM`

```python
class AnthropicLLM
```

Claude via langchain-anthropic (text-only in this abstraction).

## `contextunity.router.modules.models.llm.anthropic.AnthropicLLM`

Path: `services/router/src/contextunity/router/modules/models/llm/anthropic.py`

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Estimate token count via a conservative heuristic.

## `contextunity.router.modules.models.llm.groq`

Path: `services/router/src/contextunity/router/modules/models/llm/groq.py`

Groq LLM provider (OpenAI-compatible API).

### Class `GroqLLM`

```python
class GroqLLM
```

Groq provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.hf_hub`

Path: `services/router/src/contextunity/router/modules/models/llm/hf_hub.py`

HuggingFace Hub LLM provider (Remote Inference API).

### Class `HuggingFaceHubLLM`

```python
class HuggingFaceHubLLM
```

HuggingFace Hub provider (Remote Inference API).

## `contextunity.router.modules.models.llm.hf_hub_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/hf_hub_boundary.py`

Typed Protocol boundary for optional ``huggingface_hub.AsyncInferenceClient``.

### Class `HFHubAsyncClient`

```python
class HFHubAsyncClient
```

### Function `load_async_inference_client`

```python
load_async_inference_client(kwargs: object = {}) -> HFHubAsyncClient
```

Construct a typed ``AsyncInferenceClient`` when the optional dependency is installed.

## `contextunity.router.modules.models.llm.hf_hub_boundary.HFHubAsyncClient`

Path: `services/router/src/contextunity/router/modules/models/llm/hf_hub_boundary.py`

### Function `automatic_speech_recognition`

```python
automatic_speech_recognition(data: bytes) -> object
```

### Function `chat_completion`

```python
chat_completion(*, messages: list[dict[str, str]], max_tokens: int, temperature: float, stream: bool = False) -> object | AsyncIterator[object]
```

### Function `image_to_text`

```python
image_to_text(image: bytes) -> object
```

### Function `text_classification`

```python
text_classification(prompt: str) -> object
```

### Function `text_generation`

```python
text_generation(prompt: str, *, max_new_tokens: int, temperature: float) -> object
```

### Function `visual_question_answering`

```python
visual_question_answering(image: bytes, question: str) -> object
```

## `contextunity.router.modules.models.llm.huggingface`

Path: `services/router/src/contextunity/router/modules/models/llm/huggingface.py`

HuggingFace Transformers LLM provider.

### Class `HuggingFaceLLM`

```python
class HuggingFaceLLM
```

HuggingFace Transformers provider for local inference.

## `contextunity.router.modules.models.llm.huggingface.HuggingFaceLLM`

Path: `services/router/src/contextunity/router/modules/models/llm/huggingface.py`

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Tokenise *text* via the pipeline’s tokenizer; fall back to whitespace approximation.

## `contextunity.router.modules.models.llm.inception`

Path: `services/router/src/contextunity/router/modules/models/llm/inception.py`

Inception Labs LLM provider (OpenAI-compatible API).

### Class `InceptionLLM`

```python
class InceptionLLM
```

Inception Labs provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.langchain_anthropic_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/langchain_anthropic_boundary.py`

Typed boundary for optional ``langchain_anthropic.ChatAnthropic``.

### Function `load_chat_anthropic_factory`

```python
load_chat_anthropic_factory() -> _ChatAnthropicFactory
```

Return a callable that constructs ``ChatAnthropic`` instances.

## `contextunity.router.modules.models.llm.local_openai`

Path: `services/router/src/contextunity/router/modules/models/llm/local_openai.py`

Local OpenAI-compatible LLM provider (vLLM/Ollama/etc).

### Class `LocalOllamaLLM`

```python
class LocalOllamaLLM
```

Local OpenAI-compatible provider (defaulted to Ollama base URL).

### Class `LocalVllmLLM`

```python
class LocalVllmLLM
```

Local OpenAI-compatible provider (defaulted to vLLM base URL).

## `contextunity.router.modules.models.llm.openai`

Path: `services/router/src/contextunity/router/modules/models/llm/openai.py`

OpenAI LLM provider (OpenAI API).

### Class `OpenAILLM`

```python
class OpenAILLM
```

OpenAI LLM provider.

## `contextunity.router.modules.models.llm.openai_batch`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_batch.py`

OpenAI Batch API provider for async batch processing.

### Class `BatchJob`

```python
class BatchJob
```

Batch job status.

### Class `BatchRequest`

```python
class BatchRequest
```

Single request in a batch job.

### Class `BatchResult`

```python
class BatchResult
```

Result from a completed batch job.

### Class `OpenAIBatchClient`

```python
class OpenAIBatchClient
```

Client for OpenAI Batch API.

### Function `run_batch_completions`

```python
run_batch_completions(config: RouterConfig, requests: list[JsonDict], *, model: str = 'gpt-4o-mini', description: str | None = None, wait: bool = True) -> list[BatchResult]
```

Run batch completions with simple interface.

## `contextunity.router.modules.models.llm.openai_batch.OpenAIBatchClient`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_batch.py`

### Function `cancel_batch`

```python
cancel_batch(batch_id: str) -> BatchJob
```

Cancel a batch job.

### Function `create_batch`

```python
create_batch(requests: list[BatchRequest], *, description: str | None = None) -> BatchJob
```

Create a new batch job.

### Function `get_batch`

```python
get_batch(batch_id: str) -> BatchJob
```

Get batch job status.

### Function `get_batch_results`

```python
get_batch_results(job: BatchJob) -> list[BatchResult]
```

Get results from a completed batch job.

### Function `list_batches`

```python
list_batches(limit: int = 20) -> list[BatchJob]
```

List recent batch jobs.

### Function `wait_for_completion`

```python
wait_for_completion(batch_id: str, *, poll_interval: int = 60, max_wait: int = 86400) -> BatchJob
```

Wait for batch job to complete.

## `contextunity.router.modules.models.llm.openai_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_boundary.py`

Typed Protocol boundary for optional ``openai`` / ``langfuse.openai`` AsyncOpenAI clients.

### Class `OpenAIAsyncClient`

```python
class OpenAIAsyncClient
```

### Function `choice_finish_reason`

```python
choice_finish_reason(choice: object) -> str | None
```

Read ``finish_reason`` from a chat completion choice object.

### Function `load_async_openai_client`

```python
load_async_openai_client(kwargs: object = {}) -> object
```

Load ``AsyncOpenAI`` from Langfuse wrapper, falling back to ``openai``.

### Function `openai_chat_content`

```python
openai_chat_content(choice: _OpenAIChatChoice) -> str
```

Extract string content from a chat completion choice.

### Function `openai_stream_delta`

```python
openai_stream_delta(chunk: _OpenAIChatStreamChunk) -> str | None
```

Extract incremental text from a streaming chunk, if present.

### Function `responses_output_text`

```python
responses_output_text(response: object) -> str
```

Extract assistant text from an OpenAI Responses API payload.

## `contextunity.router.modules.models.llm.openai_compat`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_compat.py`

Shared utilities for OpenAI-compatible providers.

### Function `build_native_openai_messages`

```python
build_native_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[ChatCompletionMessageParam]
```

Build native OpenAI API compatible messages with multimodal support.

### Function `build_openai_messages`

```python
build_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[object]
```

Build OpenAI-compatible messages with multimodal support.

### Function `generate_asr_openai_compat`

```python
generate_asr_openai_compat(request: 'ModelRequest', *, base_url: str, api_key: str | None, provider: str, whisper_model: str = 'whisper-1') -> 'ModelResponse'
```

Generate ASR (speech-to-text) using OpenAI-compatible /audio/transcriptions.

## `contextunity.router.modules.models.llm.openrouter`

Path: `services/router/src/contextunity/router/modules/models/llm/openrouter.py`

OpenRouter LLM provider (OpenAI-compatible API).

### Class `OpenRouterLLM`

```python
class OpenRouterLLM
```

OpenRouter provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.perplexity`

Path: `services/router/src/contextunity/router/modules/models/llm/perplexity.py`

Perplexity LLM provider (Perplexity Sonar API).

### Class `PerplexityLLM`

```python
class PerplexityLLM
```

Perplexity LLM provider with built-in search.

## `contextunity.router.modules.models.llm.rlm`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm.py`

Recursive Language Model (RLM) provider.

### Class `RLMContextHandler`

```python
class RLMContextHandler
```

Helper for preparing large contexts for RLM processing.

### Class `RLMLLM`

```python
class RLMLLM
```

Recursive Language Model provider.

## `contextunity.router.modules.models.llm.rlm.RLMContextHandler`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm.py`

### Function `prepare_product_matching_prompt`

```python
prepare_product_matching_prompt(supplier_products: list[dict[str, object]], site_products: list[dict[str, object]], *, matching_instructions: str | None = None) -> str
```

Prepare RLM prompt for bulk product matching.

### Function `prepare_taxonomy_classification_prompt`

```python
prepare_taxonomy_classification_prompt(products: list[dict[str, object]], taxonomy_tree: dict[str, object], *, classification_rules: str | None = None) -> str
```

Prepare RLM prompt for bulk taxonomy classification.

## `contextunity.router.modules.models.llm.rlm_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm_boundary.py`

Typed Protocol boundary for optional ``rlm`` package imports.

### Class `RLMEngine`

```python
class RLMEngine
```

### Class `RLMUsageSummary`

```python
class RLMUsageSummary
```

### Function `ensure_rlm_installed`

```python
ensure_rlm_installed() -> None
```

Import ``rlm`` or raise ``ImportError`` with install guidance.

### Function `load_rlm_engine`

```python
load_rlm_engine(kwargs: object = {}) -> RLMEngine
```

Construct an ``RLM`` runtime instance.

### Function `load_rlm_logger`

```python
load_rlm_logger(log_dir: str) -> object
```

Construct an ``RLMLogger`` for trajectory logging.

### Function `rlm_response_text`

```python
rlm_response_text(result: object) -> str
```

Extract completion text from an RLM result object.

### Function `rlm_usage_tokens`

```python
rlm_usage_tokens(result: object) -> tuple[int, int] | None
```

Extract input/output token counts from an RLM result object.

## `contextunity.router.modules.models.llm.rlm_boundary.RLMEngine`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm_boundary.py`

### Function `completion`

```python
completion(prompt: str) -> object
```

## `contextunity.router.modules.models.llm.runpod`

Path: `services/router/src/contextunity/router/modules/models/llm/runpod.py`

RunPod LLM provider (OpenAI-compatible API).

### Class `RunPodLLM`

```python
class RunPodLLM
```

RunPod provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.transformers_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/transformers_boundary.py`

Typed boundaries for optional HuggingFace ``transformers`` / ``torch`` imports.

### Function `classification_label_score`

```python
classification_label_score(row: object) -> tuple[str | None, float | None]
```

Extract label/score from a transformers classification row.

### Function `load_transformers_pipeline`

```python
load_transformers_pipeline() -> _TransformersPipelineFactory
```

Return ``transformers.pipeline`` when installed.

### Function `object_dict_get_str`

```python
object_dict_get_str(data: object, key: str) -> str | None
```

Read a string field from an object dict payload.

### Function `tokenizer_encode_length`

```python
tokenizer_encode_length(tokenizer: object, text: str) -> int | None
```

Return token count from a tokenizer ``encode`` call when supported.

### Function `torch_cuda_device_index`

```python
torch_cuda_device_index() -> int
```

Return ``0`` when CUDA is available, otherwise ``-1`` for CPU pipelines.

## `contextunity.router.modules.models.llm.types`

Path: `services/router/src/contextunity/router/modules/models/llm/types.py`

Typed LLM provider configurations.

### Class `AnthropicProviderConfig`

```python
class AnthropicProviderConfig
```

Anthropic-specific generation parameters.

### Class `BaseLLMProviderConfig`

```python
class BaseLLMProviderConfig
```

Universal LLM generation parameters shared across all providers.

### Class `GroqProviderConfig`

```python
class GroqProviderConfig
```

Groq-specific generation parameters.

### Class `HFHubProviderConfig`

```python
class HFHubProviderConfig
```

HuggingFace Hub / Inference API parameters.

### Class `InceptionProviderConfig`

```python
class InceptionProviderConfig
```

Inception (Mercury) provider parameters.

### Class `LocalProviderConfig`

```python
class LocalProviderConfig
```

Local OpenAI-compatible server parameters.

### Class `OpenAIProviderConfig`

```python
class OpenAIProviderConfig
```

OpenAI-specific generation parameters.

### Class `OpenRouterProviderConfig`

```python
class OpenRouterProviderConfig
```

OpenRouter-specific generation parameters.

### Class `PerplexityProviderConfig`

```python
class PerplexityProviderConfig
```

Perplexity-specific generation parameters.

### Class `RunPodProviderConfig`

```python
class RunPodProviderConfig
```

RunPod serverless provider parameters.

### Class `VertexProviderConfig`

```python
class VertexProviderConfig
```

Google Vertex AI generation parameters.

### Function `parse_reasoning_effort`

```python
parse_reasoning_effort(raw: object) -> ReasoningEffort | None
```

Validate and narrow a raw config value to ReasoningEffort.

## `contextunity.router.modules.models.llm.types.BaseLLMProviderConfig`

Path: `services/router/src/contextunity/router/modules/models/llm/types.py`

### Function `get_max_tokens`

```python
get_max_tokens() -> int | None
```

Return whichever max-token field is set (prefer explicit).

## `contextunity.router.modules.models.llm.vertex`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex.py`

Vertex AI-backed LLM provider (ported from `contextunity.router.cortex.llm`).

### Class `VertexLLM`

```python
class VertexLLM
```

Vertex Gemini via langchain-google-genai.

## `contextunity.router.modules.models.llm.vertex.VertexLLM`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex.py`

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Count tokens using the underlying model tokenizer.

## `contextunity.router.modules.models.llm.vertex_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex_boundary.py`

Typed Protocol boundary for langchain-google-vertexai and Google auth.

### Class `GoogleCredentialsProtocol`

```python
class GoogleCredentialsProtocol
```

### Class `VertexRawModel`

```python
class VertexRawModel
```

### Function `load_adc_credentials`

```python
load_adc_credentials() -> GoogleCredentialsProtocol | None
```

Load Application Default Credentials when available.

### Function `load_chat_vertex_ai`

```python
load_chat_vertex_ai(kwargs: object = {}) -> VertexRawModel
```

Construct ``ChatVertexAI`` when the optional dependency is installed.

### Function `load_credentials_from_file`

```python
load_credentials_from_file(path: str) -> GoogleCredentialsProtocol
```

Load service-account credentials from *path*.

### Function `refresh_credentials`

```python
refresh_credentials(creds: GoogleCredentialsProtocol) -> None
```

Refresh *creds* using the Google auth transport request helper.

### Function `vertex_ai_message_text`

```python
vertex_ai_message_text(msg: object) -> str
```

Extract assistant text from a LangChain AIMessage-like object.

### Function `vertex_chunk_content_text`

```python
vertex_chunk_content_text(raw_content: object) -> str
```

Normalize streaming chunk content to plain text.

### Function `vertex_response_metadata`

```python
vertex_response_metadata(msg: object) -> JsonDict | None
```

Read ``response_metadata`` from a LangChain message when present.

### Function `vertex_usage_metadata_mapping`

```python
vertex_usage_metadata_mapping(um: object) -> JsonDict
```

Normalize usage metadata objects to a token-count mapping.

## `contextunity.router.modules.models.llm.vertex_boundary.GoogleCredentialsProtocol`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex_boundary.py`

### Function `refresh`

```python
refresh(request: object) -> None
```

## `contextunity.router.modules.models.llm.vertex_boundary.VertexRawModel`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex_boundary.py`

### Function `ainvoke`

```python
ainvoke(input: list[BaseMessage]) -> object
```

### Function `astream`

```python
astream(input: list[BaseMessage]) -> AsyncIterator[object]
```

### Function `bind`

```python
bind(kwargs: object = {}) -> object
```

### Function `get_num_tokens`

```python
get_num_tokens(text: str) -> int
```

## `contextunity.router.modules.models.registry`

Path: `services/router/src/contextunity/router/modules/models/registry/__init__.py`

Model registry -- unified provider resolution, fallback chains, and cost tracking for LLMs and embeddings.

## `contextunity.router.modules.models.registry.core`

Path: `services/router/src/contextunity/router/modules/models/registry/core.py`

Registry core -- provider instantiation, caching, and lookup by model identifier.

### Class `ModelKey`

```python
class ModelKey
```

Parsed model provider and name identifiers.

### Class `Registry`

```python
class Registry
```

Generic registry for lazy-loaded provider classes.

## `contextunity.router.modules.models.registry.core.ModelKey`

Path: `services/router/src/contextunity/router/modules/models/registry/core.py`

### Function `as_str`

```python
as_str() -> str
```

Format the key as a standard provider/name string.

## `contextunity.router.modules.models.registry.core.Registry`

Path: `services/router/src/contextunity/router/modules/models/registry/core.py`

### Function `get`

```python
get(key: str) -> type[TProvider]
```

Retrieve a registered item by its key, resolving and loading it lazily if needed.

### Function `register`

```python
register(key: str, value: type[TProvider], *, overwrite: bool = False) -> None
```

Explicitly register an item in the registry.

## `contextunity.router.modules.models.registry.fallback`

Path: `services/router/src/contextunity/router/modules/models/registry/fallback.py`

Fallback strategies -- automatic provider failover on rate-limit, timeout, or model unavailability.

### Class `FallbackModel`

```python
class FallbackModel
```

Model wrapper that implements fallback strategies.

## `contextunity.router.modules.models.registry.fallback.FallbackModel`

Path: `services/router/src/contextunity/router/modules/models/registry/fallback.py`

### Function `bind_tools`

```python
bind_tools(tools: Sequence[object], kwargs: object = {}) -> object
```

Bind tools to all candidate langchain models with fallback chain.

### Function `generate`

```python
generate(request: ModelRequest, kwargs: object = {}, *, retry_policy: RetryPolicy | None = None) -> ModelResponse
```

Bypass wrapper-level brain events — delegates directly to ``_generate``.

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Use first available model for token counting.

### Function `stream`

```python
stream(request: ModelRequest) -> AsyncIterator[ModelStreamEvent]
```

Yield stream events via ``super().stream()`` which enriches usage cost.

## `contextunity.router.modules.models.registry.main`

Path: `services/router/src/contextunity/router/modules/models/registry/main.py`

Main Model Registry -- singleton that loads provider config and exposes the unified model resolution API.

### Class `ModelRegistry`

```python
class ModelRegistry
```

Registry for AI models.

## `contextunity.router.modules.models.registry.main.ModelRegistry`

Path: `services/router/src/contextunity/router/modules/models/registry/main.py`

### Function `create_embeddings`

```python
create_embeddings(key: str, kwargs: object = {}, *, config: RouterConfig | None = None) -> BaseEmbeddings
```

Instantiate an embeddings model by explicit key with optional provider kwargs.

### Function `create_llm`

```python
create_llm(key: str, kwargs: object = {}, *, config: RouterConfig | None = None) -> BaseLLM
```

Instantiate an LLM by explicit key, resolving API credentials via Shield.

### Function `get_embeddings`

```python
get_embeddings(key: str | None = None, *, config: RouterConfig | None = None) -> BaseEmbeddings
```

Resolve and instantiate an embeddings model.

### Function `get_llm`

```python
get_llm(key: str | None = None, *, config: RouterConfig | None = None) -> BaseLLM
```

Resolve and instantiate an LLM by ``provider/model`` key.

### Function `get_llm_with_fallback`

```python
get_llm_with_fallback(key: str | None = None, *, fallback_keys: list[str] | None = None, strategy: ModelSelectionStrategy = 'fallback', config: RouterConfig | None = None, budget_usd: float | None = None) -> BaseLLM
```

Get a model with fallback support.

### Function `register_embeddings`

```python
register_embeddings(provider: str, name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_embeddings', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_embeddings', 'name': 'BaseEmbeddings'}}]}, type[BaseEmbeddings]]
```

Decorator: register an embeddings class under ``provider/name`` in the embeddings registry.

### Function `register_llm`

```python
register_llm(provider: str, name: str) -> Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_llm', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_llm', 'name': 'BaseLLM'}}]}, type[BaseLLM]]
```

Decorator: register an LLM class under ``provider/name`` in the LLM registry.

## `contextunity.router.modules.models.registry.types`

Path: `services/router/src/contextunity/router/modules/models/registry/types.py`

Types and built-in mappings for the registry.

## `contextunity.router.modules.models.types`

Path: `services/router/src/contextunity/router/modules/models/types.py`

Strongly-typed Pydantic models for multimodal model contracts.

### Class `AudioPart`

```python
class AudioPart
```

Audio input part.

### Class `ErrorEvent`

```python
class ErrorEvent
```

Error during generation.

### Class `FinalTextEvent`

```python
class FinalTextEvent
```

Final complete text.

### Class `ImagePart`

```python
class ImagePart
```

Image input part.

### Class `ModelBudgetExceededError`

```python
class ModelBudgetExceededError
```

Raised when cumulative cost exceeds the per-request ``budget_usd`` cap.

### Class `ModelCapabilities`

```python
class ModelCapabilities
```

Model capabilities declaration.

### Class `ModelCapabilityError`

```python
class ModelCapabilityError
```

Raised when a model doesn't support required modalities.

### Class `ModelError`

```python
class ModelError
```

Base exception for model-related errors.

### Class `ModelExhaustedError`

```python
class ModelExhaustedError
```

Raised when all candidate models fail for reasons other than capability mismatch.

### Class `ModelPart`

```python
class ModelPart
```

Base class for model input parts (text, image, audio).

### Class `ModelQuotaExhaustedError`

```python
class ModelQuotaExhaustedError
```

Raised when API quota/billing is exhausted (NOT transient, should fallback immediately).

### Class `ModelRateLimitError`

```python
class ModelRateLimitError
```

Raised on rate limiting (transient, can retry after delay).

### Class `ModelRequest`

```python
class ModelRequest
```

Multimodal model request.

### Class `ModelResponse`

```python
class ModelResponse
```

Complete generation result returned by a provider’s ``_generate()`` method.

### Class `ModelResponseFormatError`

```python
class ModelResponseFormatError
```

Raised when the model returns a response that violates the requested format.

### Class `ModelStreamEvent`

```python
class ModelStreamEvent
```

Base class for streaming events.

### Class `ModelTimeoutError`

```python
class ModelTimeoutError
```

Raised on generation timeout.

### Class `ModelType`

```python
class ModelType
```

Discriminator for model registry variants.

### Class `ProviderInfo`

```python
class ProviderInfo
```

Normalized provider information.

### Class `ResponseFormat`

```python
class ResponseFormat
```

Strict output contract for LLM nodes.

### Class `TextDeltaEvent`

```python
class TextDeltaEvent
```

Incremental text delta.

### Class `TextPart`

```python
class TextPart
```

Text input part.

### Class `UsageEvent`

```python
class UsageEvent
```

Trailing stream event carrying token usage and cost data.

### Class `UsageStats`

```python
class UsageStats
```

Token usage statistics.

### Class `VideoPart`

```python
class VideoPart
```

Video input part.

## `contextunity.router.modules.models.types.ModelCapabilities`

Path: `services/router/src/contextunity/router/modules/models/types.py`

### Function `supports`

```python
supports(required: set[str]) -> bool
```

Check if this model supports all required modalities.

## `contextunity.router.modules.models.types.ModelRequest`

Path: `services/router/src/contextunity/router/modules/models/types.py`

### Function `required_modalities`

```python
required_modalities() -> set[str]
```

Extract the set of required modalities from parts.

### Function `to_text_prompt`

```python
to_text_prompt(*, include_system: bool = False) -> str
```

Concatenate text-only parts (and optionally the system prompt) into a single plain string.

## `contextunity.router.modules.models.types.UsageStats`

Path: `services/router/src/contextunity/router/modules/models/types.py`

### Function `estimate_cost`

```python
estimate_cost(model_name: str) -> 'UsageStats'
```

Fill in cost fields from token counts and model price table.

## `contextunity.router.modules.observability`

Path: `services/router/src/contextunity/router/modules/observability/__init__.py`

Observability module -- pluggable tracing, metrics, and event handlers (Langfuse, Brain tracer).

## `contextunity.router.modules.observability.astream_tracer_replay`

Path: `services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py`

Replay LangGraph ``astream_events`` v2 payloads into ``BrainAutoTracer``.

### Function `replay_astream_event_to_tracer`

```python
replay_astream_event_to_tracer(tracer: BrainAutoTracer, event: dict[str, object]) -> None
```

Feed one ``astream_events`` v2 event into ``BrainAutoTracer`` callbacks.

## `contextunity.router.modules.observability.auto_tracer`

Path: `services/router/src/contextunity/router/modules/observability/auto_tracer.py`

Universal automatic LangGraph tracer for contextunity.brain.

### Class `BrainAutoTracer`

```python
class BrainAutoTracer
```

Automatically records all Langchain/LangGraph execution steps into a hierarchical

## `contextunity.router.modules.observability.auto_tracer.BrainAutoTracer`

Path: `services/router/src/contextunity/router/modules/observability/auto_tracer.py`

### Function `find_span_by_node`

```python
find_span_by_node(node_name: str) -> SpanDict | None
```

Find an active group span by its node name.

### Function `get_active_parent_list`

```python
get_active_parent_list(parent_run_id: UUID | None) -> list[SpanDict]
```

Resolve the active parent span's children list for nesting.

### Function `get_nested_steps`

```python
get_nested_steps() -> list[SpanDict]
```

Return the fully built hierarchical steps tree.

### Function `get_token_usage`

```python
get_token_usage() -> dict[str, float]
```

Aggregate token usage and cost across all llm spans.

### Function `get_tool_calls_summary`

```python
get_tool_calls_summary() -> list[dict[str, str]]
```

Return a flat list of executed tool calls for summary.

### Function `on_chain_error`

```python
on_chain_error(error: BaseException, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On chain error.

### Function `on_chat_model_error`

```python
on_chat_model_error(error: BaseException, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On chat model error.

### Function `on_tool_error`

```python
on_tool_error(error: BaseException, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On tool error.

## `contextunity.router.modules.observability.brain_event_handlers`

Path: `services/router/src/contextunity/router/modules/observability/brain_event_handlers.py`

BrainEvent custom event handler mixin for BrainAutoTracer.

### Class `BrainEventMixin`

```python
class BrainEventMixin
```

Mixin providing BrainEvent custom event handling.

## `contextunity.router.modules.observability.brain_event_handlers.BrainEventMixin`

Path: `services/router/src/contextunity/router/modules/observability/brain_event_handlers.py`

### Function `handle_llm_end`

```python
handle_llm_end(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

Close the active LLM span with timing, tokens, and cost.

### Function `handle_llm_error`

```python
handle_llm_error(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

Mark the active LLM span as errored.

### Function `handle_llm_start`

```python
handle_llm_start(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

Create a child LLM span under the active node group.

### Function `handle_tool_result`

```python
handle_tool_result(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

Create a completed tool span from a federated/platform tool_result event.

### Function `on_custom_event`

```python
on_custom_event(name: str, data: object, kwargs: object = {}, *, run_id: UUID, tags: list[str] | None = None, metadata: dict[str, object] | None = None) -> None
```

Handle BrainEvent custom events from graph node executors.

## `contextunity.router.modules.observability.brain_event_parse`

Path: `services/router/src/contextunity/router/modules/observability/brain_event_parse.py`

Parse ``brain_event`` custom callback payloads into typed fields.

### Function `parse_brain_custom_event`

```python
parse_brain_custom_event(data: object) -> tuple[str, str | None, dict[str, object]] | None
```

Return ``(event_type, node_name, payload)`` from a custom callback payload.

## `contextunity.router.modules.observability.brain_tracer`

Path: `services/router/src/contextunity/router/modules/observability/brain_tracer.py`

Brain trace callback handler — collects LLM step spans for Brain storage.

### Class `BrainTraceCallbackHandler`

```python
class BrainTraceCallbackHandler
```

Langchain callback that collects LLM step spans for Brain trace storage.

## `contextunity.router.modules.observability.contracts`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

Shared contracts for observability tracer mixins.

### Class `BrainEventMixinHost`

```python
class BrainEventMixinHost
```

Host protocol for ``BrainEventMixin`` custom event handlers.

### Class `LangchainCallbackMixinHost`

```python
class LangchainCallbackMixinHost
```

Host protocol for ``LangchainCallbackMixin`` callback methods.

### Class `TracerHost`

```python
class TracerHost
```

Minimum host interface required by tracer mixins.

### Function `copy_object_dict`

```python
copy_object_dict(raw: object) -> dict[str, object]
```

Copy a runtime object mapping into ``dict[str, object]`` when possible.

### Function `is_span_dict`

```python
is_span_dict(value: object) -> TypeGuard[SpanDict]
```

Narrow callback span payloads; validates known keys when present.

### Function `run_key`

```python
run_key(run_id: UUID | str | None) -> str
```

Normalize callback run ids to dict-safe string keys.

### Function `span_children`

```python
span_children(parent: SpanDict) -> list[SpanDict]
```

Return (and initialize) the mutable ``children`` list on a span dict.

## `contextunity.router.modules.observability.contracts.BrainEventMixinHost`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

### Function `handle_llm_end`

```python
handle_llm_end(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

### Function `handle_llm_error`

```python
handle_llm_error(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

### Function `handle_llm_start`

```python
handle_llm_start(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

### Function `handle_tool_result`

```python
handle_tool_result(node_name: str | None, data: dict[str, object], run_id: UUID) -> None
```

## `contextunity.router.modules.observability.contracts.LangchainCallbackMixinHost`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

### Function `handle_model_end`

```python
handle_model_end(response: object, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

### Function `read_token_delta`

```python
read_token_delta(outputs: object) -> tuple[int, int, float] | None
```

## `contextunity.router.modules.observability.contracts.TracerHost`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

### Function `find_span_by_node`

```python
find_span_by_node(node_name: str) -> SpanDict | None
```

### Function `get_active_parent_list`

```python
get_active_parent_list(parent_run_id: UUID | None) -> list[SpanDict]
```

## `contextunity.router.modules.observability.langchain_handlers`

Path: `services/router/src/contextunity/router/modules/observability/langchain_handlers.py`

LangChain callback handler mixin for BrainAutoTracer.

### Class `LangchainCallbackMixin`

```python
class LangchainCallbackMixin
```

Mixin providing standard LangChain AsyncCallbackHandler methods.

### Function `propagate_chain_tokens_to_assistants`

```python
propagate_chain_tokens_to_assistants(span: SpanDict) -> None
```

Copy chain node token deltas onto assistant children still at zero.

## `contextunity.router.modules.observability.langchain_handlers.LangchainCallbackMixin`

Path: `services/router/src/contextunity/router/modules/observability/langchain_handlers.py`

### Function `handle_model_end`

```python
handle_model_end(response: object, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

Shared logic for LLM completion — token extraction, timing, cost.

### Function `on_chain_end`

```python
on_chain_end(outputs: dict[str, object], kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On chain end.

### Function `on_chain_start`

```python
on_chain_start(serialized: dict[str, object], inputs: dict[str, object], kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None, tags: list[str] | None = None) -> None
```

On chain start.

### Function `on_chat_model_end`

```python
on_chat_model_end(response: object, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On chat model end.

### Function `on_chat_model_start`

```python
on_chat_model_start(serialized: dict[str, object], messages: list[list[BaseMessage]], kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On chat model start.

### Function `on_llm_end`

```python
on_llm_end(response: object, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On llm end.

### Function `on_tool_end`

```python
on_tool_end(output: object, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On tool end.

### Function `on_tool_start`

```python
on_tool_start(serialized: dict[str, object], input_str: str, kwargs: object = {}, *, run_id: UUID, parent_run_id: UUID | None = None) -> None
```

On tool start.

### Function `read_token_delta`

```python
read_token_delta(outputs: object) -> tuple[int, int, float] | None
```

Read cumulative token usage from ``outputs`` (or its ``update`` envelope).

## `contextunity.router.modules.observability.langchain_usage`

Path: `services/router/src/contextunity/router/modules/observability/langchain_usage.py`

Token usage extraction helpers for LangChain callback responses.

### Class `AttributeCarrier`

```python
class AttributeCarrier
```

Generic attribute carrier for token usage metadata objects.

### Class `LangchainGeneration`

```python
class LangchainGeneration
```

Single generation chunk from a LangChain LLM result.

### Class `LangchainLLMResult`

```python
class LangchainLLMResult
```

Minimal LangChain LLM result surface for token extraction.

### Class `LangchainMessage`

```python
class LangchainMessage
```

Chat message attached to a generation chunk.

### Class `LangchainUsageDict`

```python
class LangchainUsageDict
```

Normalized token usage extracted from LangChain LLM responses.

### Function `extract_generation_text`

```python
extract_generation_text(response: object) -> str
```

Extract primary generation text from a LangChain LLM response object.

### Function `extract_langchain_usage`

```python
extract_langchain_usage(response: object) -> LangchainUsageDict
```

Extract token usage from classic and modern LangChain LLM response shapes.

## `contextunity.router.modules.observability.langfuse`

Path: `services/router/src/contextunity/router/modules/observability/langfuse.py`

Langfuse telemetry for LangGraph/LangChain.

### Class `LangfuseRequestCtx`

```python
class LangfuseRequestCtx
```

Trusted Langfuse settings plus request-controlled enablement.

### Function `flush`

```python
flush(langfuse_ctx: LangfuseRequestCtx | None = None) -> None
```

Flush pending langfuse events.

### Function `get_current_trace_context`

```python
get_current_trace_context() -> dict[str, str] | None
```

Retrieve the requested current trace context.

### Function `get_langfuse_callbacks`

```python
get_langfuse_callbacks(*, session_id: str | None = None, user_id: str | None = None, platform: str | None = None, tags: list[str] | None = None, langfuse_ctx: LangfuseRequestCtx | None = None) -> list['BaseCallbackHandler']
```

Return LangChain callback handlers for Langfuse tracing.

### Function `get_langfuse_trace_id`

```python
get_langfuse_trace_id() -> str
```

Extract the current Langfuse/OTel trace ID.

### Function `get_langfuse_trace_url`

```python
get_langfuse_trace_url(langfuse_ctx: LangfuseRequestCtx | None = None) -> str
```

Build a direct langfuse dashboard url for the current active trace.

### Function `retrieval_span`

```python
retrieval_span(*, name: str, input_data: dict[str, object] | None = None, langfuse_ctx: LangfuseRequestCtx | None = None) -> Generator[dict[str, object], None, None]
```

Create a Langfuse span for a retrieval-like operation.

### Function `trace_context`

```python
trace_context(*, session_id: str, platform: str, name: str = 'rag_request', user_id: str | None = None, trace_input: object | None = None, trace_metadata: dict[str, object] | None = None, trace_tags: list[str] | None = None, trace_id: str | None = None, parent_span_id: str | None = None, tenant_id: str | None = None, agent_id: str | None = None, graph_name: str | None = None, langfuse_ctx: LangfuseRequestCtx | None = None) -> Generator[object | None, None, None]
```

Open a Langfuse trace span for the current request; yield the trace object and flush on exit.

## `contextunity.router.modules.observability.langfuse.LangfuseRequestCtx`

Path: `services/router/src/contextunity/router/modules/observability/langfuse.py`

### Function `effective_host`

```python
effective_host() -> str
```

Return the Langfuse host URL, falling back to the shared config.

### Function `effective_project_id`

```python
effective_project_id() -> str
```

Return the Langfuse project ID, falling back to the shared config.

### Function `effective_public_key`

```python
effective_public_key() -> str
```

Return the instance public key, falling back to the shared config.

### Function `effective_secret_key`

```python
effective_secret_key() -> str
```

Effective secret key.

### Function `from_metadata`

```python
from_metadata(cls, metadata: dict[str, object] | None) -> 'LangfuseRequestCtx'
```

Extract langfuse settings from request execution metadata.

## `contextunity.router.modules.protocols`

Path: `services/router/src/contextunity/router/modules/protocols/__init__.py`

Protocols (external communication contracts).

## `contextunity.router.modules.protocols.a2a`

Path: `services/router/src/contextunity/router/modules/protocols/a2a.py`

A2A protocol -- agent-to-agent communication stubs for federated multi-agent workflows.

### Class `A2AMessage`

```python
class A2AMessage
```

Delegation message between agents.

## `contextunity.router.modules.protocols.a2ui`

Path: `services/router/src/contextunity/router/modules/protocols/a2ui.py`

A2UI protocol -- agent-to-UI event streaming stubs for real-time frontend updates.

### Class `A2UIWidget`

```python
class A2UIWidget
```

Structured UI widget emitted by agents.

## `contextunity.router.modules.protocols.agui`

Path: `services/router/src/contextunity/router/modules/protocols/agui/__init__.py`

AG-UI protocol adapter (migrated from `contextunity.router.integrations.agui`).

## `contextunity.router.modules.protocols.agui.contextunit_mapper`

Path: `services/router/src/contextunity/router/modules/protocols/agui/contextunit_mapper.py`

ContextUnit -> AG-UI mapping helpers.

### Function `contextunit_to_agui_event`

```python
contextunit_to_agui_event(unit: ContextUnit) -> AguiEventDict
```

Convert ContextUnit into a generic AG-UI event payload.

## `contextunity.router.modules.protocols.agui.events`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

AG-UI tool event definitions.

### Class `AguiEventDict`

```python
class AguiEventDict
```

Wire-format envelope for AG-UI tool-call events (serialized to JSON).

### Class `ToolCallArgs`

```python
class ToolCallArgs
```

Carries the resolved arguments for a tool invocation.

### Class `ToolCallEnd`

```python
class ToolCallEnd
```

Marks the end of a tool invocation (before result is available).

### Class `ToolCallResult`

```python
class ToolCallResult
```

Carries the return value of a completed tool invocation.

### Class `ToolCallStart`

```python
class ToolCallStart
```

Emitted when the agent begins a tool invocation.

## `contextunity.router.modules.protocols.agui.events.ToolCallArgs`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.events.ToolCallEnd`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.events.ToolCallResult`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.events.ToolCallStart`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.mapper`

Path: `services/router/src/contextunity/router/modules/protocols/agui/mapper.py`

AG-UI event mapper.

### Class `AguiMapper`

```python
class AguiMapper
```

Maps tool events to AG-UI protocol events.

## `contextunity.router.modules.protocols.agui.mapper.AguiMapper`

Path: `services/router/src/contextunity/router/modules/protocols/agui/mapper.py`

### Function `clear_tool_call`

```python
clear_tool_call(tool_name: str, *, tool_key: str | None = None) -> None
```

Clear tool call.

### Function `map_tool_args`

```python
map_tool_args(tool_name: str, args: JsonDict, *, tool_key: str | None = None) -> ToolCallArgs
```

Map tool args.

### Function `map_tool_end`

```python
map_tool_end(tool_name: str, *, tool_key: str | None = None) -> ToolCallEnd
```

Map tool end.

### Function `map_tool_result`

```python
map_tool_result(tool_name: str, result: JsonValue, *, tool_key: str | None = None) -> ToolCallResult
```

Map tool result.

### Function `map_tool_start`

```python
map_tool_start(tool_name: str, args: JsonDict | None = None, *, tool_key: str | None = None) -> ToolCallStart
```

Map tool start.

## `contextunity.router.modules.providers`

Path: `services/router/src/contextunity/router/modules/providers/__init__.py`

Data providers (sinks) -- storage backends, rate limiters, and external service adapters.

## `contextunity.router.modules.providers._async_iterate`

Path: `services/router/src/contextunity/router/modules/providers/_async_iterate.py`

Shared async-iteration helper for vendor SDK objects at provider boundaries.

### Function `async_iterate`

```python
async_iterate(stream_obj: object) -> AsyncIterator[object]
```

Iterate an async stream from a vendor SDK object.

## `contextunity.router.modules.providers.rate_limiter`

Path: `services/router/src/contextunity/router/modules/providers/rate_limiter.py`

Rate limiter for contextunity.router.

### Class `RateLimitExceeded`

```python
class RateLimitExceeded
```

Raised when a rate limit is exceeded.

### Class `RateLimitRemaining`

```python
class RateLimitRemaining
```

### Class `RateLimiter`

```python
class RateLimiter
```

Redis-based sliding window rate limiter for contextunity.router.

## `contextunity.router.modules.providers.rate_limiter.RateLimiter`

Path: `services/router/src/contextunity/router/modules/providers/rate_limiter.py`

### Function `check_or_raise`

```python
check_or_raise(identifier: str, limit: int, window_seconds: int) -> None
```

Check rate limit and raise RateLimitExceeded if exceeded.

### Function `get_remaining`

```python
get_remaining(identifier: str, limit: int, window_seconds: int) -> RateLimitRemaining
```

Return ``{limit, remaining, reset}`` for HTTP rate-limit response headers.

### Function `is_allowed`

```python
is_allowed(identifier: str, limit: int, window_seconds: int) -> bool
```

Check if the identifier is allowed to make a request.

## `contextunity.router.modules.providers.redis`

Path: `services/router/src/contextunity/router/modules/providers/redis.py`

Redis provider — shared async Redis pool for rate limiting, checkpointing, and revocation.

### Class `RedisProvider`

```python
class RedisProvider
```

Redis provider for AI Gateway shared state.

### Class `RedisRateLimitPipeline`

```python
class RedisRateLimitPipeline
```

Narrow redis-py pipeline surface used by ``RateLimiter``.

## `contextunity.router.modules.providers.redis.RedisProvider`

Path: `services/router/src/contextunity/router/modules/providers/redis.py`

### Function `close`

```python
close()
```

Close the Redis client connection pool.

### Function `connect`

```python
connect()
```

Establish connection to the Redis server.

### Function `delete`

```python
delete(key: str)
```

Delete a key from Redis.

### Function `from_url`

```python
from_url(cls, url: str) -> RedisProvider
```

Construct from a ``redis://`` URL (password and db encoded in the URL).

### Function `get`

```python
get(key: str) -> str | None
```

Fetch a value by key, auto-connecting if needed. Returns ``None`` when unavailable.

### Function `pipeline`

```python
pipeline() -> RedisRateLimitPipeline
```

Return a Redis pipeline for batching commands.

### Function `set`

```python
set(key: str, value: str, ex: int | None = None) -> None
```

Set a value for a key in Redis with optional expiration.

## `contextunity.router.modules.providers.redis.RedisRateLimitPipeline`

Path: `services/router/src/contextunity/router/modules/providers/redis.py`

### Function `execute`

```python
execute() -> list[object]
```

### Function `expire`

```python
expire(name: str, time: int) -> object
```

### Function `zadd`

```python
zadd(name: str, mapping: dict[str, float]) -> object
```

### Function `zcard`

```python
zcard(name: str) -> object
```

### Function `zremrangebyscore`

```python
zremrangebyscore(name: str, min: float, max: float) -> object
```

## `contextunity.router.modules.providers.storage`

Path: `services/router/src/contextunity/router/modules/providers/storage/__init__.py`

Storage providers.

## `contextunity.router.modules.providers.storage.brain`

Path: `services/router/src/contextunity/router/modules/providers/storage/brain.py`

Brain provider (calls contextunity.brain service via gRPC).

### Class `BrainProvider`

```python
class BrainProvider
```

Provider that delegates to contextunity.brain service using ContextUnit protocol.

## `contextunity.router.modules.providers.storage.brain.BrainProvider`

Path: `services/router/src/contextunity/router/modules/providers/storage/brain.py`

### Function `close`

```python
close()
```

Clean up resources.

### Function `read`

```python
read(query: str, *, limit: int = 5, filters: JsonDict | None = None) -> list[ContextUnit]
```

Retrieve from brain using contextunit protocol.

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Sink delegates to brain upsert via protobuf stub.

### Function `upsert`

```python
upsert(content: str, *, tenant_id: str = 'default', source_type: str = 'document', metadata: JsonDict | None = None) -> str
```

Upsert content to brain using contextunit protocol.

## `contextunity.router.modules.providers.storage.gcs`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

GCS provider (Google Cloud Storage).

### Class `GCSBlob`

```python
class GCSBlob
```

### Class `GCSBucket`

```python
class GCSBucket
```

### Class `GCSClient`

```python
class GCSClient
```

### Class `GCSListBlob`

```python
class GCSListBlob
```

Blob metadata returned by ``Bucket.list_blobs``.

### Class `GCSProvider`

```python
class GCSProvider
```

Google Cloud Storage provider.

### Function `list_gcs_blobs`

```python
list_gcs_blobs(bucket_name: str, *, prefix: str = '', max_results: int = 50) -> list[GCSBlobEntry]
```

List blobs in a bucket using a lazily imported GCS client.

## `contextunity.router.modules.providers.storage.gcs.GCSBlob`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `download_as_bytes`

```python
download_as_bytes() -> bytes
```

### Function `exists`

```python
exists() -> bool
```

### Function `upload_from_string`

```python
upload_from_string(data: str | bytes, content_type: str | None = None) -> None
```

## `contextunity.router.modules.providers.storage.gcs.GCSBucket`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `blob`

```python
blob(blob_name: str) -> GCSBlob
```

### Function `list_blobs`

```python
list_blobs(*, prefix: str = '', max_results: int | None = None) -> Iterable[GCSListBlob]
```

## `contextunity.router.modules.providers.storage.gcs.GCSClient`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `bucket`

```python
bucket(bucket_name: str) -> GCSBucket
```

## `contextunity.router.modules.providers.storage.gcs.GCSProvider`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `read`

```python
read(query: str, *, limit: int = 1, filters: JsonDict | None = None) -> list[ContextUnit]
```

Read a blob from gcs.

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Sink delegates to write.

### Function `write`

```python
write(data: ContextUnit) -> None
```

Write a blob to GCS.

## `contextunity.router.modules.providers.storage.vertex`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex.py`

Vertex provider (storage).

### Class `VertexProvider`

```python
class VertexProvider
```

Vertex AI Search retrieval provider — queries Discovery Engine datastores.

## `contextunity.router.modules.providers.storage.vertex.VertexProvider`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex.py`

### Function `read`

```python
read(query: str, *, limit: int = 5, filters: JsonDict | None = None) -> list[ContextUnit]
```

Read.

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Sink.

### Function `write`

```python
write(data: ContextUnit) -> None
```

Not yet implemented — reserved for future ingestion sink.

## `contextunity.router.modules.providers.storage.vertex_grounding`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex_grounding.py`

Vertex Grounding provider (native LLM grounding).

### Class `VertexGroundingCitation`

```python
class VertexGroundingCitation
```

Citation record extracted from Vertex grounding metadata.

### Function `generate_with_grounding`

```python
generate_with_grounding(*, query: str, messages: Sequence[object] | None = None, system_prompt: str | None = None, graph_facts: list[str] | None = None, style_prompt: str | None = None, filter: str | None = None) -> tuple[str, list[VertexGroundingCitation]]
```

Generate response using Vertex AI Gemini with native grounding.

## `contextunity.router.modules.providers.storage.vertex_search`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex_search.py`

Vertex AI Search — low-level async Discovery Engine client.

### Class `DiscoveryEngineSearchClient`

```python
class DiscoveryEngineSearchClient
```

### Function `search_vertex_ai_async`

```python
search_vertex_ai_async(*, query: str, max_results: int, source_type_filter: str | None = None, project_id: str, location: str = 'global', data_store_id: str) -> list[RetrievedDoc]
```

Execute a Discovery Engine search and return parsed results.

## `contextunity.router.modules.providers.storage.vertex_search.DiscoveryEngineSearchClient`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex_search.py`

### Function `search`

```python
search(request: object) -> AsyncIterable[object]
```

## `contextunity.router.modules.retrieval`

Path: `services/router/src/contextunity/router/modules/retrieval/__init__.py`

Retrieval module (orchestration and multi-source knowledge retrieval).

## `contextunity.router.modules.retrieval.orchestrator`

Path: `services/router/src/contextunity/router/modules/retrieval/orchestrator.py`

RetrievalOrchestrator: coordinate search across registered providers.

### Class `RetrievalOrchestrator`

```python
class RetrievalOrchestrator
```

Fan-out retrieval across IRead providers and merge results.

### Class `RetrievalResult`

```python
class RetrievalResult
```

Immutable result of a fan-out retrieval across multiple IRead providers.

## `contextunity.router.modules.retrieval.orchestrator.RetrievalOrchestrator`

Path: `services/router/src/contextunity/router/modules/retrieval/orchestrator.py`

### Function `search`

```python
search(query: QueryLike, *, limit: int = 5, filters: JsonDict | None = None, providers: list[str] | None = None) -> RetrievalResult
```

Search.

## `contextunity.router.modules.retrieval.pipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/pipeline.py`

Generic retrieval pipeline (non-RAG).

### Class `BaseRetrievalPipeline`

```python
class BaseRetrievalPipeline
```

A generic provider-based retrieval pipeline.

### Class `PipelineResult`

```python
class PipelineResult
```

Immutable result of a provider-based retrieval pipeline execution.

## `contextunity.router.modules.retrieval.pipeline.BaseRetrievalPipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/pipeline.py`

### Function `execute`

```python
execute(query: QueryLike, *, limit: int = 5, filters: JsonDict | None = None, providers: list[str] | None = None) -> PipelineResult
```

Execute the operation task.

## `contextunity.router.modules.retrieval.rag`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/__init__.py`

RAG retrieval module (orchestration + ranking + formatting).

## `contextunity.router.modules.retrieval.rag._ranking_vendor`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/_ranking_vendor.py`

Typed boundaries for Vertex AI Ranking API.

### Class `RankRequest`

```python
class RankRequest
```

### Class `RankResponse`

```python
class RankResponse
```

### Class `RankServiceAsyncClient`

```python
class RankServiceAsyncClient
```

### Class `RankedRecord`

```python
class RankedRecord
```

### Class `RankingRecord`

```python
class RankingRecord
```

### Function `load_rank_client`

```python
load_rank_client() -> RankServiceAsyncClient
```

Load and construct a Ranking API client.

### Function `load_rank_request_factory`

```python
load_rank_request_factory() -> type[RankRequest]
```

Return the ``RankRequest`` message constructor.

### Function `load_ranking_record_factory`

```python
load_ranking_record_factory() -> type[RankingRecord]
```

Return the ``RankingRecord`` message constructor.

## `contextunity.router.modules.retrieval.rag._ranking_vendor.RankServiceAsyncClient`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/_ranking_vendor.py`

### Function `rank`

```python
rank(*, request: object) -> RankResponse
```

### Function `ranking_config_path`

```python
ranking_config_path(*, project: str, location: str, ranking_config: str) -> str
```

## `contextunity.router.modules.retrieval.rag.background_tasks`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/background_tasks.py`

Strong references for fire-and-forget asyncio tasks in RAG retrieval.

### Function `spawn_background_task`

```python
spawn_background_task(coro: Coroutine[object, object, _T]) -> [_T]
```

Schedule *coro* and retain a strong reference until it completes.

## `contextunity.router.modules.retrieval.rag.citations`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/citations.py`

Citation extraction and deduplication for the RAG capability.

### Function `build_citations`

```python
build_citations(documents: list[RetrievedDoc], *, citations_books: int | None = None, citations_videos: int | None = None, citations_qa: int | None = None, citations_web: int | None = None, builders: dict[str, CitationBuilder] | None = None) -> list[Citation]
```

Build citations from RetrievedDoc list.

## `contextunity.router.modules.retrieval.rag.formatting`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/formatting/__init__.py`

Citation formatting -- renders RAG source references into markdown, numbered lists, or inline annotations.

## `contextunity.router.modules.retrieval.rag.formatting.citations`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/formatting/citations.py`

Citation formatter for UI schemas.

### Function `format_citations_to_ui`

```python
format_citations_to_ui(raw_citations: list[Citation], *, allowed_types: Iterable[str] | None = None) -> list[UICitation]
```

Convert brain Citation models to canonical UI citation schema (camelCase).

## `contextunity.router.modules.retrieval.rag.mmr`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/mmr.py`

Lightweight MMR selection to reduce near-duplicates.

### Function `mmr_select`

```python
mmr_select(*, query: str, candidates: list[RetrievedDoc], k: int, lambda_mult: float) -> list[RetrievedDoc]
```

Greedily select up to *k* documents by Maximal Marginal Relevance using Jaccard token overlap.

## `contextunity.router.modules.retrieval.rag.models`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/models.py`

RAG-specific runtime models.

### Class `BaseEntity`

```python
class BaseEntity
```

Pydantic base for RAG data models: allows field aliases and ignores unknown keys.

### Class `Citation`

```python
class Citation
```

UI-facing citation emitted by the RAG capability.

### Class `RetrievedDoc`

```python
class RetrievedDoc
```

Normalized document returned by RAG retrievers/providers/connectors.

## `contextunity.router.modules.retrieval.rag.parity`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/parity.py`

Dual-read parity harness for RAG retrieval providers.

### Class `DualReadHarness`

```python
class DualReadHarness
```

Runs a shadow retrieval in parallel and logs parity metrics.

### Class `ParityConfig`

```python
class ParityConfig
```

Settings controlling the dual-read shadow harness (sample rate, timeout, backend).

### Class `ParityMetrics`

```python
class ParityMetrics
```

Overlap and latency comparison between primary and shadow retrieval runs.

## `contextunity.router.modules.retrieval.rag.parity.DualReadHarness`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/parity.py`

### Function `compare`

```python
compare(*, query: str, primary_docs: list[RetrievedDoc], primary_ms: float, limit: int) -> None
```

Run shadow retrieval, compute overlap metrics, and log results.

### Function `should_run`

```python
should_run() -> bool
```

Return ``True`` if dual-read is enabled and this request is sampled.

## `contextunity.router.modules.retrieval.rag.pipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline.py`

Retrieval pipeline (pure orchestration).

### Class `RetrievalPipeline`

```python
class RetrievalPipeline
```

Orchestrates retrieval from multiple sources and builds citations.

### Class `RetrievalResult`

```python
class RetrievalResult
```

Return value for `RetrievalPipeline.execute`.

## `contextunity.router.modules.retrieval.rag.pipeline.RetrievalPipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline.py`

### Function `execute`

```python
execute(state: GraphState) -> RetrievalResult
```

Execute retrieval pipeline and return results.

## `contextunity.router.modules.retrieval.rag.pipeline_helpers`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline_helpers.py`

Pipeline helper functions for post-processing and utilities.

### Class `ContentEnvelope`

```python
class ContentEnvelope
```

### Function `coerce_doc_from_envelope`

```python
coerce_doc_from_envelope(env: object) -> RetrievedDoc | None
```

Convert ContextUnit envelope into RetrievedDoc when possible.

### Function `deduplicate_docs`

```python
deduplicate_docs(docs: list[RetrievedDoc]) -> list[RetrievedDoc]
```

Deduplicate retrieved documents by content hash.

### Function `get_graph_facts`

```python
get_graph_facts(state: GraphState) -> list[str]
```

Get graph facts from taxonomy concepts in state.

### Function `get_type_limits`

```python
get_type_limits(cfg: RagRetrievalSettings) -> dict[str, int]
```

Resolve per-type limits for RAG retrieval.

### Function `normalize_queries`

```python
normalize_queries(state: GraphState, user_query: str) -> list[str]
```

Normalize and limit retrieval queries.

### Function `select_top_per_type`

```python
select_top_per_type(ranked: list[RetrievedDoc], cfg: RagRetrievalSettings) -> list[RetrievedDoc]
```

Select top documents per source type based on config limits.

## `contextunity.router.modules.retrieval.rag.pipeline_retrieval`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline_retrieval.py`

Pipeline retrieval methods - providers, connectors, web.

### Class `RetrievalMixin`

```python
class RetrievalMixin
```

Mixin providing retrieval methods for RetrievalPipeline.

## `contextunity.router.modules.retrieval.rag.ranking`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/ranking.py`

Vertex AI Ranking API integration.

### Function `rerank_documents`

```python
rerank_documents(query: str, documents: list[RetrievedDoc], *, top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Rerank documents using Vertex AI Ranking API (async).

## `contextunity.router.modules.retrieval.rag.rerankers`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/__init__.py`

Reranker factory -- selects and instantiates the configured reranker backend (Vertex, none).

### Function `get_reranker`

```python
get_reranker(*, cfg: RagRetrievalSettings, provider: str) -> BaseReranker
```

Instantiate the reranker backend selected by *cfg*; fall back to ``NoopReranker`` when disabled or unknown.

## `contextunity.router.modules.retrieval.rag.rerankers.base`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/base.py`

Reranker abstraction -- base class defining the reranking contract for RAG result re-scoring.

### Class `BaseReranker`

```python
class BaseReranker
```

Abstract contract for reranking a list of ``RetrievedDoc`` by relevance.

## `contextunity.router.modules.retrieval.rag.rerankers.base.BaseReranker`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/base.py`

### Function `rerank`

```python
rerank(*, query: str, documents: list[RetrievedDoc], top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Return documents sorted by relevance.

## `contextunity.router.modules.retrieval.rag.rerankers.none`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/none.py`

No-op reranker -- pass-through that preserves original retrieval order (default fallback).

### Class `NoopReranker`

```python
class NoopReranker
```

Pass-through reranker — returns documents as-is (used when reranking is disabled).

## `contextunity.router.modules.retrieval.rag.rerankers.none.NoopReranker`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/none.py`

### Function `rerank`

```python
rerank(*, query: str, documents: list[RetrievedDoc], top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Return *documents* truncated to *top_n* without reordering.

## `contextunity.router.modules.retrieval.rag.rerankers.vertex`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/vertex.py`

Vertex AI Ranking API reranker -- re-scores RAG results using Google Cloud semantic ranking.

### Class `VertexReranker`

```python
class VertexReranker
```

Reranker backed by Vertex AI Discovery Engine ranking API.

## `contextunity.router.modules.retrieval.rag.rerankers.vertex.VertexReranker`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/vertex.py`

### Function `rerank`

```python
rerank(*, query: str, documents: list[RetrievedDoc], top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Send *documents* to the Vertex Ranking API and return them re-scored by semantic relevance to *query*.

## `contextunity.router.modules.retrieval.rag.runtime`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/runtime.py`

Per-request runtime settings for RAG (contextvars).

### Function `get_runtime_settings`

```python
get_runtime_settings() -> RuntimeRagSettings
```

Return the current task-local RAG settings, defaulting to an empty dict.

### Function `use_runtime_settings`

```python
use_runtime_settings(settings: RuntimeRagSettings | None) -> Generator[None]
```

Set *settings* as the active RAG runtime config for the current context; reset on exit.

## `contextunity.router.modules.retrieval.rag.settings`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/settings.py`

RAG / retrieval configuration (capability-specific).

### Class `RagRetrievalSettings`

```python
class RagRetrievalSettings
```

RAG retrieval and citation settings (UI-facing knobs).

### Function `get_effective_data_store_id`

```python
get_effective_data_store_id(*, runtime: RuntimeRagSettings | None = None) -> str
```

Resolve datastore id using runtime override when provided.

### Function `get_rag_retrieval_settings`

```python
get_rag_retrieval_settings(*, runtime: RuntimeRagSettings | None = None) -> RagRetrievalSettings
```

Load RagRetrievalSettings from env + apply runtime overrides.

### Function `resolve_data_store_id`

```python
resolve_data_store_id(rag_db_name: str | None = None) -> str
```

Resolve RAG datastore selection to an actual Vertex datastore id.

## `contextunity.router.modules.retrieval.rag.settings.RagRetrievalSettings`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/settings.py`

### Function `apply_runtime_overrides`

```python
apply_runtime_overrides(runtime: RuntimeRagSettings) -> 'RagRetrievalSettings'
```

Return a copy with runtime overrides applied, respecting env locks.

## `contextunity.router.modules.retrieval.rag.types`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/types.py`

RAG-specific types and schemas (citations, retrieval metadata).

### Class `RawCitation`

```python
class RawCitation
```

Raw citation dict produced by the brain (snake_case keys).

### Class `RetrievedDoc`

```python
class RetrievedDoc
```

Normalized document dict emitted by retrievers (snake_case keys).

### Class `RuntimeRagSettings`

```python
class RuntimeRagSettings
```

Per-user persisted runtime settings for RAG (host-owned).

### Class `UICitationBase`

```python
class UICitationBase
```

Base UI citation envelope (camelCase keys matching frontend contract).

### Class `UICitationBook`

```python
class UICitationBook
```

Book-source citation with chapter, page range, and optional quote.

### Class `UICitationQA`

```python
class UICitationQA
```

Q&A-source citation with original question and answer text.

### Class `UICitationUnknown`

```python
class UICitationUnknown
```

Fallback citation for sources that don't match a known type.

### Class `UICitationVideo`

```python
class UICitationVideo
```

Video-source citation with timestamp, video ID, and optional quote.

### Class `UICitationWeb`

```python
class UICitationWeb
```

Web-source citation with URL and summary.

## `contextunity.router.modules.retrieval.rag.vertex_parser`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/vertex_parser.py`

Vertex AI Search result parser — RAG domain logic.

### Class `SearchDocumentEnvelope`

```python
class SearchDocumentEnvelope
```

### Class `SearchResultEnvelope`

```python
class SearchResultEnvelope
```

### Function `parse_search_result`

```python
parse_search_result(result: object) -> RetrievedDoc | None
```

Parse Discovery Engine search result to RetrievedDoc.

## `contextunity.router.modules.tools`

Path: `services/router/src/contextunity/router/modules/tools/__init__.py`

Tool discovery and registration for dispatcher agent.

### Function `deregister_tool`

```python
deregister_tool(name: str, *, project_id: str = '') -> bool
```

Remove a tool from the registry by name.

### Function `discover_all_tools`

```python
discover_all_tools() -> list[BaseTool]
```

Discover all available tools from various sources.

### Function `discover_tools_for_project`

```python
discover_tools_for_project(project_id: str) -> list[BaseTool]
```

Discover shared tools plus tools registered for one project.

### Function `get_tool`

```python
get_tool(name: str) -> SecureTool | None
```

Get a tool by name from the global registry.

### Function `get_tool_for_project`

```python
get_tool_for_project(project_id: str, name: str) -> SecureTool | None
```

Get a tool by (project_id, name).

### Function `list_project_tools`

```python
list_project_tools(project_id: str) -> list[str]
```

List tool names registered for *project_id* via ``register_tool(project_id=...)``.

### Function `list_tools`

```python
list_tools() -> list[str]
```

List all registered tool names.

### Function `register_tool`

```python
register_tool(tool_instance: BaseTool, *, permission: str = '', scope: str = 'read', tenant: str = '', allowed_tenants: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}, project_id: str = '') -> None
```

Register a tool instance in the global or per-project registry.

## `contextunity.router.modules.tools.auth_context`

Path: `services/router/src/contextunity/router/modules/tools/auth_context.py`

Resolve the active ContextToken for Router tool execution.

### Function `resolve_tool_context_token`

```python
resolve_tool_context_token() -> ContextToken
```

Return the verified caller token for Brain-backed tools.

## `contextunity.router.modules.tools.brain_admin_tools`

Path: `services/router/src/contextunity/router/modules/tools/brain_admin_tools.py`

Router admin platform tools — Brain Admin RPC observability (admin:read gated).

### Function `get_analytics_summary`

```python
get_analytics_summary(tenant_id: str | None = None, hours: int | None = 24) -> JsonDict
```

Rich analytics summary via Brain AdminGetAnalyticsSummary (admin:read required).

### Function `list_platform_tenants`

```python
list_platform_tenants() -> list[JsonDict]
```

List tenants visible to the admin token via Brain ListTenants (admin:read required).

### Function `query_traces`

```python
query_traces(tenant_id: str | None = None, agent_id: str | None = None, hours: int | None = 24, limit: int = 50, offset: int = 0) -> ContextUnitPayload
```

Search agent traces via Brain AdminSearchTraces (admin:read required).

## `contextunity.router.modules.tools.brain_memory_tools`

Path: `services/router/src/contextunity/router/modules/tools/brain_memory_tools.py`

Brain Memory Tools for Dispatcher Agent.

### Function `learn_user_fact`

```python
learn_user_fact(user_id: str, key: str, value: str, tenant_id: str = 'default', confidence: float = 1.0) -> MemoryRecallResult
```

Store a persistent fact about the user.

### Function `recall_episodes`

```python
recall_episodes(user_id: str, tenant_id: str = 'default', limit: int = 5) -> MemoryStoreResult
```

Recall recent conversation episodes from long-term memory.

### Function `recall_user_facts`

```python
recall_user_facts(user_id: str, tenant_id: str = 'default') -> MemoryRecallResult
```

Recall all known facts about a user.

### Function `remember_episode`

```python
remember_episode(content: str, user_id: str, session_id: str, tenant_id: str = 'default', metadata: JsonDict | None = None) -> MemoryStoreResult
```

Store a conversation episode in long-term memory.

## `contextunity.router.modules.tools.brain_trace_tools`

Path: `services/router/src/contextunity/router/modules/tools/brain_trace_tools.py`

Brain Trace Tools for Router graphs.

### Function `log_execution_trace`

```python
log_execution_trace(tenant_id: str, agent_id: str, session_id: str, user_id: str | None, graph_name: str, tool_calls: list[ToolCallSummary], token_usage: TotalTokenUsage, timing_ms: int, steps: list[JsonDict] | None = None, platform: str = '', model_key: str = '', iterations: int = 0, message_count: int = 0, user_query: str = '', final_answer: str = '', metadata: JsonDict | None = None, provenance: list[str] | None = None, security_flags: JsonDict | None = None, record_episode: bool = True) -> TraceResult
```

Log a full execution trace to contextunity.brain for observability.

### Function `record_execution_episode`

```python
record_execution_episode(tenant_id: str, user_id: str | None, session_id: str, agent_id: str, user_query: str, final_answer: str, trace_id: str = '', tool_calls: list[ToolCallSummary] | None = None, token_usage: TotalTokenUsage | None = None, timing_ms: int = 0, platform: str = '') -> EpisodeResult
```

Record an execution episode in Brain's episodic memory.

## `contextunity.router.modules.tools.cognee`

Path: `services/router/src/contextunity/router/modules/tools/cognee.py`

Cognee graph building tool for local knowledge graph extraction.

### Class `CogneeGraphBuilder`

```python
class CogneeGraphBuilder
```

Local graph builder using cognee (no LLM calls required).

### Class `CogneeGraphTool`

```python
class CogneeGraphTool
```

Tool wrapper for cognee graph building.

## `contextunity.router.modules.tools.cognee.CogneeGraphBuilder`

Path: `services/router/src/contextunity/router/modules/tools/cognee.py`

### Function `build_graph`

```python
build_graph(content: str) -> tuple[list[JsonDict], list[JsonDict]]
```

Build knowledge graph from text content using cognee.

### Function `is_available`

```python
is_available() -> bool
```

Check if cognee is available.

## `contextunity.router.modules.tools.cognee.CogneeGraphTool`

Path: `services/router/src/contextunity/router/modules/tools/cognee.py`

### Function `run`

```python
run(content: str) -> CogneeResult
```

Run cognee graph extraction on content.

## `contextunity.router.modules.tools.connectors`

Path: `services/router/src/contextunity/router/modules/tools/connectors.py`

Connector tool wrappers.

### Class `ConnectorTool`

```python
class ConnectorTool
```

Minimal connector-as-tool wrapper.

## `contextunity.router.modules.tools.connectors.ConnectorTool`

Path: `services/router/src/contextunity/router/modules/tools/connectors.py`

### Function `run`

```python
run() -> list[ContextUnit]
```

Run the core execution loop.

## `contextunity.router.modules.tools.gcs_tools`

Path: `services/router/src/contextunity/router/modules/tools/gcs_tools.py`

GCS storage tools for Dispatcher Agent.

### Function `gcs_download`

```python
gcs_download(path: str, bucket: str = '') -> GCSResult
```

Download content from Google Cloud Storage.

### Function `gcs_list`

```python
gcs_list(prefix: str = '', bucket: str = '', max_results: int = 50) -> GCSResult
```

List blobs in a Google Cloud Storage bucket.

### Function `gcs_upload`

```python
gcs_upload(content: str, path: str, bucket: str = '', content_type: str = 'text/plain') -> GCSResult
```

Upload content to Google Cloud Storage.

## `contextunity.router.modules.tools.redis_memory`

Path: `services/router/src/contextunity/router/modules/tools/redis_memory.py`

Redis Memory Tool for Dispatcher Agent.

### Function `cache_query_result`

```python
cache_query_result(query: str, result: str, tenant_id: str | None = None, ttl_seconds: int = 1800) -> RedisMemoryResult
```

Cache a query result for faster future retrieval.

### Function `clear_memory`

```python
clear_memory(key: str | None = None, session_id: str | None = None, tenant_id: str | None = None) -> RedisMemoryResult
```

Clear memory entries from Redis.

### Function `get_cached_query`

```python
get_cached_query(query: str, tenant_id: str | None = None) -> RedisMemoryResult
```

Retrieve a cached query result.

### Function `get_redis_provider`

```python
get_redis_provider() -> RedisProvider
```

Get or create Redis provider singleton.

### Function `get_session_data`

```python
get_session_data(session_id: str, tenant_id: str | None = None) -> RedisMemoryResult
```

Retrieve all session data from Redis.

### Function `retrieve_memory`

```python
retrieve_memory(key: str, session_id: str, tenant_id: str | None = None) -> RedisMemoryResult
```

Retrieve a value from Redis memory.

### Function `store_memory`

```python
store_memory(key: str, value: str, session_id: str, tenant_id: str | None = None, ttl_seconds: int = 3600) -> RedisMemoryResult
```

Store a value in Redis memory with session and tenant isolation.

## `contextunity.router.modules.tools.schemas`

Path: `services/router/src/contextunity/router/modules/tools/schemas.py`

Centralized type definitions and models for contextunity.router.tools.

### Class `BaseToolResult`

```python
class BaseToolResult
```

The fundamental contract for all tool returns.

### Class `CogneeResult`

```python
class CogneeResult
```

Result of cognee graph extraction.

### Class `EpisodeResult`

```python
class EpisodeResult
```

Result of recording an episodic memory.

### Class `GCSBlobEntry`

```python
class GCSBlobEntry
```

Serialised blob metadata for GCS list operations.

### Class `GCSResult`

```python
class GCSResult
```

Result of GCS storage operations (upload/download/list).

### Class `MemoryRecallResult`

```python
class MemoryRecallResult
```

Result of fetching semantic/episodic memory.

### Class `MemoryRecord`

```python
class MemoryRecord
```

A single memory record returned from semantic/episodic recall.

### Class `MemoryStoreResult`

```python
class MemoryStoreResult
```

Result of storing short/long term context or knowledge.

### Class `PrivacyResult`

```python
class PrivacyResult
```

Result of privacy operations (anonymize, check_pii).

### Class `RedisMemoryResult`

```python
class RedisMemoryResult
```

Result of Redis memory operations.

### Class `SQLResult`

```python
class SQLResult
```

Result of SQL validation and execution.

### Class `SecurityResult`

```python
class SecurityResult
```

Result of security operations (shield scan, policy check, compliance).

### Class `SubAgentResult`

```python
class SubAgentResult
```

Result of sub-agent spawning.

### Class `ToolCallSummary`

```python
class ToolCallSummary
```

Summary of a single tool invocation.

### Class `TotalTokenUsage`

```python
class TotalTokenUsage
```

Total token usage for a graph run.

### Class `TraceResult`

```python
class TraceResult
```

Result of logging a full execution trace.

### Class `TraceStep`

```python
class TraceStep
```

A detailed step in the execution graph (rendered in ContextForge).

### Class `TraceTokens`

```python
class TraceTokens
```

Token usage for a single evaluation step.

## `contextunity.router.modules.tools.secure`

Path: `services/router/src/contextunity/router/modules/tools/secure.py`

SecureTool — BaseTool subclass with mandatory permission enforcement.

### Class `SecureTool`

```python
class SecureTool
```

BaseTool with mandatory permission enforcement.

## `contextunity.router.modules.tools.secure.SecureTool`

Path: `services/router/src/contextunity/router/modules/tools/secure.py`

### Function `mark_infra`

```python
mark_infra(cls, tool: BaseTool) -> SecureTool
```

Mark a tool as infrastructure — exempt from permission checks.

### Function `wrap`

```python
wrap(cls, tool: BaseTool, *, permission: str = '', scope: str = 'read', tenant: str = '', allowed_tenants: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> SecureTool
```

Wrap a raw BaseTool in SecureTool with permission enforcement.

## `contextunity.router.modules.tools.security_tools`

Path: `services/router/src/contextunity/router/modules/tools/security_tools.py`

contextunity.shield security tools for Dispatcher Agent.

### Function `audit_event`

```python
audit_event(event_type: str, description: str, tenant_id: str = 'default', actor: str = '', metadata: dict[str, str] | None = None) -> str
```

Log a security audit event to the contextunity.shield audit trail.

### Function `check_compliance`

```python
check_compliance(standards: list[str] | None = None) -> SecurityResult
```

Run a compliance audit on the current security posture.

### Function `check_policy`

```python
check_policy(action: str, resource: str, tenant_id: str = 'default', permissions: list[str] | None = None, token_id: str | None = None) -> SecurityResult
```

Check if an action is allowed by the contextunity.shield policy engine.

### Function `shield_scan`

```python
shield_scan(text: str, context: str = '', validators: list[str] | None = None) -> SecurityResult
```

Scan text for prompt injection, jailbreak attempts, and PII leaks.

## `contextunity.router.modules.tools.sql`

Path: `services/router/src/contextunity/router/modules/tools/sql.py`

Agnostic SQL tools for LangGraph-based agents.

### Class `SQLToolConfig`

```python
class SQLToolConfig
```

Configuration for SQL tools.

### Function `create_sql_tools`

```python
create_sql_tools(config: SQLToolConfig) -> list[BaseTool]
```

Create LangChain-compatible SQL tools bound to a specific config.

### Function `execute_sql`

```python
execute_sql(sql: str, *, config: SQLToolConfig) -> SQLResult
```

Execute validated SQL via the project-provided ``db_executor``.

### Function `validate_sql`

```python
validate_sql(sql: str, *, config: SQLToolConfig | None = None) -> SQLResult
```

Validate and sanitize SQL.  Return ``{"valid": True, "sql": cleaned}``

## `contextunity.router.modules.tools.subagent_tools`

Path: `services/router/src/contextunity/router/modules/tools/subagent_tools.py`

Sub-agent spawning tools for Dispatcher Agent.

### Function `spawn_subagent`

```python
spawn_subagent(task: JsonDict, agent_type: str = 'task_executor', strategy: str = 'sequential', tenant_id: str | None = None, session_id: str | None = None) -> SubAgentResult
```

Spawn a sub-agent to handle a specific task.

## `contextunity.router.modules.transformers`

Path: `services/router/src/contextunity/router/modules/transformers/__init__.py`

Framework adapters (Transformers) for ingestion stages.

## `contextunity.router.modules.transformers._ingestion_helpers`

Path: `services/router/src/contextunity/router/modules/transformers/_ingestion_helpers.py`

Shared helpers for RAG ingestion transformers resolving config from ContextUnit payloads.

### Function `payload_metadata`

```python
payload_metadata(unit_payload: ContextUnitPayload | None) -> tuple[ContextUnitPayload, JsonDict]
```

Return typed payload and L2 metadata dict from a ContextUnit wire payload.

### Function `resolve_rag_ingestion_config`

```python
resolve_rag_ingestion_config(payload: ContextUnitPayload, metadata: JsonDict, *, configured: RagIngestionConfig | None, default_loader: Callable[{'cls': 'ExprList', 'elements': []}, RagIngestionConfig]) -> RagIngestionConfig
```

Resolve ``RagIngestionConfig`` from payload content, metadata, or fallbacks.

## `contextunity.router.modules.transformers.base`

Path: `services/router/src/contextunity/router/modules/transformers/base.py`

Transformer base utilities -- shared helpers and abstract contracts for data transformation steps.

### Class `Transformer`

```python
class Transformer
```

Convenience base for JSON-configured Router transformers.

## `contextunity.router.modules.transformers.base.Transformer`

Path: `services/router/src/contextunity/router/modules/transformers/base.py`

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Apply this transformer’s logic to *unit* and return the mutated result.

### Function `with_provenance`

```python
with_provenance(unit: ContextUnit, step: str) -> ContextUnit
```

Append *step* to *unit.provenance* and return the unit for chaining.

## `contextunity.router.modules.transformers.graph`

Path: `services/router/src/contextunity/router/modules/transformers/graph.py`

Transformer: CleanText + taxonomy.json -> knowledge_graph.pickle.

### Class `GraphTransformer`

```python
class GraphTransformer
```

Ingestion-stage transformer: wraps ``build_graph_from_clean_text`` as a ContextUnit pipeline step.

### Function `build_graph_from_clean_text`

```python
build_graph_from_clean_text(*, config: RagIngestionConfig, core_cfg: BrainConfig, workers: int = 0, overwrite: bool = True) -> str
```

Aggregate clean-text JSONL for each source type, run ``GraphBuilder``

## `contextunity.router.modules.transformers.graph.GraphTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/graph.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

Extract ``RagIngestionConfig`` and ``BrainConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.transformers.keyphrases`

Path: `services/router/src/contextunity/router/modules/transformers/keyphrases.py`

Keyphrase extraction transformer.

### Class `Keyphrase`

```python
class Keyphrase
```

JSON-serializable keyphrase record stored in metadata / struct_data.

### Class `KeyphraseConfig`

```python
class KeyphraseConfig
```

Configuration for KeyphraseTransformer.

### Class `KeyphraseTransformer`

```python
class KeyphraseTransformer
```

Extract keyphrases from document content and enrich metadata.

## `contextunity.router.modules.transformers.keyphrases.KeyphraseTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/keyphrases.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

Validate *params* via ``KeyphraseConfig`` and replace the active config.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Extract keyphrases from unit content via LLM and store them in

## `contextunity.router.modules.transformers.metadata`

Path: `services/router/src/contextunity/router/modules/transformers/metadata.py`

Metadata mapping transformer (pure-ish).

### Class `MetadataTransformer`

```python
class MetadataTransformer
```

Deterministic metadata normalization hook — ensures ``payload`` is a dict.

## `contextunity.router.modules.transformers.metadata.MetadataTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/metadata.py`

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Normalize payload to a shallow dict copy and mark provenance.

## `contextunity.router.modules.transformers.ner`

Path: `services/router/src/contextunity/router/modules/transformers/ner.py`

Named Entity Recognition (NER) transformer.

### Class `NERConfig`

```python
class NERConfig
```

Configuration for NERTransformer.

### Class `NEREntity`

```python
class NEREntity
```

JSON-serializable NER entity record stored in metadata / struct_data.

### Class `NERTransformer`

```python
class NERTransformer
```

Extract named entities from document content and enrich metadata.

## `contextunity.router.modules.transformers.ner.NERTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/ner.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

Configure ner transformer.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Extract named entities from unit content and enrich metadata.

## `contextunity.router.modules.transformers.ontology`

Path: `services/router/src/contextunity/router/modules/transformers/ontology.py`

Transformer: taxonomy.json -> ontology.json (schema-first).

### Class `OntologyTransformer`

```python
class OntologyTransformer
```

Ingestion stage transformer: taxonomy.json -> ontology.json.

### Function `build_ontology_from_taxonomy`

```python
build_ontology_from_taxonomy(*, config: RagIngestionConfig, overwrite: bool = True) -> Path
```

Generate ``ontology.json`` containing entity type and relation label whitelists

## `contextunity.router.modules.transformers.ontology.OntologyTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/ontology.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

Extract ``RagIngestionConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.transformers.shadow`

Path: `services/router/src/contextunity/router/modules/transformers/shadow.py`

Transformer: CleanText + taxonomy + graph -> ShadowRecords (per type).

### Class `ShadowTransformer`

```python
class ShadowTransformer
```

Ingestion-stage transformer: wraps ``build_shadow_records`` as a ContextUnit pipeline step.

### Function `build_shadow_records`

```python
build_shadow_records(*, config: RagIngestionConfig, core_cfg: BrainConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[str, str]
```

Run all source-type plugins in parallel to produce shadow JSONL files.

## `contextunity.router.modules.transformers.shadow.ShadowTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/shadow.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

Extract ``RagIngestionConfig`` and ``BrainConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.transformers.summarization`

Path: `services/router/src/contextunity/router/modules/transformers/summarization.py`

Summarization transformer (stub).

### Class `SummarizationTransformer`

```python
class SummarizationTransformer
```

Stub — registered as ``summarizer`` but not yet wired to an LLM; only marks provenance.

## `contextunity.router.modules.transformers.summarization.SummarizationTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/summarization.py`

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

No-op: append provenance tag and return the unit unchanged.

## `contextunity.router.modules.transformers.taxonomy`

Path: `services/router/src/contextunity/router/modules/transformers/taxonomy.py`

Transformer: CleanText -> taxonomy.json.

### Class `TaxonomyTransformer`

```python
class TaxonomyTransformer
```

Ingestion stage transformer: CleanText -> taxonomy.json.

### Function `build_taxonomy_from_clean_text`

```python
build_taxonomy_from_clean_text(*, config: RagIngestionConfig, core_cfg: BrainConfig, force: bool = False, workers: int = 0) -> str
```

Delegate to ``build_taxonomy`` to extract a concept hierarchy from clean-text JSONL.

## `contextunity.router.modules.transformers.taxonomy.TaxonomyTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/taxonomy.py`

### Function `configure`

```python
configure(params: dict[str, object] | None) -> None
```

Extract ``RagIngestionConfig`` and ``BrainConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.types`

Path: `services/router/src/contextunity/router/modules/types/__init__.py`

Shared router-level wire types (no service domain models).

## `contextunity.router.modules.types.json_wire`

Path: `services/router/src/contextunity/router/modules/types/json_wire.py`

JSON-like wire values for tool results, AG-UI payloads, and tracing.

## `contextunity.router.service`

Path: `services/router/src/contextunity/router/service/__init__.py`

Router gRPC service package.

## `contextunity.router.service.decorators`

Path: `services/router/src/contextunity/router/service/decorators.py`

gRPC error handling decorators for contextunity.router dispatcher service.

### Function `grpc_error_handler`

```python
grpc_error_handler(method: Callable[P, Coroutine[object, object, ContextUnit]]) -> Callable[P, Coroutine[object, object, ContextUnit]]
```

Wrap a unary gRPC method with the router's error response factory.

### Function `grpc_stream_error_handler`

```python
grpc_stream_error_handler(method: Callable[P, AsyncIterator[ContextUnit]]) -> Callable[P, AsyncIterator[ContextUnit]]
```

Wrap a streaming gRPC method with the router's error response factory.

## `contextunity.router.service.dispatcher_service`

Path: `services/router/src/contextunity/router/service/dispatcher_service.py`

Dispatcher Agent gRPC Service.

### Class `DispatcherService`

```python
class DispatcherService
```

Dispatcher Agent gRPC Service implementation.

## `contextunity.router.service.graph_registration`

Path: `services/router/src/contextunity/router/service/graph_registration.py`

Graph registration helpers for RegisterManifest.

### Function `deregister_project_graphs`

```python
deregister_project_graphs(*, project_tools: ProjectToolMap, project_graphs: ProjectGraphMap, project_router_callbacks: RouterCallbackMap, project_configs: ProjectConfigMap | None = None, project_id: str) -> list[str]
```

Remove all tools and graph registry entries for a project.

### Function `register_graph_for_project`

```python
register_graph_for_project(project_id: str, graph_config: GraphEntry, *, available_tools: set[str] | None = None) -> str
```

Compile and register a project graph under a namespaced registry key.

## `contextunity.router.service.helpers`

Path: `services/router/src/contextunity/router/service/helpers.py`

Payload construction and config extraction for Router gRPC service handlers.

## `contextunity.router.service.interceptors`

Path: `services/router/src/contextunity/router/service/interceptors.py`

gRPC interceptor for contextunity.router permission enforcement.

### Class `RouterPermissionInterceptor`

```python
class RouterPermissionInterceptor
```

Router-specific permission interceptor.

## `contextunity.router.service.introspection_contract`

Path: `services/router/src/contextunity/router/service/introspection_contract.py`

Shared wire contract and sanitizers for ``IntrospectRegistrations``.

### Class `IntrospectionGraphEdgeWire`

```python
class IntrospectionGraphEdgeWire
```

Graph edge in client typed view (CLI/TUI); JSON wire uses key ``from``.

### Class `IntrospectionGraphJsonWire`

```python
class IntrospectionGraphJsonWire
```

Single graph as emitted on the introspection JSON wire.

### Class `IntrospectionGraphNodeWire`

```python
class IntrospectionGraphNodeWire
```

Graph node in introspection output.

### Class `IntrospectionGraphWire`

```python
class IntrospectionGraphWire
```

Single graph in client typed view (CLI/TUI); router contract, not CLI-only.

### Class `IntrospectionPolicyWire`

```python
class IntrospectionPolicyWire
```

Sanitized policy section from introspection.

### Class `IntrospectionProjectJsonWire`

```python
class IntrospectionProjectJsonWire
```

One project as emitted by router ``IntrospectionMixin`` (L2, pre-client parse).

### Class `IntrospectionProjectWire`

```python
class IntrospectionProjectWire
```

One project in client typed view after parse (CLI implements parse today).

### Class `IntrospectionServiceWire`

```python
class IntrospectionServiceWire
```

Service toggles in introspection output.

### Class `IntrospectionToolWire`

```python
class IntrospectionToolWire
```

Tool entry in introspection output.

### Function `build_introspection_project_json`

```python
build_introspection_project_json(*, project_id: str, tools: list[IntrospectionToolWire], graphs: dict[str, IntrospectionGraphJsonWire], services: dict[str, IntrospectionServiceWire], policy: IntrospectionPolicyWire) -> IntrospectionProjectJsonWire
```

Assemble one project record for ``IntrospectRegistrations`` payload.

### Function `build_introspection_tools_from_config`

```python
build_introspection_tools_from_config(tools_raw: object) -> list[IntrospectionToolWire]
```

Build tool rows from in-memory manifest ``tools`` config.

### Function `introspection_registrations_payload`

```python
introspection_registrations_payload(projects: list[IntrospectionProjectJsonWire]) -> dict[str, object]
```

Wrap projects for ``make_response`` (L3 ``ContextUnit`` open map).

### Function `sanitize_introspection_edge`

```python
sanitize_introspection_edge(edge: dict[str, object]) -> IntrospectionGraphEdgeJsonWire
```

Keep edge structure for JSON wire (key ``from``), drop internals.

### Function `sanitize_introspection_graph`

```python
sanitize_introspection_graph(graph_key: str, gdata: dict[str, object]) -> IntrospectionGraphJsonWire
```

Sanitize a single graph entry for introspection JSON wire.

### Function `sanitize_introspection_node`

```python
sanitize_introspection_node(node: dict[str, object]) -> IntrospectionGraphNodeWire
```

Strip secrets from a manifest node dict, keep observable fields.

### Function `sanitize_introspection_policy`

```python
sanitize_introspection_policy(policy: dict[str, object]) -> IntrospectionPolicyWire
```

Strip secret refs from policy for introspection wire.

### Function `sanitize_introspection_services`

```python
sanitize_introspection_services(raw: object) -> dict[str, IntrospectionServiceWire]
```

Narrow manifest ``services`` map for introspection wire.

## `contextunity.router.service.local`

Path: `services/router/src/contextunity/router/service/local.py`

Local factory for ContextRouter gracefully degraded execution.

### Function `create_local_router`

```python
create_local_router()
```

Create a gracefully degraded local Router service.

## `contextunity.router.service.mixins`

Path: `services/router/src/contextunity/router/service/mixins/__init__.py`

Dispatcher service mixins -- modular RPC handler groups (execution, registration, persistence, introspection).

## `contextunity.router.service.mixins.execution`

Path: `services/router/src/contextunity/router/service/mixins/execution/__init__.py`

Execution mixin package -- agent, node, and dispatcher execution RPC handlers.

### Class `ExecutionMixin`

```python
class ExecutionMixin
```

Mixin providing ExecuteAgent, ExecuteDispatcher, StreamDispatcher, ExecuteNode handlers.

## `contextunity.router.service.mixins.execution.agent`

Path: `services/router/src/contextunity/router/service/mixins/execution/agent.py`

ExecuteAgent and StreamAgent mixin -- handles unary and streaming agent invocation RPCs.

### Class `AgentExecutionMixin`

```python
class AgentExecutionMixin
```

Mixin providing ``ExecuteAgent`` and ``StreamAgent`` gRPC handlers.

## `contextunity.router.service.mixins.execution.agent.AgentExecutionMixin`

Path: `services/router/src/contextunity/router/service/mixins/execution/agent.py`

### Function `ExecuteAgent`

```python
ExecuteAgent(request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]) -> ContextUnit
```

Execute a specific named agent/graph (unary RPC).

### Function `StreamAgent`

```python
StreamAgent(request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]) -> AsyncIterator[ContextUnit]
```

Stream agent/graph execution with per-node progress events.

## `contextunity.router.service.mixins.execution.dispatcher`

Path: `services/router/src/contextunity/router/service/mixins/execution/dispatcher.py`

ExecuteDispatcher and StreamDispatcher mixin.

### Class `DispatcherExecutionMixin`

```python
class DispatcherExecutionMixin
```

Mixin providing ``ExecuteDispatcher`` and ``StreamDispatcher`` gRPC handlers.

## `contextunity.router.service.mixins.execution.dispatcher.DispatcherExecutionMixin`

Path: `services/router/src/contextunity/router/service/mixins/execution/dispatcher.py`

### Function `ExecuteDispatcher`

```python
ExecuteDispatcher(request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]) -> ContextUnit
```

Execute the dispatcher agent (unary RPC).

### Function `StreamDispatcher`

```python
StreamDispatcher(request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]) -> AsyncIterator[ContextUnit]
```

Stream dispatcher agent execution with per-event progress.

## `contextunity.router.service.mixins.execution.helpers`

Path: `services/router/src/contextunity/router/service/mixins/execution/helpers.py`

Shared state preparation and response formatting for execution mixin handlers.

### Function `build_execution_token`

```python
build_execution_token(token: ContextToken, *, agent_id: str | None = None, platform: str | None = None) -> ContextToken
```

Attenuate a project token for graph execution.

### Function `build_run_config`

```python
build_run_config(user_config: GraphRunConfigInput | None, callbacks: list[BaseCallbackHandler], *, default_recursion_limit: int | None = None) -> RunnableConfig
```

Build a ``RunnableConfig`` from validated execution payload config and callbacks.

### Function `extract_answer`

```python
extract_answer(result: GraphResult) -> str
```

Extract final answer content from graph result.

### Function `extract_last_user_msg`

```python
extract_last_user_msg(input_data: GraphInput) -> str
```

Extract the last user message from execution input.

### Function `extract_state_update_from_chain_output`

```python
extract_state_update_from_chain_output(output: object) -> dict[str, object]
```

Normalize ``on_chain_end`` output into a LangGraph state update dict.

### Function `get_registered_project_config`

```python
get_registered_project_config(configs: ProjectConfigMap, tenant_id: str, *, project_id: str | None = None) -> RegisteredProjectConfig
```

Resolve runtime registration store entry for execution.

### Function `invoke_graph`

```python
invoke_graph(graph: RunnableGraph, execution_input: GraphInput, *, run_config: RunnableConfig) -> object
```

Call ``graph.ainvoke`` when the resolved registry object is a compiled graph.

### Function `iter_graph_events`

```python
iter_graph_events(graph: RunnableGraph, execution_input: GraphInput, *, run_config: RunnableConfig) -> AsyncIterator[dict[str, object]]
```

Stream LangGraph events from a resolved registry graph.

### Function `log_execution_trace`

```python
log_execution_trace(*, auto_tracer: BrainAutoTracer, result: GraphResult, token: ContextToken | None, tenant_id: str, params: ExecuteAgentPayload, metadata: ExecutionMetadata, effective_user_id: str | None, graph_name: str, wall_ms: int, last_user_msg: str, guard_result: ShieldCheckResult | None, execution_input: GraphInput, stream: bool = False, error: str = '') -> None
```

Log execution trace to Brain via brain_trace_tools.

### Function `merge_token_usage`

```python
merge_token_usage(auto_tracer: BrainAutoTracer, state: GraphResult) -> TotalTokenUsage
```

Merge token usage from AutoTracer callbacks and graph state.

### Function `prepare_execution`

```python
prepare_execution(params: ExecuteAgentPayload, tenant_id: str, token: ContextToken, tenant_configs: ProjectConfigMap) -> ExecutionContext
```

Prepare execution input, metadata, and callbacks.

### Function `project_id_from_agent_id`

```python
project_id_from_agent_id(agent_id: str | None) -> str | None
```

Extract project id from ExecuteAgent's graph selector when present.

### Function `resolve_dispatcher_tenant_id`

```python
resolve_dispatcher_tenant_id(tenant_id: str, token: ContextToken) -> str
```

Resolve tenant for dispatcher entrypoints.

### Function `resolve_execution_project_id`

```python
resolve_execution_project_id(*, graph_selector: str, resolved_graph_name: str) -> str
```

Resolve the registration project id for execution and callback lookup.

### Function `resolve_graph`

```python
resolve_graph(graph_name: str, tenant_id: str, project_graphs: ProjectGraphMap) -> ResolvedGraph
```

Resolve graph name and build a compiled graph from the registry.

### Function `resolve_recursion_limit`

```python
resolve_recursion_limit(project_config: RegisteredProjectConfig | None, registry_graph_name: str, graph: RunnableGraph) -> int | None
```

Derive a runtime ``recursion_limit`` from the manifest's ``config.max_retries``.

### Function `serialize_messages`

```python
serialize_messages(result: GraphResult) -> GraphResult
```

Convert LangChain BaseMessage objects in ``result["messages"]`` to plain dicts.

## `contextunity.router.service.mixins.execution.metadata_helpers`

Path: `services/router/src/contextunity/router/service/mixins/execution/metadata_helpers.py`

Helpers for building typed dispatcher execution metadata from wire payloads.

### Function `copy_execution_metadata`

```python
copy_execution_metadata(metadata: ExecutionMetadata) -> ExecutionMetadata
```

Return a shallow copy of execution metadata for safe mutation.

### Function `execution_metadata_for_trace`

```python
execution_metadata_for_trace(metadata: ExecutionMetadata) -> dict[str, object]
```

Widen typed execution metadata for Langfuse trace context.

### Function `execution_metadata_from_payload`

```python
execution_metadata_from_payload(meta: JsonDict, *, model_key: str | None = None, project_id: str | None = None, project_config: RegisteredProjectConfig | None = None, system_prompt: str | None = None) -> ExecutionMetadata
```

Narrow L2 ``JsonDict`` client metadata into ``ExecutionMetadata``.

### Function `merge_json_metadata`

```python
merge_json_metadata(parts: JsonDict = ()) -> JsonDict
```

Shallow-merge JSON metadata dicts with L2-valid values only.

## `contextunity.router.service.mixins.execution.node`

Path: `services/router/src/contextunity/router/service/mixins/execution/node.py`

ExecuteNode mixin -- handles single-node execution RPCs for graph debugging and testing.

### Class `NodeExecutionMixin`

```python
class NodeExecutionMixin
```

Mixin providing the ``ExecuteNode`` gRPC handler for single-node execution.

## `contextunity.router.service.mixins.execution.node.NodeExecutionMixin`

Path: `services/router/src/contextunity/router/service/mixins/execution/node.py`

### Function `ExecuteNode`

```python
ExecuteNode(request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]) -> ContextUnit
```

Execute a single node from a compiled graph (unary RPC).

## `contextunity.router.service.mixins.execution.types`

Path: `services/router/src/contextunity/router/service/mixins/execution/types.py`

Named type aliases for execution mixins.

### Class `ExecutionContext`

```python
class ExecutionContext
```

Prepared execution context returned by :func:`prepare_execution`.

### Class `GraphRunConfigInput`

```python
class GraphRunConfigInput
```

RunnableConfig keys accepted from gRPC execution payloads.

### Class `ResolvedGraph`

```python
class ResolvedGraph
```

Result of :func:`~contextunity.router.service.mixins.execution.helpers.resolve_graph`.

### Function `coerce_graph_run_config_input`

```python
coerce_graph_run_config_input(raw: dict[str, WireValue] | GraphRunConfigInput | None) -> GraphRunConfigInput | None
```

Coerce L3 wire config to L4 ``GraphRunConfigInput`` (single choke point).

## `contextunity.router.service.mixins.introspection`

Path: `services/router/src/contextunity/router/service/mixins/introspection.py`

Introspection mixin — sanitized manifest query for observability.

### Class `IntrospectionMixin`

```python
class IntrospectionMixin
```

Mixin providing IntrospectRegistrations RPC.

## `contextunity.router.service.mixins.introspection.IntrospectionMixin`

Path: `services/router/src/contextunity/router/service/mixins/introspection.py`

### Function `IntrospectRegistrations`

```python
IntrospectRegistrations(request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]) -> ContextUnit
```

Return sanitized manifest data for registered projects.

## `contextunity.router.service.mixins.persistence`

Path: `services/router/src/contextunity/router/service/mixins/persistence.py`

Persistence mixin — Redis-backed registration recovery.

### Class `PersistenceMixin`

```python
class PersistenceMixin
```

Mixin providing Redis-backed registration persistence and recovery.

## `contextunity.router.service.mixins.persistence.PersistenceMixin`

Path: `services/router/src/contextunity/router/service/mixins/persistence.py`

### Function `restore_registrations`

```python
restore_registrations()
```

Restore all project registrations from Redis.

## `contextunity.router.service.mixins.registration`

Path: `services/router/src/contextunity/router/service/mixins/registration.py`

Registration mixin — RegisterManifest and project graph registration.

### Class `RegistrationMixin`

```python
class RegistrationMixin
```

Mixin providing RegisterManifest, and graph management.

## `contextunity.router.service.mixins.registration.RegistrationMixin`

Path: `services/router/src/contextunity/router/service/mixins/registration.py`

### Function `RegisterManifest`

```python
RegisterManifest(request: ContextUnit, context: ServicerContext[ContextUnit, ContextUnit]) -> ContextUnit
```

Register project tools and graph via manifest or pre-compiled bundle.

## `contextunity.router.service.mixins.stream`

Path: `services/router/src/contextunity/router/service/mixins/stream.py`

Stream mixin — ToolExecutorStream bidi stream handler.

### Class `StreamHost`

```python
class StreamHost
```

### Class `StreamMixin`

```python
class StreamMixin
```

Mixin providing ToolExecutorStream bidi RPC handler.

## `contextunity.router.service.mixins.stream.StreamHost`

Path: `services/router/src/contextunity/router/service/mixins/stream.py`

### Function `stream_reader`

```python
stream_reader(request_iterator: AsyncIterator, manager: StreamExecutorManager, send_queue: [dict[str, object] | None], context: ServicerContext[, ], auth_ctx: VerifiedAuthContext) -> None
```

## `contextunity.router.service.mixins.stream.StreamMixin`

Path: `services/router/src/contextunity/router/service/mixins/stream.py`

### Function `ToolExecutorStream`

```python
ToolExecutorStream(request_iterator: AsyncIterator, context: ServicerContext[, ]) -> AsyncIterator
```

Handle bidirectional stream for project-side tool execution.

### Function `stream_reader`

```python
stream_reader(request_iterator: AsyncIterator, manager: StreamExecutorManager, send_queue: [dict[str, object] | None], context: ServicerContext[, ], auth_ctx: VerifiedAuthContext) -> None
```

Read incoming messages from project stream.

## `contextunity.router.service.payloads`

Path: `services/router/src/contextunity/router/service/payloads.py`

Payload models for Router gRPC service.

### Class `DispatcherResponsePayload`

```python
class DispatcherResponsePayload
```

Payload for dispatcher response.

### Class `ExecuteAgentPayload`

```python
class ExecuteAgentPayload
```

Payload for ExecuteAgent RPC.

### Class `ExecuteDispatcherPayload`

```python
class ExecuteDispatcherPayload
```

Payload for ExecuteDispatcher RPC.

### Class `ExecuteNodePayload`

```python
class ExecuteNodePayload
```

Payload for ExecuteNode RPC.

### Class `GraphEntry`

```python
class GraphEntry
```

Graph definition for manifest registration.

### Class `MessagePayload`

```python
class MessagePayload
```

Message in conversation.

### Class `RegisterManifestPayload`

```python
class RegisterManifestPayload
```

Payload for RegisterManifest RPC.

### Class `StreamDispatcherEventPayload`

```python
class StreamDispatcherEventPayload
```

Payload for streaming dispatcher events.

### Class `ToolConfig`

```python
class ToolConfig
```

Inline tool registration entry in a manifest bundle.

## `contextunity.router.service.payloads.GraphEntry`

Path: `services/router/src/contextunity/router/service/payloads.py`

### Function `validate_template_shape`

```python
validate_template_shape() -> 'GraphEntry'
```

Enforce mutual exclusion of graph sources (inline / template / builtin).

## `contextunity.router.service.registration_auth`

Path: `services/router/src/contextunity/router/service/registration_auth.py`

Registration token verification helpers.

### Function `build_registration_verifier`

```python
build_registration_verifier(*, token_str: str, project_id: str) -> VerifierBackend
```

Build a verifier backend for registration/auth bootstrap.

### Function `extract_registration_token_string`

```python
extract_registration_token_string(context: ServicerContext[ContextUnit, ContextUnit]) -> str
```

Extract bearer token from gRPC metadata for registration RPCs.

### Function `get_verified_registration_auth_context`

```python
get_verified_registration_auth_context(context: ServicerContext[ContextUnit, ContextUnit], *, project_id: str) -> VerifiedAuthContext
```

Verify registration token and return canonical auth context.

## `contextunity.router.service.registration_projection`

Path: `services/router/src/contextunity/router/service/registration_projection.py`

L4 projection from RouterRegistrationBundle wire dict to RegisteredProjectConfig.

### Function `coerce_compiler_node_spec`

```python
coerce_compiler_node_spec(raw: JsonDict) -> CompilerNodeSpec
```

Narrow a graph entry node dict into ``CompilerNodeSpec`` (bundle wire → L4 store).

### Function `nodes_from_graph_map`

```python
nodes_from_graph_map(graph_map: JsonDict) -> list[CompilerNodeSpec]
```

Merge denormalized ``nodes[]`` from all graph entries in the bundle.

### Function `registered_project_config_from_bundle`

```python
registered_project_config_from_bundle(bundle: ContextUnitPayload, graph_map: JsonDict) -> RegisteredProjectConfig
```

Project ``RegisterManifest`` bundle fields into the runtime store shape.

### Function `registered_project_config_from_persisted`

```python
registered_project_config_from_persisted(payload: dict[str, object], graph_map: JsonDict) -> RegisteredProjectConfig
```

Rebuild ``RegisteredProjectConfig`` from a Redis-persisted bundle payload.

### Function `tools_from_graph_federated_tools`

```python
tools_from_graph_federated_tools(bundle: ContextUnitPayload, *, project_id: str) -> list[RegisteredToolEntry]
```

Project graph-scoped federated tool metadata into registered tool entries.

## `contextunity.router.service.registration_redis`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

Typed Redis persistence for RegisterManifest recovery.

### Class `AsyncRegistrationRedisClient`

```python
class AsyncRegistrationRedisClient
```

Typed async Redis client for registration persistence.

### Class `RegistrationRedisOps`

```python
class RegistrationRedisOps
```

Async Redis operations required for registration persistence.

### Class `RegistrationRedisStore`

```python
class RegistrationRedisStore
```

Registration bundle CRUD against Redis with typed wire parsing.

### Function `open_registration_redis_store`

```python
open_registration_redis_store() -> RegistrationRedisStore | None
```

Open a registration store from Router shared config, or ``None`` if disabled.

## `contextunity.router.service.registration_redis.AsyncRegistrationRedisClient`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

### Function `aclose`

```python
aclose() -> None
```

### Function `delete`

```python
delete(keys: str = ()) -> int
```

### Function `get`

```python
get(key: str) -> str | None
```

### Function `scan_iter`

```python
scan_iter(match: str) -> AsyncIterator[str]
```

### Function `set`

```python
set(key: str, value: str) -> None
```

### Function `set_many`

```python
set_many(mapping: dict[str, str]) -> None
```

Write all key/value pairs in a single MULTI/EXEC transaction.

## `contextunity.router.service.registration_redis.RegistrationRedisOps`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

### Function `aclose`

```python
aclose() -> None
```

### Function `delete`

```python
delete(keys: str = ()) -> int
```

### Function `get`

```python
get(key: str) -> str | None
```

### Function `scan_iter`

```python
scan_iter(match: str) -> AsyncIterator[str]
```

### Function `set`

```python
set(key: str, value: str) -> None
```

### Function `set_many`

```python
set_many(mapping: dict[str, str]) -> None
```

## `contextunity.router.service.registration_redis.RegistrationRedisStore`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

### Function `close`

```python
close() -> None
```

Close the underlying Redis connection.

### Function `list_registration_keys`

```python
list_registration_keys() -> list[str]
```

List full registration bundle keys.

### Function `load_payload`

```python
load_payload(key: str) -> JsonDict | None
```

Load and parse a registration payload from a full Redis key.

### Function `persist`

```python
persist(project_id: str, payload: dict[str, object]) -> None
```

Serialize and store a registration payload.

### Function `persist_registration_atomic`

```python
persist_registration_atomic(project_id: str, payload: dict[str, object], *, manifest_hash: str) -> None
```

Atomically write the bundle and manifest hash.

### Function `project_key`

```python
project_key(project_id: str) -> str
```

### Function `read_hash`

```python
read_hash(project_id: str) -> str | None
```

Return stored manifest hash, if any.

### Function `remove`

```python
remove(project_id: str) -> int
```

Delete persisted payload and manifest hash keys.

### Function `write_hash`

```python
write_hash(project_id: str, manifest_hash: str) -> None
```

Persist manifest hash for idempotent RegisterManifest.

## `contextunity.router.service.registration_tools`

Path: `services/router/src/contextunity/router/service/registration_tools.py`

Federated tool registration helpers shared by RegisterManifest and Redis restore.

### Function `registered_federated_tool_entries`

```python
registered_federated_tool_entries(bundle: ContextUnitPayload, *, project_id: str) -> list[dict[str, object]]
```

Return validated graph-scoped federated tool metadata entries.

### Function `registered_federated_tool_names`

```python
registered_federated_tool_names(bundle: ContextUnitPayload, *, project_id: str) -> list[str]
```

Return graph-scoped federated tool names allowed to open BiDi streams.

## `contextunity.router.service.security`

Path: `services/router/src/contextunity/router/service/security.py`

Security validation for dispatcher gRPC service.

### Function `sanitize_for_struct`

```python
sanitize_for_struct(obj: object) -> object
```

Recursively coerce values into protobuf ``Struct``-safe types.

### Function `validate_dispatcher_access`

```python
validate_dispatcher_access(unit: ContextUnit, context: object, *, permission: str = {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'Permissions'}, {'cls': 'ExprName', 'member': None, 'name': 'ROUTER_EXECUTE'}]}, rpc_name: str = 'ExecuteDispatcher') -> 'ContextToken'
```

Validate access token, permissions, and unit-level capability.

### Function `validate_introspection_access`

```python
validate_introspection_access(unit: ContextUnit, context: object, *, project_id: str | None = None) -> ContextToken
```

Validate RPC auth and project-scoped introspection rights.

## `contextunity.router.service.server`

Path: `services/router/src/contextunity/router/service/server.py`

gRPC server -- async server lifecycle, reflection, and graceful shutdown for Router.

### Function `serve`

```python
serve()
```

Start the gRPC server for Router Service.

## `contextunity.router.service.shield_check`

Path: `services/router/src/contextunity/router/service/shield_check.py`

Inline Shield firewall check for Router execution mixins.

### Class `ShieldCheckResult`

```python
class ShieldCheckResult
```

Minimal result from inline Shield check.

### Function `check_user_input`

```python
check_user_input(user_input: str, *, request_id: str = '', tenant: str = '') -> ShieldCheckResult
```

Check user input through Shield Scan RPC (if configured).

## `contextunity.router.service.shield_client`

Path: `services/router/src/contextunity/router/service/shield_client.py`

Shield client — stateless secret operations via gRPC.

### Function `get_shield_url`

```python
get_shield_url() -> str
```

Get Shield URL from Router config (resolved at startup).

### Function `shield_get_secret`

```python
shield_get_secret(path: str, *, shield_url: str | None = None, tenant_id: str | None = None) -> str | None
```

Fetch a secret value from Shield.  Returns value or None.

### Function `shield_metadata`

```python
shield_metadata(*, tenant_id: str | None = None) -> GrpcMetadata
```

Create gRPC metadata for Router → Shield calls (SPOT, fail-closed).

### Function `shield_put_secret`

```python
shield_put_secret(path: str, value: str, *, shield_url: str | None = None, tenant_id: str | None = None, tags: dict[str, str] | None = None) -> ContextUnitPayload
```

Store a secret in Shield via gRPC ``PutSecret``. Raises ``PlatformServiceError`` on remote failure.

### Function `shield_verify_secret`

```python
shield_verify_secret(path: str, candidate: str, *, shield_url: str | None = None, tenant_id: str | None = None) -> bool
```

Verify a candidate secret against Shield — stateless, constant-time.

## `contextunity.router.service.stream_executors`

Path: `services/router/src/contextunity/router/service/stream_executors.py`

Stream Executor Manager — manages bidi streams for project-side tool execution.

### Class `PendingRequest`

```python
class PendingRequest
```

A pending tool execution request awaiting result from project.

### Class `StreamExecutor`

```python
class StreamExecutor
```

Represents an active bidi stream connection from a project.

### Class `StreamExecutorManager`

```python
class StreamExecutorManager
```

Manages bidi streams from projects for tool execution callback.

### Function `get_stream_executor_manager`

```python
get_stream_executor_manager() -> StreamExecutorManager
```

Get or create the global ``StreamExecutorManager`` singleton.

## `contextunity.router.service.stream_executors.StreamExecutorManager`

Path: `services/router/src/contextunity/router/service/stream_executors.py`

### Function `drain_all`

```python
drain_all() -> None
```

Signal all active streams to shut down gracefully.

### Function `execute`

```python
execute(project_id: str, tool_name: str, args: dict[str, object], timeout: float = 30.0) -> JsonDict
```

Send execution request to project via bidi stream and await result.

### Function `get_executor`

```python
get_executor(project_id: str) -> StreamExecutor | None
```

Get the active executor for a project, if connected.

### Function `is_available`

```python
is_available(project_id: str, tool_name: str) -> bool
```

Check if a project has an active stream capable of executing a tool.

### Function `register`

```python
register(project_id: str, tool_names: list[str], send_queue: [dict[str, object] | None]) -> StreamExecutor
```

Register an active bidi stream executor for a project.

### Function `resolve_result`

```python
resolve_result(project_id: str, request_id: str, result: dict[str, object]) -> None
```

Resolve a pending execution request with the project's response.

### Function `track_stream`

```python
track_stream(send_queue: [dict[str, object] | None])
```

Track a raw bidi stream for graceful shutdown draining.

### Function `unregister`

```python
unregister(project_id: str, *, send_queue: [dict[str, object] | None] | None = None) -> bool
```

Remove stream executor when project disconnects.

### Function `untrack_stream`

```python
untrack_stream(send_queue: [dict[str, object] | None], done) -> None
```

Mark a bidi stream as closed and signal its done event.

## `contextunity.router.service.stream_result`

Path: `services/router/src/contextunity/router/service/stream_result.py`

Validation helpers for federated stream executor payloads.

### Function `validate_stream_result`

```python
validate_stream_result(result: dict[str, object]) -> JsonDict
```

Validate and copy a project stream result before resolving a pending request.

## `contextunity.router.utils`

Path: `services/router/src/contextunity/router/utils/__init__.py`

Small internal utilities for contextunity.router.

## `contextunity.router.utils.retry`

Path: `services/router/src/contextunity/router/utils/retry.py`

Async retry utility for transient external API failures.

### Function `retry_with_backoff_async`

```python
retry_with_backoff_async(fn: Callable[{'cls': 'ExprList', 'elements': []}, Awaitable[T]], *, attempts: int = 3, base_delay_s: float = 0.4, max_delay_s: float = 4.0, jitter_s: float = 0.2, retry_on: tuple[type[Exception], ...] = {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': None, 'name': 'Exception'}], 'implicit': False}) -> T
```

Run async fn() with exponential backoff (non-blocking sleep).


# ==========================================================================
# FILE: docs/reference/api/services-shield.md
# ==========================================================================

# ContextShield

Generated from Python AST and docstrings with Griffe.

Component: `services-shield`
Package: `contextunity.shield`
Code path: `services/shield`
Role: Policy, firewall, secrets, signing, delegation, PKI/security boundaries.

Modules: `74`
Public classes/functions/methods: `190`

## `contextunity.shield`

Path: `services/shield/src/contextunity/shield/__init__.py`

contextunity.shield — AI Firewall and security layer for ContextUnity (Pro).

## `contextunity.shield.__main__`

Path: `services/shield/src/contextunity/shield/__main__.py`

contextshield — CLI entry point.

### Function `main`

```python
main()
```

CLI entry point.

## `contextunity.shield.admin`

Path: `services/shield/src/contextunity/shield/admin.py`

contextunity.shield.admin — Administrative DB operations.

### Class `AdminClient`

```python
class AdminClient
```

Client for remote administration of Shield policy using gRPC.

### Function `rotate_master_key_db`

```python
rotate_master_key_db() -> None
```

Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY.

## `contextunity.shield.admin.AdminClient`

Path: `services/shield/src/contextunity/shield/admin.py`

### Function `manage_policy`

```python
manage_policy(project_id: str, action: str, permissions: list[str] | None = None, *, revocation_id: str | None = None, ttl_seconds: int | None = None, hmac_secret: str | None = None) -> dict[str, object]
```

Manage policy via SyncProjectPolicy RPC.

## `contextunity.shield.audit`

Path: `services/shield/src/contextunity/shield/audit.py`

Audit trail — structured security event logging.

### Class `AuditEvent`

```python
class AuditEvent
```

A single audit trail event.

### Class `AuditEventType`

```python
class AuditEventType
```

Types of auditable security events.

### Class `AuditTrail`

```python
class AuditTrail
```

### Function `get_audit_trail`

```python
get_audit_trail(*, log_path: str | Path | None = None, logger_name: str = 'contextunity.shield.audit', enabled: bool = True) -> AuditTrail
```

Get or create the global audit trail instance.

## `contextunity.shield.audit.AuditEvent`

Path: `services/shield/src/contextunity/shield/audit.py`

### Function `to_dict`

```python
to_dict() -> AuditEventDict
```

Serialize to dict for JSON export.

### Function `to_json`

```python
to_json() -> str
```

Serialize to JSON string.

## `contextunity.shield.audit.AuditTrail`

Path: `services/shield/src/contextunity/shield/audit.py`

### Function `log_policy_decision`

```python
log_policy_decision(*, effect: str, policy_name: str = '', permissions: list[str] | None = None, request_id: str = '', actor: str = '', tenant: str = '') -> None
```

Log a policy engine decision.

### Function `log_shield_check`

```python
log_shield_check(*, allowed: bool, flags: list[str] | None = None, latency_ms: float = 0.0, request_id: str = '', actor: str = '', tenant: str = '', input_preview: str = '') -> None
```

Log a Shield firewall check.

### Function `log_token_operation`

```python
log_token_operation(operation: str, *, token_id: str = '', actor: str = '', tenant: str = '', request_id: str = '', details: dict[str, object] | None = None) -> None
```

Log token operations (mint, verify, revoke).

### Function `record`

```python
record(event: AuditEvent) -> None
```

Record an audit event.

## `contextunity.shield.cli`

Path: `services/shield/src/contextunity/shield/cli.py`

contextshield — CLI for contextunity.shield security management.

### Function `admin_create`

```python
admin_create(project_id: str)
```

Generate a new admin token for an existing project (replaces old one).

### Function `admin_delete`

```python
admin_delete(project_id: str)
```

Revoke the admin token for a project.

### Function `create_forge`

```python
create_forge(hmac_secret: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_forge', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Exact HMAC secret to use'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_forge', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None)
```

Create the 'contextforge' project in Shield with Forge + Lab permissions.

### Function `create_view`

```python
create_view(hmac_secret: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_view', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Exact HMAC secret to use'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_view', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None)
```

Deprecated: use create-forge (registers contextforge, not contextview).

### Function `main`

```python
main(argv: list[str] | None = None) -> None
```

contextshield main entry point.

### Function `project_create`

```python
project_create(project_id: str, services: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Comma-separated list of services (brain,router,worker,shield...)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hmac_secret: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Exact HMAC secret to use'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None)
```

Create project and generate PKI keys

### Function `project_delete`

```python
project_delete(project_id: str)
```

Delete a project from Shield

### Function `project_list`

```python
project_list()
```

List all registered projects and their keys.

### Function `project_policy`

```python
project_policy(project_id: str, ttl: Annotated[int | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Set max TTL in seconds'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, set_permissions: Annotated[str | None, {'arguments': ["'--set'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Comma-separated list of allowed permissions'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, allow: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Permissions to add'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, deny: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Permissions to remove'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, admin_token: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Use remote RPC authenticated with admin token'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, revoke_token: Annotated[str | None, {'arguments': ["'--revoke-token'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Denylist a single session token by its revocation_id (requires --admin-token)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, revoke_token_ttl: Annotated[int | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'TTL in seconds for the denylist entry (default: server-side default)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, revoke_all: Annotated[bool, {'arguments': ["'--revoke-all'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': '"Bump the project\'s revoke-all epoch: invalidates ALL outstanding session tokens (requires --admin-token)"'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False)
```

Manage project's token policy.

### Function `project_reset_hmac`

```python
project_reset_hmac(project_id: str, hmac_secret: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_reset_hmac', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Optional specific HMAC secret to set'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_reset_hmac', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, admin_token: Annotated[str | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_reset_hmac', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Use remote RPC authenticated with admin token'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_reset_hmac', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None)
```

Reset (regenerate) the HMAC secret for a project.

### Function `project_rotate`

```python
project_rotate(project_id: str)
```

Rotate project's PKI keys

### Function `rotate_master_key`

```python
rotate_master_key()
```

Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY.

### Function `serve`

```python
serve(port: Annotated[int | None, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Port to bind the gRPC service (default: from config or 50054)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None)
```

Start the contextunity.shield gRPC service

## `contextunity.shield.compliance`

Path: `services/shield/src/contextunity/shield/compliance.py`

Enterprise compliance — security posture validation.

### Class `ComplianceChecker`

```python
class ComplianceChecker
```

Automated compliance posture checker.

### Class `ComplianceFinding`

```python
class ComplianceFinding
```

A single compliance check finding.

### Class `ComplianceReport`

```python
class ComplianceReport
```

Full compliance check report.

### Class `ComplianceStandard`

```python
class ComplianceStandard
```

Compliance standard identifiers.

### Class `FindingSeverity`

```python
class FindingSeverity
```

Compliance finding severity.

## `contextunity.shield.compliance.ComplianceChecker`

Path: `services/shield/src/contextunity/shield/compliance.py`

### Function `check`

```python
check() -> ComplianceReport
```

Run all compliance checks.

## `contextunity.shield.compliance.ComplianceReport`

Path: `services/shield/src/contextunity/shield/compliance.py`

### Function `summary`

```python
summary() -> str
```

Generate a human-readable summary.

## `contextunity.shield.config`

Path: `services/shield/src/contextunity/shield/config.py`

contextunity.shield service configuration.

### Class `EncryptionBackendType`

```python
class EncryptionBackendType
```

Represent and manage Encryption Backend Type logic within the system.

### Class `SecretBackendType`

```python
class SecretBackendType
```

Represent and manage Secret Backend Type logic within the system.

### Class `ShieldConfig`

```python
class ShieldConfig
```

contextunity.shield service configuration.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> ShieldConfig
```

Load shield config through the unified config loader.

## `contextunity.shield.config.ShieldConfig`

Path: `services/shield/src/contextunity/shield/config.py`

### Function `validate_master_key`

```python
validate_master_key(cls, v: str, _info: ValidationInfo) -> str
```

Validate the given master key.

### Function `validate_shield_master_key`

```python
validate_shield_master_key(cls, v: str, _info: ValidationInfo) -> str
```

Reject malformed Fernet keys at config load instead of at first key use.

## `contextunity.shield.db`

Path: `services/shield/src/contextunity/shield/db/__init__.py`

Module providing Module docstring is missing capabilities.

### Class `ShieldDB`

```python
class ShieldDB
```

SQLite-backed PKI database for Shield.

## `contextunity.shield.db.core`

Path: `services/shield/src/contextunity/shield/db/core.py`

Module providing Module docstring is missing capabilities.

### Class `ShieldDBCore`

```python
class ShieldDBCore
```

Core sqlite and cryptography operations for Shield PKI.

## `contextunity.shield.db.core.ShieldDBCore`

Path: `services/shield/src/contextunity/shield/db/core.py`

### Function `decrypt_hmac_secret_text`

```python
decrypt_hmac_secret_text(encrypted: str | None) -> str | None
```

Decrypt an HMAC secret column value.

### Function `decrypt_private_blob`

```python
decrypt_private_blob(encrypted: bytes) -> bytes
```

Decrypt a private-key blob using the configured Fernet key.

### Function `fetch_project_key_blobs`

```python
fetch_project_key_blobs(project_id: str) -> tuple[bytes, str | None] | None
```

Load encrypted private key and HMAC secret blobs for a project.

### Function `open_connection`

```python
open_connection()
```

Open a new sqlite connection for the Shield PKI database.

## `contextunity.shield.db.models`

Path: `services/shield/src/contextunity/shield/db/models.py`

Module providing Module docstring is missing capabilities.

### Class `ProjectKeyRecord`

```python
class ProjectKeyRecord
```

Per-project key record.

### Class `ProjectPolicy`

```python
class ProjectPolicy
```

Per-project policy record.

## `contextunity.shield.db.pki`

Path: `services/shield/src/contextunity/shield/db/pki.py`

Module providing Module docstring is missing capabilities.

### Class `ShieldDBPKIMixin`

```python
class ShieldDBPKIMixin
```

PKI and project lifecycle operations.

## `contextunity.shield.db.pki.ShieldDBPKIMixin`

Path: `services/shield/src/contextunity/shield/db/pki.py`

### Function `create_project`

```python
create_project(project_id: str, *, hmac_secret: str | None = None, permissions: list[str] | None = None) -> ProjectKeyRecord
```

Generate Ed25519 keypair for a project and store it.

### Function `delete_admin_token`

```python
delete_admin_token(project_id: str) -> bool
```

Revoke the admin token for a project.

### Function `delete_project`

```python
delete_project(project_id: str) -> bool
```

Delete a project and all associated keys and policies.

### Function `get_private_key`

```python
get_private_key(project_id: str) -> Ed25519PrivateKey | None
```

Get decrypted private key for signing (Shield-side only).

### Function `get_public_key`

```python
get_public_key(project_id: str) -> tuple[str, str, str] | None
```

Get public key for a project. Returns (public_key_b64, algorithm, kid).

### Function `list_projects`

```python
list_projects() -> list[ProjectKeyRecord]
```

List all registered projects.

### Function `reset_hmac`

```python
reset_hmac(project_id: str, hmac_secret: str | None = None) -> str
```

Reset HMAC secret for a project.

### Function `rotate_key`

```python
rotate_key(project_id: str) -> ProjectKeyRecord
```

Rotate Ed25519 keypair for a project.

### Function `set_admin_token`

```python
set_admin_token(project_id: str) -> str
```

Generate, assign, and return a new admin token for a project.

## `contextunity.shield.db.policy`

Path: `services/shield/src/contextunity/shield/db/policy.py`

Shield policy engine and evaluation rules.

### Class `ShieldDBPolicyMixin`

```python
class ShieldDBPolicyMixin
```

Policy management operations.

## `contextunity.shield.db.policy.ShieldDBPolicyMixin`

Path: `services/shield/src/contextunity/shield/db/policy.py`

### Function `get_policy`

```python
get_policy(project_id: str) -> ProjectPolicy | None
```

Get policy for a project.

### Function `update_policy`

```python
update_policy(project_id: str, *, max_ttl_seconds: int | None = None, only_permissions: list[str] | None = None, add_allow: list[str] | None = None, remove_allow: list[str] | None = None, only_tenants: list[str] | None = None) -> ProjectPolicy
```

Update policy for a project.

## `contextunity.shield.db.sqlite_access`

Path: `services/shield/src/contextunity/shield/db/sqlite_access.py`

Typed helpers for sqlite3 row access in Shield DB code.

### Class `SqlCursorProtocol`

```python
class SqlCursorProtocol
```

Minimal cursor surface for typed row reads.

### Class `SqlExecuteCallable`

```python
class SqlExecuteCallable
```

Callable surface for ``sqlite3.Connection.execute``.

### Function `fetch_all`

```python
fetch_all(conn, sql: str, params: tuple[object, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> list[SqlRow]
```

Run a query and return all rows as tuples.

### Function `fetch_one`

```python
fetch_one(conn, sql: str, params: tuple[object, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> SqlRow | None
```

Run a query and return the first row as a tuple, or ``None``.

### Function `sql_bytes`

```python
sql_bytes(row: SqlRow, index: int = 0) -> bytes
```

Return a bytes column from a sqlite row.

### Function `sql_float`

```python
sql_float(row: SqlRow, index: int = 0) -> float
```

Return a float column from a sqlite row.

### Function `sql_int`

```python
sql_int(row: SqlRow, index: int = 0) -> int
```

Return an integer column from a sqlite row.

### Function `sql_optional_text`

```python
sql_optional_text(row: SqlRow, index: int = 0) -> str | None
```

Return an optional string column from a sqlite row.

### Function `sql_text`

```python
sql_text(row: SqlRow, index: int = 0) -> str
```

Return a string column from a sqlite row.

## `contextunity.shield.db.sqlite_access.SqlCursorProtocol`

Path: `services/shield/src/contextunity/shield/db/sqlite_access.py`

### Function `fetchall`

```python
fetchall() -> list[object]
```

### Function `fetchone`

```python
fetchone() -> object | None
```

## `contextunity.shield.delegation`

Path: `services/shield/src/contextunity/shield/delegation.py`

Delegation chain — cryptographic attenuation trail.

### Class `AttenuationBlock`

```python
class AttenuationBlock
```

A single block in the delegation chain.

### Class `ChainToken`

```python
class ChainToken
```

A token backed by a delegation chain.

### Class `DelegationChain`

```python
class DelegationChain
```

## `contextunity.shield.delegation.AttenuationBlock`

Path: `services/shield/src/contextunity/shield/delegation.py`

### Function `from_dict`

```python
from_dict(cls, d: dict[str, object]) -> AttenuationBlock
```

From dict.

### Function `to_dict`

```python
to_dict() -> dict[str, object]
```

To dict.

## `contextunity.shield.delegation.ChainToken`

Path: `services/shield/src/contextunity/shield/delegation.py`

### Function `deserialize`

```python
deserialize(cls, raw: str) -> ChainToken
```

Deserialize chain from wire format.

### Function `is_expired`

```python
is_expired(*, now: float | None = None) -> bool
```

Check if the expired condition is satisfied.

### Function `serialize`

```python
serialize() -> str
```

Serialize chain to wire format.

## `contextunity.shield.delegation.DelegationChain`

Path: `services/shield/src/contextunity/shield/delegation.py`

### Function `attenuate`

```python
attenuate(chain_token: ChainToken, *, permissions: list[str] | None = None, allowed_tenants: list[str] | None = None, ttl: float | None = None) -> ChainToken
```

Add an attenuation block to the chain.

### Function `mint_root`

```python
mint_root(*, token_id: str | None = None, permissions: list[str], allowed_tenants: list[str] | None = None, ttl: float = 3600, revocation_id: str | None = None) -> ChainToken
```

Create a root chain token (AUTHORITY block).

### Function `verify`

```python
verify(chain_token: ChainToken, *, verifier: VerifierBackend) -> bool
```

Verify all blocks in the delegation chain.

## `contextunity.shield.exceptions`

Path: `services/shield/src/contextunity/shield/exceptions.py`

Shield service exception hierarchy.

### Class `ContextshieldError`

```python
class ContextshieldError
```

Base exception for all Shield service errors.

### Class `ShieldNotFoundError`

```python
class ShieldNotFoundError
```

Resource not found (project, policy, key).

### Class `ShieldPKIError`

```python
class ShieldPKIError
```

PKI operations: key generation, rotation, lookup failures.

### Class `ShieldPolicyError`

```python
class ShieldPolicyError
```

Policy operations: read, update, merge failures.

### Class `ShieldSecretBackendError`

```python
class ShieldSecretBackendError
```

Secret backend resolution failures.

### Class `ShieldTLSError`

```python
class ShieldTLSError
```

TLS configuration errors.

### Class `ShieldValidationError`

```python
class ShieldValidationError
```

Input validation failures (project_id format, key type, etc.).

## `contextunity.shield.firewall`

Path: `services/shield/src/contextunity/shield/firewall/__init__.py`

contextunity.shield Firewall — prompt injection, jailbreak, and PII detection.

## `contextunity.shield.firewall.normalize`

Path: `services/shield/src/contextunity/shield/firewall/normalize.py`

Input normalization for evasion-resistant firewall matching.

### Function `normalize_for_scan`

```python
normalize_for_scan(text: str) -> str
```

Fold text to a canonical form for evasion-resistant pattern matching.

## `contextunity.shield.firewall.pii`

Path: `services/shield/src/contextunity/shield/firewall/pii.py`

PII detection validator — detect PII in prompts before LLM processing.

### Class `PIIValidator`

```python
class PIIValidator
```

Detect PII in user input.

### Function `load_pii_rules`

```python
load_pii_rules(yaml_path: str | Path | None = None) -> list[tuple[[str], str, Severity]]
```

Load PII patterns from a YAML file.

## `contextunity.shield.firewall.pii.PIIValidator`

Path: `services/shield/src/contextunity/shield/firewall/pii.py`

### Function `check`

```python
check(text: str) -> ValidatorResult
```

Check text for PII.

## `contextunity.shield.firewall.rag`

Path: `services/shield/src/contextunity/shield/firewall/rag.py`

RAG security hardening — detect prompt injection in retrieved context.

### Class `RAGCheckResult`

```python
class RAGCheckResult
```

Result from RAG context security check.

### Class `RAGContextValidator`

```python
class RAGContextValidator
```

## `contextunity.shield.firewall.rag.RAGContextValidator`

Path: `services/shield/src/contextunity/shield/firewall/rag.py`

### Function `check_context`

```python
check_context(text: str, *, source: str = '', chunk_index: int = 0) -> RAGCheckResult
```

Check a single retrieved context chunk for attacks.

### Function `filter_chunks`

```python
filter_chunks(chunks: list[dict[str, object]], *, text_key: str = 'text', source_key: str = 'source') -> tuple[list[dict[str, object]], list[RAGCheckResult]]
```

Filter a list of retrieved chunks, removing unsafe ones.

## `contextunity.shield.firewall.shield`

Path: `services/shield/src/contextunity/shield/firewall/shield.py`

Shield — unified AI firewall.

### Class `Shield`

```python
class Shield
```

### Class `ShieldBlockedError`

```python
class ShieldBlockedError
```

### Class `ShieldResult`

```python
class ShieldResult
```

Aggregated results and decisions from all executed Shield validators.

## `contextunity.shield.firewall.shield.Shield`

Path: `services/shield/src/contextunity/shield/firewall/shield.py`

### Function `check`

```python
check(user_input: str, context: str = '') -> ShieldResult
```

Evaluate the provided user input and context against active security rules.

### Function `filter_or_raise`

```python
filter_or_raise(user_input: str, context: str = '') -> ShieldResult
```

Validate input and raise ShieldBlockedError immediately if blocked.

## `contextunity.shield.firewall.validators`

Path: `services/shield/src/contextunity/shield/firewall/validators.py`

Validators — deterministic and heuristic checks for prompt security.

### Class `InjectionValidator`

```python
class InjectionValidator
```

Detect prompt injection attacks via pattern matching.

### Class `JailbreakValidator`

```python
class JailbreakValidator
```

Detect jailbreak attempts via heuristic pattern matching.

### Class `Severity`

```python
class Severity
```

Threat severity levels.

### Class `ValidatorResult`

```python
class ValidatorResult
```

Result from a single validator check.

## `contextunity.shield.firewall.validators.InjectionValidator`

Path: `services/shield/src/contextunity/shield/firewall/validators.py`

### Function `check`

```python
check(text: str) -> ValidatorResult
```

Check text for prompt injection patterns.

## `contextunity.shield.firewall.validators.JailbreakValidator`

Path: `services/shield/src/contextunity/shield/firewall/validators.py`

### Function `check`

```python
check(text: str) -> ValidatorResult
```

Check text for jailbreak attempt patterns.

## `contextunity.shield.forge_provisioning`

Path: `services/shield/src/contextunity/shield/forge_provisioning.py`

Shield provisioning constants for ContextForge (contextforge project).

## `contextunity.shield.helpers`

Path: `services/shield/src/contextunity/shield/helpers.py`

Shared typing helpers for Shield gRPC handlers (re-exports and local-only utilities).

### Class `ShieldResponseFactory`

```python
class ShieldResponseFactory
```

Build a protobuf ``ContextUnit`` from a response payload mapping.

### Function `get_str_dict`

```python
get_str_dict(payload: Mapping[str, object], key: str) -> dict[str, str]
```

Return ``payload[key]`` as ``dict[str, str]`` (string keys and values only).

### Function `payload_str_list`

```python
payload_str_list(payload: ContextUnitPayload, key: str) -> list[str]
```

Return a list of strings from payload, accepting either list or scalar string.

### Function `protobuf_response`

```python
protobuf_response(payload: Mapping[str, object])
```

Build a protobuf ``ContextUnit`` response from a payload mapping.

### Function `request_payload`

```python
request_payload(request: object) -> ContextUnitPayload
```

Extract typed payload from a protobuf, SDK, or test-double request.

### Function `require_str_dict`

```python
require_str_dict(payload: Mapping[str, object], key: str) -> dict[str, str]
```

Return ``payload[key]`` as ``dict[str, str]`` or reject invalid entries.

### Function `struct_to_payload`

```python
struct_to_payload(payload_field: Message) -> ContextUnitPayload
```

Convert a protobuf ``Struct`` payload field to ``ContextUnitPayload``.

## `contextunity.shield.middleware`

Path: `services/shield/src/contextunity/shield/middleware.py`

contextunity.router middleware — Shield integration for the Router dispatcher.

### Class `MiddlewareConfig`

```python
class MiddlewareConfig
```

Configuration for Shield middleware.

### Class `MiddlewareResult`

```python
class MiddlewareResult
```

Result from middleware processing.

### Class `ShieldMiddleware`

```python
class ShieldMiddleware
```

## `contextunity.shield.middleware.ShieldMiddleware`

Path: `services/shield/src/contextunity/shield/middleware.py`

### Function `pre_llm_guard`

```python
pre_llm_guard(user_input: str, *, context: str = '', rag_chunks: list[dict[str, object]] | None = None, request_id: str = '', tenant: str = '', token: ContextToken | None = None) -> MiddlewareResult
```

Run all Shield checks before LLM processing.

## `contextunity.shield.policy`

Path: `services/shield/src/contextunity/shield/policy.py`

Declarative policy engine for authorization decisions.

### Class `ContextCondition`

```python
class ContextCondition
```

Match if a context field equals a specific value or is in a list.

### Class `OperationCondition`

```python
class OperationCondition
```

Match if requested operation matches.

### Class `PermissionCondition`

```python
class PermissionCondition
```

Match if token has the specified permission.

### Class `Policy`

```python
class Policy
```

A single authorization rule.

### Class `PolicyEngine`

```python
class PolicyEngine
```

### Class `PolicyResult`

```python
class PolicyResult
```

Result of a policy evaluation.

### Class `TenantCondition`

```python
class TenantCondition
```

Match if token can access the specified tenant.

### Class `TimeCondition`

```python
class TimeCondition
```

Match if current time is within the specified window.

## `contextunity.shield.policy.ContextCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.OperationCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(_token: ContextToken, context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.PermissionCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, _context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.Policy`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `matches`

```python
matches(token: ContextToken, context: ContextValues) -> bool
```

Check if ALL conditions match.

## `contextunity.shield.policy.PolicyEngine`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, context: ContextValues | None = None) -> PolicyResult
```

Evaluate policies against token and context.

## `contextunity.shield.policy.TenantCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.TimeCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(_token: ContextToken, _context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.redis_access`

Path: `services/shield/src/contextunity/shield/redis_access.py`

Typed helpers isolating redis-py at the Shield boundary.

### Class `RedisExistsClient`

```python
class RedisExistsClient
```

Minimal Redis client surface for existence checks.

### Class `RedisGetClient`

```python
class RedisGetClient
```

Minimal Redis client surface for string reads.

### Class `RedisWireClient`

```python
class RedisWireClient
```

Adapt a redis-py async client to typed Shield revocation helpers.

### Function `redis_get_text`

```python
redis_get_text(client: RedisGetClient, key: str) -> str | None
```

Return a decoded string value for ``key``, if present.

### Function `redis_key_exists`

```python
redis_key_exists(client: RedisExistsClient, key: str) -> bool
```

Return whether ``key`` exists in Redis.

## `contextunity.shield.redis_access.RedisExistsClient`

Path: `services/shield/src/contextunity/shield/redis_access.py`

### Function `exists`

```python
exists(key: str) -> int
```

## `contextunity.shield.redis_access.RedisGetClient`

Path: `services/shield/src/contextunity/shield/redis_access.py`

### Function `get`

```python
get(key: str) -> str | bytes | None
```

## `contextunity.shield.redis_access.RedisWireClient`

Path: `services/shield/src/contextunity/shield/redis_access.py`

### Function `exists`

```python
exists(key: str) -> int
```

### Function `get`

```python
get(key: str) -> str | bytes | None
```

## `contextunity.shield.revocation`

Path: `services/shield/src/contextunity/shield/revocation.py`

Token revocation store — instant token invalidation.

### Class `RevocationStore`

```python
class RevocationStore
```

## `contextunity.shield.revocation.RevocationStore`

Path: `services/shield/src/contextunity/shield/revocation.py`

### Function `bump_project_epoch`

```python
bump_project_epoch(project_id: str, *, at: float | None = None) -> float
```

Bump a project's revoke-all epoch watermark.

### Function `close`

```python
close() -> None
```

Close Redis connection.

### Function `get_project_epoch`

```python
get_project_epoch(project_id: str) -> float | None
```

Get a project's current revoke-all epoch watermark, if any.

### Function `get_reason`

```python
get_reason(revocation_id: str) -> str | None
```

Get revocation reason (for audit).

### Function `is_revoked`

```python
is_revoked(revocation_id: str) -> bool
```

Check if a token is revoked.

### Function `revoke`

```python
revoke(revocation_id: str, *, ttl: int = 3600, reason: str = '') -> None
```

Revoke a token by its revocation_id.

### Function `revoke_batch`

```python
revoke_batch(revocation_ids: list[str], *, ttl: int = 3600, reason: str = '') -> int
```

Revoke multiple tokens at once.

## `contextunity.shield.schemas`

Path: `services/shield/src/contextunity/shield/schemas.py`

Centralized schemas for contextunity.shield telemetry and audit.

### Class `AuditEventDict`

```python
class AuditEventDict
```

Dictionary representation of a security audit event.

## `contextunity.shield.secrets`

Path: `services/shield/src/contextunity/shield/secrets/__init__.py`

contextunity.shield Secrets Subsystem.

## `contextunity.shield.secrets.backend`

Path: `services/shield/src/contextunity/shield/secrets/backend.py`

SecretBackend Protocol — pluggable secret storage interface.

### Class `SecretBackend`

```python
class SecretBackend
```

Pluggable secret storage backend.

## `contextunity.shield.secrets.backend.SecretBackend`

Path: `services/shield/src/contextunity/shield/secrets/backend.py`

### Function `delete`

```python
delete(path: str, *, version: int = 0, tenant_id: str = '') -> bool
```

Soft-delete a secret (or specific version). Returns success.

### Function `get`

```python
get(path: str, *, version: int = 0, tenant_id: str = '') -> SecretValue | None
```

Get a secret. version=0 means latest.

### Function `list`

```python
list(prefix: str = '', *, tenant_id: str = '') -> [SecretMeta]
```

List secrets (metadata only, no values).

### Function `put`

```python
put(path: str, value: str, *, tenant_id: str = '', created_by: str = '', tags: dict[str, str] | None = None, ttl_seconds: int = 0) -> SecretMeta
```

Store or update a secret. Returns metadata with new version.

### Function `rotate`

```python
rotate(path: str, new_value: str, *, tenant_id: str = '', created_by: str = '', invalidate_previous: bool = False) -> tuple[int, int]
```

Rotate a secret. Returns (old_version, new_version).

## `contextunity.shield.secrets.env_store`

Path: `services/shield/src/contextunity/shield/secrets/env_store.py`

EnvSecretStore — in-memory + env-var fallback for development.

### Class `EnvSecretStore`

```python
class EnvSecretStore
```

Environment variable + in-memory secret store for development.

## `contextunity.shield.secrets.env_store.EnvSecretStore`

Path: `services/shield/src/contextunity/shield/secrets/env_store.py`

### Function `delete`

```python
delete(path: str, *, version: int = 0, tenant_id: str = '') -> bool
```

Delete a secret from memory.

### Function `get`

```python
get(path: str, *, version: int = 0, tenant_id: str = '') -> SecretValue | None
```

Get a secret from memory or env var.

### Function `list`

```python
list(prefix: str = '', *, tenant_id: str = '') -> [SecretMeta]
```

List secrets matching prefix.

### Function `put`

```python
put(path: str, value: str, *, tenant_id: str = '', created_by: str = '', tags: dict[str, str] | None = None, ttl_seconds: int = 0) -> SecretMeta
```

Store a secret in memory.

### Function `rotate`

```python
rotate(path: str, new_value: str, *, tenant_id: str = '', created_by: str = '', invalidate_previous: bool = False) -> tuple[int, int]
```

Rotate a secret. Returns (old_version, new_version).

## `contextunity.shield.secrets.factory`

Path: `services/shield/src/contextunity/shield/secrets/factory.py`

Secret backend factory.

### Function `create_secret_backend`

```python
create_secret_backend(backend_type: SecretBackendType | str = {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'SecretBackendType'}, {'cls': 'ExprName', 'member': None, 'name': 'ENV'}]}, *, db_path: str = '', master_key: str = '', dev_mode: bool = False) -> SecretBackend
```

Create a secret backend instance.

## `contextunity.shield.secrets.models`

Path: `services/shield/src/contextunity/shield/secrets/models.py`

Data models for the Secrets subsystem.

### Class `SecretMeta`

```python
class SecretMeta
```

Metadata about a stored secret (no value).

### Class `SecretStoreConfig`

```python
class SecretStoreConfig
```

Configuration for the Secret Store subsystem.

### Class `SecretValue`

```python
class SecretValue
```

Full secret including decrypted value.

## `contextunity.shield.secrets.sqlite_store`

Path: `services/shield/src/contextunity/shield/secrets/sqlite_store.py`

SqliteSecretStore — persistent, Fernet-encrypted secret backend.

### Class `SqliteSecretStore`

```python
class SqliteSecretStore
```

SQLite-backed secret store with Fernet encryption at rest.

## `contextunity.shield.secrets.sqlite_store.SqliteSecretStore`

Path: `services/shield/src/contextunity/shield/secrets/sqlite_store.py`

### Function `delete`

```python
delete(path: str, *, version: int = 0, tenant_id: str = '') -> bool
```

Soft-delete a secret (a specific version, or all versions when version=0).

### Function `get`

```python
get(path: str, *, version: int = 0, tenant_id: str = '') -> SecretValue | None
```

Get the latest (or a specific) non-deleted secret version.

### Function `list`

```python
list(prefix: str = '', *, tenant_id: str = '') -> list[SecretMeta]
```

List latest non-deleted secret versions (metadata only, no values).

### Function `put`

```python
put(path: str, value: str, *, tenant_id: str = '', created_by: str = '', tags: dict[str, str] | None = None, ttl_seconds: int = 0) -> SecretMeta
```

Store a new version of a secret. Returns metadata for the new version.

### Function `rotate`

```python
rotate(path: str, new_value: str, *, tenant_id: str = '', created_by: str = '', invalidate_previous: bool = False) -> tuple[int, int]
```

Rotate a secret: write a new version. Returns (old_version, new_version).

## `contextunity.shield.signing`

Path: `services/shield/src/contextunity/shield/signing/__init__.py`

contextunity.shield signing backends — Pro security features.

## `contextunity.shield.signing.kms`

Path: `services/shield/src/contextunity/shield/signing/kms.py`

Cloud KMS signing backend — Phase 2 (Enterprise).

### Class `KmsBackend`

```python
class KmsBackend
```

## `contextunity.shield.signing.kms.KmsBackend`

Path: `services/shield/src/contextunity/shield/signing/kms.py`

### Function `sign`

```python
sign(payload: bytes) -> SignedPayload
```

Sign payload using Cloud KMS.

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify KMS signature using public key from KMS.

## `contextunity.shield.telemetry`

Path: `services/shield/src/contextunity/shield/telemetry.py`

OpenTelemetry integration for contextunity.shield.

### Class `InstrumentedShield`

```python
class InstrumentedShield
```

### Function `is_available`

```python
is_available() -> bool
```

Check if OpenTelemetry is available.

### Function `record_security_event`

```python
record_security_event(name: str, *, attributes: TraceAttributes | None = None) -> None
```

Record a security event as a span event on the current span.

### Function `set_shield_attributes`

```python
set_shield_attributes(span: _SpanLike, *, allowed: bool | None = None, severity: str = '', flags: list[str] | None = None, latency_ms: float = 0.0) -> None
```

Set standard Shield attributes on a span.

### Function `shield_span`

```python
shield_span(name: str, *, attributes: TraceAttributes | None = None) -> Generator[_SpanLike, None, None]
```

Create a traced span for a Shield operation.

## `contextunity.shield.telemetry.InstrumentedShield`

Path: `services/shield/src/contextunity/shield/telemetry.py`

### Function `check`

```python
check(user_input: str, context: str = '') -> _ShieldResultLike
```

Check with OTEL instrumentation.

### Function `filter_or_raise`

```python
filter_or_raise(user_input: str, context: str = '') -> _ShieldResultLike
```

Filter with OTEL instrumentation.

## `contextunity.shield.tls`

Path: `services/shield/src/contextunity/shield/tls.py`

gRPC TLS configuration — secure channel creation helpers.

### Class `TLSConfig`

```python
class TLSConfig
```

TLS configuration for gRPC channels.

### Function `create_secure_channel`

```python
create_secure_channel(target: str, config: TLSConfig | None = None)
```

Create a gRPC channel (secure or insecure based on config).

### Function `create_server_credentials`

```python
create_server_credentials(*, cert_path: str = '', key_path: str = '', ca_cert_path: str = '', require_client_cert: bool = False)
```

Create gRPC server credentials for TLS.

## `contextunity.shield.token_hash`

Path: `services/shield/src/contextunity/shield/token_hash.py`

Salted hashing for Shield admin tokens.

### Function `hash_admin_token`

```python
hash_admin_token(token_str: str) -> str
```

Hash an admin token with a random salt (PBKDF2-SHA256).

### Function `verify_admin_token_hash`

```python
verify_admin_token_hash(token_str: str, stored: str) -> bool
```

Constant-time check of a token against a stored hash (salted or legacy).


# ==========================================================================
# FILE: docs/reference/api/services-worker.md
# ==========================================================================

# ContextWorker

Generated from Python AST and docstrings with Griffe.

Component: `services-worker`
Package: `contextunity.worker`
Code path: `services/worker`
Role: Workflow/job execution, scheduling, Worker service API.

Modules: `34`
Public classes/functions/methods: `70`

## `contextunity.worker`

Path: `services/worker/src/contextunity/worker/__init__.py`

contextunity.worker - Temporal Worker Infrastructure for ContextUnity.

## `contextunity.worker.__main__`

Path: `services/worker/src/contextunity/worker/__main__.py`

contextunity.worker — unified entry point.

### Function `main`

```python
main()
```

Run the Worker CLI application.

## `contextunity.worker.cli`

Path: `services/worker/src/contextunity/worker/cli.py`

contextunity.worker CLI entry point.

### Function `main`

```python
main(ctx, temporal: Annotated[bool, {'arguments': ["'--temporal'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start Temporal worker instead of gRPC service'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, modules: Annotated[list[str] | None, {'arguments': ["'--modules'", "'-m'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal modules to run (default: all discovered)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, temporal_host: Annotated[str | None, {'arguments': ["'--temporal-host'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal server address (default: TEMPORAL_HOST env)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, log_level: Annotated[str, {'arguments': ["'--log-level'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Log level'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'INFO') -> None
```

CLI entry point. Backwards-compatible argument routing.

### Function `run_temporal`

```python
run_temporal(modules: Annotated[list[str] | None, {'arguments': ["'--modules'", "'-m'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal modules to run'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, temporal_host: Annotated[str | None, {'arguments': ["'--temporal-host'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal server address'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, log_level: Annotated[str, {'arguments': ["'--log-level'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Log level'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'INFO') -> None
```

Start Temporal worker mode.

### Function `serve`

```python
serve() -> None
```

Start the gRPC service.

### Function `setup_logging`

```python
setup_logging(level: str = 'INFO') -> None
```

Setup logging configuration.

## `contextunity.worker.config`

Path: `services/worker/src/contextunity/worker/config.py`

Configuration for contextunity.worker.

### Class `WorkerConfig`

```python
class WorkerConfig
```

Configuration for contextunity.worker.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> WorkerConfig
```

Load worker config through the unified config loader.

## `contextunity.worker.core`

Path: `services/worker/src/contextunity/worker/core/__init__.py`

contextunity.worker Core - Temporal worker infrastructure.

## `contextunity.worker.core.brain_token`

Path: `services/worker/src/contextunity/worker/core/brain_token.py`

Worker → Brain service token factory.

### Function `get_brain_service_token`

```python
get_brain_service_token(*, allowed_tenants: Iterable[str] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> ContextToken
```

Return a cached ContextToken for Worker → Brain calls.

## `contextunity.worker.core.exceptions`

Path: `services/worker/src/contextunity/worker/core/exceptions.py`

Exception hierarchy for contextunity.worker.

### Class `ContextworkerError`

```python
class ContextworkerError
```

Base exception for contextunity.worker.

### Class `WorkerValidationError`

```python
class WorkerValidationError
```

Input or data validation failed.

## `contextunity.worker.core.registry`

Path: `services/worker/src/contextunity/worker/core/registry.py`

Worker Module Registry.

### Class `ModuleConfig`

```python
class ModuleConfig
```

Configuration for a registered worker module.

### Class `WorkerRegistry`

```python
class WorkerRegistry
```

Registry for worker modules.

### Function `get_registry`

```python
get_registry() -> WorkerRegistry
```

Get or create the global worker registry.

## `contextunity.worker.core.registry.WorkerRegistry`

Path: `services/worker/src/contextunity/worker/core/registry.py`

### Function `disable_module`

```python
disable_module(name: str) -> None
```

Disable a module.

### Function `discover_plugins`

```python
discover_plugins() -> None
```

Discover and register modules from installed packages.

### Function `enable_module`

```python
enable_module(name: str) -> None
```

Enable a module.

### Function `get_all_modules`

```python
get_all_modules() -> list[ModuleConfig]
```

Get all registered modules.

### Function `get_enabled_modules`

```python
get_enabled_modules() -> list[ModuleConfig]
```

Get all enabled modules.

### Function `get_module`

```python
get_module(name: str) -> ModuleConfig | None
```

Get a registered module by name.

### Function `get_queues`

```python
get_queues() -> dict[str, list[ModuleConfig]]
```

Get unique queues and their modules.

### Function `register`

```python
register(name: str, queue: str, workflows: list[WorkflowClass] | None = None, activities: list[ActivityCallable] | None = None) -> None
```

Register a worker module.

## `contextunity.worker.core.worker`

Path: `services/worker/src/contextunity/worker/core/worker.py`

Temporal Worker Factory.

### Function `create_worker`

```python
create_worker(client: Client, queue: str, workflows: list[WorkflowClass] | None = None, activities: list[ActivityCallable] | None = None) -> Worker
```

Create a Temporal worker for a specific queue.

### Function `get_temporal_client`

```python
get_temporal_client(host: str | None = None) -> Client
```

Get Temporal client connection (host from config if not provided).

### Function `run_workers`

```python
run_workers(modules: list[str] | None = None, temporal_host: str | None = None) -> None
```

Run Temporal workers for specified modules.

## `contextunity.worker.core.worker_sdk`

Path: `services/worker/src/contextunity/worker/core/worker_sdk.py`

Agentic Workflow SDK — base class for AI agent workflows.

### Class `AgenticWorkflow`

```python
class AgenticWorkflow
```

Base class for Temporal workflows that orchestrate contextunity.router.agents.

## `contextunity.worker.core.worker_sdk.AgenticWorkflow`

Path: `services/worker/src/contextunity/worker/core/worker_sdk.py`

### Function `execute_agent_loop`

```python
execute_agent_loop(agent_id: str, instructions: str, input_unit)
```

Execute an agent loop via contextunity.router.

## `contextunity.worker.decorators`

Path: `services/worker/src/contextunity/worker/decorators.py`

gRPC error handling decorators for contextunity.worker.

### Function `grpc_error_handler`

```python
grpc_error_handler(method: Callable[P, Coroutine[object, object, ContextUnit]]) -> Callable[P, Coroutine[object, object, ContextUnit]]
```

Wrap a unary gRPC method with the worker's error response factory.

## `contextunity.worker.engines`

Path: `services/worker/src/contextunity/worker/engines/__init__.py`

Task engines for contextunity.worker.

## `contextunity.worker.engines.base`

Path: `services/worker/src/contextunity/worker/engines/base.py`

Base interface for worker execution engines.

### Class `BaseTaskEngine`

```python
class BaseTaskEngine
```

Abstract interface for task execution engines (Temporal, Huey, etc.).

## `contextunity.worker.engines.base.BaseTaskEngine`

Path: `services/worker/src/contextunity/worker/engines/base.py`

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Get the status of a running task/workflow.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[dict[str, object]]) -> int
```

Register recurring schedules.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[object], kwargs: object = {}) -> ContextUnitPayload
```

Start a durable or background workflow.

## `contextunity.worker.engines.huey_engine`

Path: `services/worker/src/contextunity/worker/engines/huey_engine.py`

Huey task execution engine.

### Class `HueyEngine`

```python
class HueyEngine
```

Huey-backed local task execution engine.

### Function `get_huey`

```python
get_huey() -> RedisHuey
```

Resolve, configure, and return the singleton RedisHuey instance.

## `contextunity.worker.engines.huey_engine.HueyEngine`

Path: `services/worker/src/contextunity/worker/engines/huey_engine.py`

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Fetch the execution status of a Huey-simulated workflow.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[dict[str, object]]) -> int
```

Register recurring schedules within the Huey engine.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[object], kwargs: object = {}) -> ContextUnitPayload
```

Simulate enqueuing a workflow task in Huey for local execution.

## `contextunity.worker.engines.temporal_engine`

Path: `services/worker/src/contextunity/worker/engines/temporal_engine.py`

Temporal task execution engine.

### Class `TemporalEngine`

```python
class TemporalEngine
```

Task engine backed by Temporal.io (Production standard).

## `contextunity.worker.engines.temporal_engine.TemporalEngine`

Path: `services/worker/src/contextunity/worker/engines/temporal_engine.py`

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Get workflow status from Temporal.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[dict[str, object]]) -> int
```

Register schedules in Temporal.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[object], kwargs: object = {}) -> ContextUnitPayload
```

Start a durable workflow in Temporal.

## `contextunity.worker.helpers`

Path: `services/worker/src/contextunity/worker/helpers.py`

Worker gRPC helpers — re-exports from core SDK.

## `contextunity.worker.interceptors`

Path: `services/worker/src/contextunity/worker/interceptors.py`

gRPC interceptor for contextunity.worker permission enforcement.

### Class `WorkerPermissionInterceptor`

```python
class WorkerPermissionInterceptor
```

Worker-specific permission interceptor.

## `contextunity.worker.jobs`

Path: `services/worker/src/contextunity/worker/jobs/__init__.py`

Worker background job definitions and orchestrators.

### Function `register_all`

```python
register_all(registry: WorkerRegistry) -> None
```

Register all job workflows and activities into the worker registry.

## `contextunity.worker.jobs.orchestrator`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

Durable orchestration workflows for contextunity.worker.

### Class `ExecuteGraphWorkflow`

```python
class ExecuteGraphWorkflow
```

Temporal workflow that durably executes one Router graph run.

### Class `ExecuteToolWorkflow`

```python
class ExecuteToolWorkflow
```

Temporal workflow that durably executes one registered tool call.

### Function `execute_federated_tool`

```python
execute_federated_tool(tool_name: str, args: ToolPayload, tenant_id: str) -> ToolResult
```

Execute a registered tool inside the Worker runtime for one tenant.

### Function `execute_router_graph`

```python
execute_router_graph(graph_name: str, payload: ContextUnitPayload, tenant_id: str) -> ContextUnitPayload
```

Execute a compiled Router graph for one tenant.

### Function `register_all`

```python
register_all(registry: WorkerRegistry) -> None
```

Register orchestrator workflows and activities.

## `contextunity.worker.jobs.orchestrator.ExecuteGraphWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

### Function `run`

```python
run(graph_name: str, tenant_id: str, payload: ContextUnitPayload | None = None) -> ContextUnitPayload
```

Execute the graph execution workflow loop.

## `contextunity.worker.jobs.orchestrator.ExecuteToolWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

### Function `run`

```python
run(tool_name: str, tenant_id: str, args: ToolPayload | None = None) -> ToolResult
```

Execute the tool execution workflow loop.

## `contextunity.worker.jobs.retention`

Path: `services/worker/src/contextunity/worker/jobs/retention.py`

Episodic memory retention and fact distillation job.

### Function `main`

```python
main() -> None
```

Run the CLI retention job runner.

### Function `retention_cli`

```python
retention_cli(tenant: Annotated[str, {'arguments': ["'--tenant'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant ID'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', days: Annotated[int, {'arguments': ["'--days'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Retention days'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 30, batch: Annotated[int, {'arguments': ["'--batch'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Batch size'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 100, distill: Annotated[bool, {'arguments': ["'--distill'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Distill facts before deleting'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, dry_run: Annotated[bool, {'arguments': ["'--dry-run'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Report only, no deletions'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, brain: Annotated[str, {'arguments': ["'--brain'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Brain endpoint'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'retention_cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'brain.contextunity.ts.net:50051') -> None
```

CLI entry point for retention job.

### Function `run_retention`

```python
run_retention(*, tenant_id: str = 'default', retention_days: int = 30, batch_size: int = 100, distill: bool = False, brain_endpoint: str = 'brain.contextunity.ts.net:50051', dry_run: bool = False) -> RetentionStats
```

Run episodic memory retention cleanup.

## `contextunity.worker.local`

Path: `services/worker/src/contextunity/worker/local.py`

Local factory for ContextWorker gracefully degraded execution.

### Function `create_local_worker`

```python
create_local_worker()
```

Create a gracefully degraded local Worker service.

## `contextunity.worker.schedules`

Path: `services/worker/src/contextunity/worker/schedules.py`

Temporal Schedules utilities for contextunity.worker.

### Class `ScheduleConfig`

```python
class ScheduleConfig
```

Configuration for a scheduled Temporal workflow.

### Function `create_schedule`

```python
create_schedule(client: Client, schedule_id: str, workflow: str, task_queue: str, cron: str, args: list[object] | None = None, workflow_id: str | None = None) -> str
```

Create a Temporal schedule for a workflow.

### Function `delete_schedule`

```python
delete_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Delete a schedule by ID.

### Function `get_temporal_client`

```python
get_temporal_client(host: str | None = None) -> Client
```

Get Temporal client (host from config if not provided).

### Function `list_schedules`

```python
list_schedules(client: Client | None = None, temporal_host: str | None = None) -> list[dict[str, str | None]]
```

List all schedules.

### Function `main`

```python
main() -> None
```

Run the CLI schedule command runner.

### Function `pause_schedule`

```python
pause_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Pause a schedule.

### Function `schedule_config_from_wire`

```python
schedule_config_from_wire(data: dict[str, object]) -> ScheduleConfig
```

Build ``ScheduleConfig`` from a manifest/RPC schedule dictionary.

### Function `unpause_schedule`

```python
unpause_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Unpause a schedule.

## `contextunity.worker.schemas`

Path: `services/worker/src/contextunity/worker/schemas.py`

Centralized schemas for contextunity.worker.

### Class `EpisodeDict`

```python
class EpisodeDict
```

A single episode from Brain memory.

### Class `RetentionStats`

```python
class RetentionStats
```

Result of an episodic memory retention cleanup job.

## `contextunity.worker.server`

Path: `services/worker/src/contextunity/worker/server.py`

gRPC server bootstrap for contextunity.worker.

### Function `serve`

```python
serve() -> None
```

Start the gRPC server for Worker Service.

## `contextunity.worker.service`

Path: `services/worker/src/contextunity/worker/service.py`

WorkerService - gRPC service for contextunity.worker.

### Class `WorkerService`

```python
class WorkerService
```

gRPC service for contextunity.worker.

## `contextunity.worker.service.WorkerService`

Path: `services/worker/src/contextunity/worker/service.py`

### Function `ExecuteCode`

```python
ExecuteCode(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Execute a small segment of agent-generated code (sandboxed).

### Function `GetTaskStatus`

```python
GetTaskStatus(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Get status of a running workflow/task.

### Function `RegisterSchedules`

```python
RegisterSchedules(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Register project schedules into Temporal.

### Function `StartWorkflow`

```python
StartWorkflow(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Start a durable workflow via Temporal or Huey.

## `contextunity.worker.types`

Path: `services/worker/src/contextunity/worker/types.py`

Worker-local type aliases (Temporal engines, schedules, registry).


# ==========================================================================
# FILE: docs/reference/operator-auth.md
# ==========================================================================

# Operator authentication

This document is the canonical contract for ContextUnity **operator credentials** —
how local and remote CLI/Forge/MCP clients authenticate against Brain admin RPCs.

## Overview

| Path | Command | Token source | Production-safe |
|------|---------|--------------|-----------------|
| **Local dev** | `contextunity local auth login` | HMAC mint (`CU_PROJECT_SECRET`) | No — local stack only |
| **Local scoped** | `contextunity local auth login --tenant demo` | HMAC mint, tenant-scoped | No — dev/user-like |
| **Remote ops** | `contextunity auth login` | Shield `IssueSessionToken` | Yes |
| **Bootstrap** | `contextunity local init` | Config + `local auth login` | No — first-run helper |

Production Brain/Forge never auto-mints operator tokens. **Local bootstrap** is operator-driven:
`local auth login` (CLI mints into `credentials.json`) → `local up` (CLI passes bearer to Forge).

`CU_LOCAL_MODE=1` is set by the CLI supervisor for local-stack wiring. Forge does not treat it as a login bypass; it only allows a presented CLI bearer to be verified with the local HMAC secret.

## Credential file

**Path resolution** (all components share `contextunity.core.config.paths`):

1. `CU_OPERATOR_CREDENTIALS` — explicit file path
2. `{CU_CONFIG_DIR}/credentials.json` — default
3. `CU_CONFIG_DIR` follows the same discovery chain as YAML config:
   `CU_CONFIG_DIR` env → `CWD/.contextunity` → `~/.contextunity`

**Permissions:** directory `0700`, file `0600`.

### Schema (version 1)

```json
{
  "version": 1,
  "profiles": {
    "local": {
      "token": "<bearer>",
      "kind": "local-platform-admin",
      "target": "local",
      "project_id": "contextunity",
      "brain_url": "localhost:50051",
      "exp_unix": 1710000000.0,
      "minted_at": "2026-06-12T12:00:00Z"
    },
    "tenant-demo": {
      "token": "<bearer>",
      "kind": "local-scoped",
      "target": "local",
      "project_id": "contextunity",
      "brain_url": "localhost:50051",
      "allowed_tenants": ["demo"],
      "exp_unix": 1710000000.0,
      "minted_at": "2026-06-12T12:00:00Z"
    },
    "remote": {
      "token": "<shield-session>",
      "kind": "shield-session",
      "target": "remote",
      "project_id": "contextunity",
      "brain_url": "brain.prod.example:50051",
      "exp_unix": 1710000000.0,
      "minted_at": "2026-06-12T12:00:00Z"
    }
  }
}
```

### Profile kinds

| `kind` | Minted by | Permissions | TTL default |
|--------|-----------|-------------|-------------|
| `local-platform-admin` | `local auth login` (no `--tenant`) | `admin:all` + read bundle | **24h** |
| `local-scoped` | `local auth login --tenant …` | `admin:read` + read bundle, `allowed_tenants` set | **7d** |
| `shield-session` | `auth login` | Shield-attenuated `admin:read` | Shield session TTL |

Legacy kinds (`hmac-local-platform`, `hmac-local-scoped`, `hmac-local`) are still
accepted for read/bootstrap but new logins write the explicit names above.

### Audience fields

| Field | Purpose |
|-------|---------|
| `target` | `local` or `remote` — prevents cross-context token reuse |
| `project_id` | HMAC/Shield project the token belongs to |
| `brain_url` | Brain gRPC endpoint the profile was minted for |
| `allowed_tenants` | Stored scope hint (scoped local profiles) |

## Environment variables

| Variable | Default | Role |
|----------|---------|------|
| `CU_CONFIG_DIR` | `CWD/.contextunity` → `~/.contextunity` | Config + credentials directory |
| `CU_OPERATOR_CREDENTIALS` | `{CU_CONFIG_DIR}/credentials.json` | Explicit credentials file |
| `CU_OPERATOR_PROFILE` / `CU_PROFILE` | `local` | Active profile name |
| `CU_PROJECT_SECRET` | — | Required for local HMAC mint and local Forge verification |
| `CU_TOKEN` | — | Ephemeral override (skips file lookup) |
| `CU_FORGE_BOOTSTRAP_BEARER` | — | Operator bearer for Forge HTTP (CLI sets on `local up`) |
| `CU_FORGE_MCP_BEARER` | — | Same bearer for Forge MCP HTTP subprocess |

## Commands

### Developer bootstrap (local mode)

```bash
contextunity local init      # config skeleton + local auth login (profile=local)
contextunity local auth login   # if init skipped — mint profile=local (needs CU_PROJECT_SECRET in CLI env)
contextunity local up        # Brain/Router/Worker + Forge; requires active local credentials
```

**What `local up` does for Forge:**

1. `ensure_local_operator_credentials()` — fail closed without profile `local` (or `CU_TOKEN` override)
2. CLI reads bearer from `credentials.json` (profile `local`)
3. CLI spawns Forge with `CU_FORGE_BOOTSTRAP_BEARER`, `CU_FORGE_MCP_BEARER`, `CU_PROJECT_SECRET`, and `CU_LOCAL_MODE=1`
4. Forge seeds browser session from env bearer (`forge/auth/bootstrap.py`) — no file read, no mint

`CU_PROJECT_SECRET` is passed to the local Forge subprocess only to verify the CLI-minted HMAC bearer. It is not used to mint tokens and must not be used for remote/production Forge auth.

`local up` fails closed when no active local profile exists:

```
Local operator credentials not found.

Run:
  contextunity local auth login
```

Overrides: `CU_TOKEN`, `CU_FORGE_BOOTSTRAP_BEARER`.

### Local operator API (power users / tests)

```bash
contextunity local auth login                    # profile=local, admin:all, 24h TTL
contextunity local auth login --tenant demo        # profile=local by default, scoped
contextunity local auth login --profile tenant-demo -t demo
contextunity local auth status [--profile local] [--json]
contextunity local auth profiles
contextunity local auth logout [--profile local]
```

`local auth status` reports: **kind**, **project**, **target**, **brain_url**,
**tenants**, **permissions**, **expires** (human-readable + unix).

### Remote operator API

```bash
contextunity auth login [--profile remote] [--url shield:port]
contextunity auth status [--profile remote] [--json]
contextunity auth logout [--profile remote]
```

Remote login stores `target=remote` and never treats local-mint tokens as production
credentials. `CLIClient` rejects `local-*` profiles when the resolved Brain URL is
non-loopback.

## Token resolution order (`CLIClient`)

1. Explicit `--token` / constructor override
2. `CU_TOKEN` env
3. `{CU_OPERATOR_PROFILE}` entry from credentials file (with audience validation)
4. Fail closed with configuration error

## Forge standalone

Forge does **not** read `credentials.json` or mint tokens. In local HMAC mode it requires `CU_PROJECT_SECRET` to verify the presented CLI bearer; remote Shield sessions do not use this secret.

| Variable | Role |
|----------|------|
| `CU_FORGE_BOOTSTRAP_BEARER` | Operator bearer (CLI `local up` sets this automatically) |
| `CU_PROJECT_SECRET` | Local HMAC verifier secret for the presented bearer |
| `CU_LOCAL_MODE` | Enables local HMAC verification path; not a login bypass |
| `CU_BRAIN_GRPC_URL` | Brain gRPC target (default `localhost:50051`) |
| `CU_FORGE_MCP_BEARER` | Same bearer for MCP HTTP subprocess |

Standalone example — see `services/forge/.env.example`:

```bash
contextunity local auth login
export CU_FORGE_BOOTSTRAP_BEARER="$(jq -r '.profiles.local.token' ~/.contextunity/credentials.json)"
export CU_PROJECT_SECRET="${CU_PROJECT_SECRET:?set local HMAC secret}"
export CU_LOCAL_MODE=1
export CU_BRAIN_GRPC_URL=localhost:50051
python -m contextunity.forge
```

**Removed from Forge:** password login, credentials file read, local-mode auth gates, server-side HMAC mint.

**Session cookies:** Starlette needs an internal signing key for the browser session cookie (not operator auth). Default dev key is built-in; optional `FORGE_SESSION_SECRET` only for production cookie signing.

`CU_LOCAL_MODE` does not authenticate by itself. Forge only uses it to select the local HMAC verifier for an already presented bearer.

## Permission model

Cross-tenant Brain admin RPCs require explicit `admin:all` in the token.
Empty `allowed_tenants` does **not** mean all tenants.

| Scenario | Permissions | Tenants |
|----------|-------------|---------|
| Local platform operator | `admin:all` | none (all tenants via permission) |
| Local project dev | `admin:read` | explicit `--tenant` list |
| Remote Shield session | `admin:read` (attenuated) | project policy |

Brain `_require_admin_tenant_scope`: `admin:all` + omitted RPC tenant → all tenants;
`admin:read` requires tenant on RPC unless exactly one allowed tenant.

## Security invariants

1. Local `admin:all` mint is **never** a production auth path.
2. Credentials file is operator-local state, not checked into git.
3. Forge never reads `credentials.json` — CLI passes bearer via env on `local up`.
4. CLI validates `brain_url` / `target` before using a stored profile remotely.
5. TTL is explicit: 24h platform admin, 7d scoped local, Shield TTL for remote.

## Related docs

- [CLI architecture](../architecture/cli-architecture.md)
- [Security model](../architecture/security-model.md)
- [Core configuration](https://github.com/contextunity/contextunity/blob/main/website/src/content/docs/core/configuration.md)

## Implementation map

| Module | Responsibility |
|--------|----------------|
| `contextunity.core.config.paths` | `CU_CONFIG_DIR`, credentials path, profile env |
| `contextunity.core.operator_credentials` | File I/O, kinds, audience helpers |
| `contextunity.core.operator_auth` | Local HMAC mint + TTL constants |
| `contextunity.cli.commands.local_auth` | `local auth *` commands |
| `contextunity.cli.commands.auth` | Remote Shield login |
| `contextunity.cli.local.credentials_gate` | `local up` fail-closed gate |
| `contextunity.cli.operator_policy` | CLI audience validation |
| `contextunity.cli.local.forge` | Forge subprocess env + lifecycle (`local up`) |
| `contextunity.forge.auth.bootstrap` | `CU_FORGE_BOOTSTRAP_BEARER` → HTTP session cookie |


# ==========================================================================
# FILE: docs/runbooks/ansible-deployment.md
# ==========================================================================

# Ansible Deployment Runbook

This document describes the structure and standards for creating and modifying Ansible deployment scripts for any ContextUnity project (CONTEXTMED, future projects on `cu-projects`, or main CU services).

## Architecture — cu-projects Host

The `cu-projects` VM (192.168.77.130) hosts **multiple projects**. Each project gets:
- Its own system user, app directory (`/opt/<name>`), venv, and systemd service
- Its own Nginx site config (`sites-available/<name>.conf`)
- Its own database on an **external** PostgreSQL host (NOT local)

Shared infrastructure (Nginx, UFW, fail2ban, SSH hardening) is configured **once** per host.

```
cu-projects (192.168.77.130)
├── /opt/contextmed/       ← CONTEXTMED project
├── /opt/<next-project>/   ← future projects
├── Nginx (shared)
├── UFW (shared)
└── fail2ban (shared)

External services:
  → PostgreSQL on 192.168.77.161
  → ContextRouter on 192.168.77.124:50050
  → ContextBrain on 192.168.77.123:50051
  → ContextShield on 192.168.77.122:50054
```

## Reference Implementation

The CONTEXTMED deployment lives at `cu-projects/contextmed/ansible/`. Use it as a template.

## Deployment Rules

### 1. secrets.yml MUST be loaded via vars_files
Ansible does NOT auto-load extra YAML files from the inventory directory.
`ansible.cfg` points to `inventory/hosts.yml` — only that file is loaded as inventory.

```yaml
# ✅ CORRECT — in EVERY playbook that uses secrets
- name: My Playbook
  hosts: all
  become: true
  vars_files:
    - ../inventory/secrets.yml    # relative to playbook location

# ❌ WRONG — secrets.yml is never loaded, all vars are undefined
- name: My Playbook
  hosts: all
  become: true
  tasks: ...
```

### 2. PostgreSQL is NEVER local on cu-projects
Projects use external PG. Do NOT add a postgres role to the playbook.
- No `postgresql.service` dependency in systemd units
- DATABASE_URL points to `{{ postgres_host }}:{{ postgres_port }}`
- PG host/port defined in `hosts.yml`, password in `secrets.yml`

### 3. Nginx config is split into shared + per-project
Because the host runs multiple projects:
- `conf.d/security.conf` — rate-limit zones, server_tokens off (shared, once)
- `sites-available/00-default.conf` — default_server, reject unknown hosts (shared)
- `sites-available/<app_name>.conf` — per-project site config

Do NOT put `limit_req_zone` or `default_server` inside per-project configs.

### 4. contextcore must be synced separately
Projects depend on contextcore. The `install.yml` task must:
1. rsync contextcore to `/opt/cu/core/`
2. Patch `pyproject.toml` to replace workspace path with `/opt/contextcore`
3. Remove `[tool.uv.sources]` section
4. Install both contextcore and the project

### 5. .env file security
- Template mode MUST be `0600` (owner-only read)
- AUTH_MODE default MUST be `google`, never `none`
- DEBUG MUST be `False` in the template

### 6. 3-Tier Configuration Architecture
ContextUnity core services and projects enforce a strict 3-tier configuration hierarchy:
1. **Tier 1 (systemd-creds)**: Absolute secrets (e.g., `SHIELD_MASTER_KEY`, `CU_PROJECT_SECRET`). Deployed as encrypted credentials via `LoadCredentialEncrypted=` in systemd units. Never put these in `.env` in production.
2. **Tier 2 (YAML/TOML Config)**: Non-secret configurations (gRPC ports, hostnames, log levels). Deployed to the service working directory (`/opt/contextunity/<service>/<service>.yml`) or `/opt/<project>/config.yml`.
3. **Tier 3 (.env)**: Strictly a fallback for local development. Production deployments must NOT rely on `.env` files for non-secret configuration.

`grpc_tls_enabled` goes in `hosts.yml` (config, not secret), and controls:
- Whether TLS cert files are deployed
- Whether TLS env vars appear in `.env`
- mTLS requires CA, server cert/key, and client cert/key paths when
  `GRPC_TLS_REQUIRE_CLIENT_AUTH=true` (the ContextUnity default)

## Ansible File Layout

```
ansible/
├── ansible.cfg                     # inventory = inventory/hosts.yml
├── deploy.sh                       # CLI helper script
├── inventory/
│   ├── hosts.yml                   # Non-secret config (IPs, ports, names)
│   └── secrets.yml                 # Vault-encrypted secrets
│   └── secrets.yml.example         # Template for secrets
├── playbooks/
│   ├── site.yml                    # Full stack (base + uv + app + nginx)
│   └── deploy.yml                  # Fast deploy (sync + install + django + restart)
└── roles/
    ├── base/                       # OS packages, user, UFW, fail2ban, SSH hardening
    │   ├── tasks/main.yml
    │   └── handlers/main.yml       # restart fail2ban, restart sshd
    ├── uv/                         # uv package manager install
    │   └── tasks/main.yml
    ├── app/                        # Application deploy
    │   ├── tasks/
    │   │   ├── main.yml            # orchestrator
    │   │   ├── sync.yml            # rsync code
    │   │   ├── install.yml         # contextcore + venv + pip install
    │   │   ├── django.yml          # migrate + collectstatic
    │   │   └── tls.yml             # gRPC mTLS certificates
    │   ├── templates/
    │   │   ├── env.j2              # .env file
    │   │   └── <name>.service.j2   # systemd unit
    │   ├── handlers/main.yml       # restart <service>
    │   └── files/certs/            # TLS certificate files
    └── nginx/
        ├── tasks/main.yml
        ├── handlers/main.yml       # reload nginx
        └── templates/
            ├── shared_security.conf.j2   # rate limits (shared)
            ├── default_server.conf.j2    # catch-all (shared)
            └── <name>.conf.j2            # per-project site
```

## Variable Split: hosts.yml vs secrets.yml

### hosts.yml (non-secret, committed to git)
```yaml
app_name, app_user, app_dir, app_domain
postgres_host, postgres_port, postgres_db, postgres_user
contextrouter_host/port, contextbrain_host/port, contextshield_host/port
grpc_tls_enabled
auth_mode
gunicorn_workers, gunicorn_port, gunicorn_timeout
```

### secrets.yml (encrypted, NOT in git)
```yaml
postgres_password
django_secret_key
openai_api_key
admin_emails
allowed_login_emails
google_client_id
google_client_secret
```

## Nginx Hardening Checklist

- [ ] `server_tokens off` (in shared conf)
- [ ] `default_server` returns 444 for unknown hosts
- [ ] Rate limiting: login (5r/s), chat/AI (2r/s), general (30r/s)
- [ ] Security headers: CSP, HSTS, X-Content-Type-Options, Permissions-Policy
- [ ] Block `.git`, `.env`, `.php`, `wp-admin` paths
- [ ] Block dangerous file types in `/media/` (`.py`, `.sh`, `.sql`, `.env`)
- [ ] Block dotfiles in `/static/`
- [ ] `client_max_body_size` set appropriately
- [ ] Long timeouts only on AI/chat endpoints, not globally

## Base Role Hardening Checklist

- [ ] UFW: allow SSH (22), HTTP (80), HTTPS (443), deny all rest
- [ ] fail2ban: nginx-http-auth + nginx-limit-req jails
- [ ] SSH: `PasswordAuthentication no`, `PermitRootLogin prohibit-password`

## Adding a New Project to cu-projects

1. Copy `contextmed/ansible/` structure as a template
2. Update `hosts.yml`: new `app_name`, `app_user`, `app_dir`, `app_domain`
3. Create new `secrets.yml` with project-specific secrets
4. Create new systemd service template (`<name>.service.j2`)
5. Create new Nginx site template (`<name>.conf.j2`)
6. DO NOT create new `shared_security.conf.j2` or `default_server.conf.j2`
7. Ensure the new project DB exists on the external PG host (192.168.77.161)
8. Run `site.yml` for full setup, then `deploy.yml` for updates

## Common Pitfalls Log

| Mistake | Impact | Fix |
|---------|--------|-----|
| `vars_files` not added to playbook | All secrets undefined, deploy fails or generates empty .env | Always add `vars_files: ../inventory/secrets.yml` |
| PostgreSQL role on cu-projects | Installs local PG, wastes resources, wrong DB URL | PG is external on 161, no postgres role |
| `default_server` in per-project nginx | Second project overwrites it, conflicts | Separate `00-default.conf` file |
| `limit_req_zone` in per-project nginx | Duplicate zone error when second project added | Shared `conf.d/security.conf` |
| `AUTH_MODE` defaults to `none` | Stage open without authentication | Default to `google` |
| contextcore path wrong in rsync | Deploy fails, deps can't install | Verify path from `role_path` to contextunity monorepo |
| `.env` file mode 0644 | Other users can read secrets | Mode must be `0600` |


# ==========================================================================
# FILE: docs/runbooks/brain-diagnostics.md
# ==========================================================================

# ContextBrain Diagnostics & Operations Runbook

This guide covers operational commands, setup steps, and diagnostic SQL queries for managing the ContextBrain service.

## Service Management

### Running the Service Locally
```bash
cd services/brain
uv run contextbrain serve
```

### Running Unit & Integration Tests
```bash
cd services/brain
uv run --package contextunity-brain pytest
```

### Running Database Migrations (Alembic)
```bash
cd services/brain
uv run alembic upgrade head
```

---

## Diagnostic SQL Queries

Connect to the ContextBrain PostgreSQL database (`BRAIN_DATABASE_URL`) to inspect system states:

### 1. Check Knowledge Store Size and Distribution
```sql
-- Total number of cells in the vector/knowledge store
SELECT count(*) FROM cells;

-- Group by data source type (e.g. documentation, web crawl, manual upload)
SELECT source_type, count(*) FROM cells GROUP BY source_type;
```

### 2. Inspect Graph Connections & Relationships
```sql
-- Count relationships grouped by connection type
SELECT relation, count(*) FROM cell_edges GROUP BY relation;
```

### 3. Check pgvector Index Health and Status
```sql
-- Verify that pgvector indexes are active and queryable
SELECT * FROM pg_stat_user_indexes WHERE relname LIKE '%embedding%';
```

### 4. Inspect Hierarchical Category Taxonomy Nodes
```sql
-- Group taxonomy classes by domain (e.g. category, color, material)
SELECT domain, count(*) FROM taxonomy_nodes GROUP BY domain;
```

### 5. Monitor Ingested News Engine Status
```sql
-- Total number of news feed items
SELECT count(*) FROM news_posts;

-- Group posts by publishing or editorial status
SELECT status, count(*) FROM news_posts GROUP BY status;
```


# ==========================================================================
# FILE: docs/runbooks/commerce-operations.md
# ==========================================================================

# Commerce Platform Operations Runbook

This guide covers operational commands and diagnostic SQL queries for running the ContextCommerce package.

## Package Management & Startup

Note: Django commands are run within the storefront/PIM project workspace (e.g., `projects/traverse`).

### Apply Database Migrations
```bash
cd projects/traverse
uv run python src/manage.py migrate
```

### Run Django Development Server
```bash
cd projects/traverse
uv run python src/manage.py runserver
```

### Running Tests
To run unit and integration tests for the commerce extension package:
```bash
cd contextunity/extensions/commerce
uv run --package contextunity-ext-commerce pytest
```

---

## Ingestion & Synchronization Commands

### Run Harvester for a Specific Supplier
To run a full ingestion sweep for a given supplier:
```bash
cd projects/traverse
uv run python src/manage.py harvester_run <supplier_code> --full
```

### Match Ingested Products
To run the similarity matcher (RLM) against raw supplier products:
```bash
cd projects/traverse
uv run python src/manage.py match_products --supplier <supplier_code> --batch-size 50
```

### Sync Catalog Taxonomies to Brain
Sync local Django taxonomies to the central ltree representation in ContextBrain:
```bash
cd projects/traverse
uv run python src/manage.py taxonomy_sync --domain category
```

---

## Diagnostic SQL Queries

Run these queries on the `commerce` database instance to verify status:

### Check Active Dealers & Ingestion Timestamps
```sql
SELECT code, name, is_active, last_run FROM harvester_dealer;
```

### Check Raw Product Enrichment Queue Distribution
```sql
SELECT status, count(*) FROM harvester_dealerproduct GROUP BY status;
```


# ==========================================================================
# FILE: docs/runbooks/django-template-rendering.md
# ==========================================================================

# Django Template Debugging & Rendering Rules

This runbook documents common rendering issues in Django templates for current Django hosts such as `extensions/commerce` and external ContextUnity projects. ContextForge is Starlette-based and does not use these Django template rules.

## Root Cause: Tailwind Browser CDN

Some Django hosts use the **Tailwind CSS browser CDN** (`<script src="https://cdn.tailwindcss.com">`). This CDN scans the DOM client-side and can intercept curly braces `{{ }}` in class attributes and text content, preventing Django from rendering them correctly.

---

## The 4 Template Rules

### Rule 1: Never split `{{ }}` or `{% %}` across lines

Curly brace tags **MUST** be on a single line. Many code formatters (like Prettier or VS Code's default HTML formatter) try to wrap long lines by splitting these tags. In Django hosts using Tailwind Browser CDN, this **WILL** break rendering because the CDN fails to parse split tags.

```html
<!-- ❌ BROKEN — tag split across lines -->
<span>{{ trace.timing_ms
    }}ms</span>

<!-- ❌ BROKEN — another common formatter split -->
<a href="...">
    {{
    trace.short_id }}</a>

<!-- ✅ CORRECT — always single line -->
<span>{{ trace.timing_ms }}ms</span>
<a href="...">{{ trace.short_id }}</a>
```

#### Detection Script:
```bash
cd extensions/commerce
python3 -c "
import re, glob
for fpath in glob.glob('templates/**/*.html', recursive=True) + glob.glob('src/**/*.html', recursive=True):
    with open(fpath) as f:
        for i, line in enumerate(f, 1):
            stripped = line.rstrip()
            if re.search(r'\{\{[^}]*$', stripped) and '}}' not in stripped.split('{{')[-1]:
                print(f'{fpath}:{i}: {stripped[-80:]}')
"
```

#### Automated Correction Script:
```bash
python3 -c "
import re, glob
for fpath in glob.glob('templates/**/*.html', recursive=True) + glob.glob('src/**/*.html', recursive=True):
    with open(fpath) as f:
        content = f.read()
    original = content
    # Fix {{ }} and {% %} tags split across lines
    for pattern in [r'\{\{(?:[^}]|\}(?!\}))*\}\}', r'\{%(?:[^%]|%(?!\}))*%\}']:
        content = re.sub(
            pattern,
            lambda m: re.sub(r'\s+', ' ', m.group(0)),
            content, flags=re.DOTALL
        )
    if content != original:
        with open(fpath, 'w') as f:
            f.write(content)
        print(f'Fixed tags in: {fpath}')
"
```

### Rule 2: Never put `{{ }}` inside `class=` attributes

Tailwind CDN scans `class` attributes for utility classes. If it finds `{{ variable }}`, it corrupts the parsing for all `{{ bit }}` on the same line or nearby.

```html
<!-- ❌ BROKEN — Tailwind CDN intercepts {{ }} in class="" -->
<span class="cu-badge {{ trace.duration_class }}">{{ trace.timing_ms }}ms</span>

<!-- ✅ CORRECT — use {% if/elif %} for dynamic classes, but keep {% %} on one line -->
<span class="cu-badge {% if trace.timing_ms > 30000 %}cu-badge-rose{% else %}cu-badge-emerald{% endif %}">
    {{ trace.timing_ms }}
</span>
```

### Rule 3: ALWAYS use `|eq:` filter for comparisons (MANDATORY)

**NEVER use `==` in Django templates.** Django 5.x template parser requires spaces around `==`, but formatters, linters, and editors routinely strip them — causing `TemplateSyntaxError`. This applies to all Django hosts.

Use the custom `|eq:` filter which is immune to formatting changes.

```html
<!-- ❌ FORBIDDEN — will break when formatter removes spaces -->
{% if status == "ok" %}selected{% endif %}
{% if period_filter == 'all' %}selected{% endif %}

<!-- ❌ ALSO BROKEN — Django 5.x rejects == without spaces -->
{% if status=="ok" %}selected{% endif %}

<!-- ✅ MANDATORY — use |eq: filter always -->
{% if status|eq:"ok" %}selected{% endif %}
{% if period_filter|eq:'all' %}selected{% endif %}
{% if period_filter|eq:p %}selected{% endif %}
```

#### Detection of broken `==`:
```bash
grep -rn '==[a-zA-Z"\x27]' templates/ src/ | grep -v '!=' | grep '{%'
```

#### Automated Correction:
```bash
python3 -c "
import re, glob
for fpath in glob.glob('templates/**/*.html', recursive=True) + glob.glob('src/**/*.html', recursive=True):
    with open(fpath) as f:
        content = f.read()
    # Replace common selection patterns: if x == y or if x==y
    new_content = re.sub(r'\{%\s*if\s+([a-zA-Z0-9._]+)\s*==\s*([a-zA-Z0-9._\"'\'']+)\s*%\}',
                         r'{% if \1|eq:\2 %}', content)
    if new_content != content:
        with open(fpath, 'w') as f:
            f.write(new_content)
        print(f'Fixed comparisons in: {fpath}')
"
```

### Rule 4: Never put `{{ }}` directly as CSS values in `style=` attributes

CSS linters parse `style` attributes and flag `{{ variable }}` as **"property value expected"** — because Django template syntax isn't valid CSS. Use **CSS custom properties** (`--var`) instead: custom properties accept any token, so the linter stays quiet.

```html
<!-- ❌ BROKEN — CSS linter flags "property value expected" -->
<div class="bar" style="width: {{ pct }}%"></div>
<span style="color: {{ item.color }};">text</span>

<!-- ✅ CORRECT — use CSS custom properties -->
<!-- Option A: custom property + stylesheet rule -->
<style>
    .bar[style] { width: calc(var(--pct) * 1%); }
</style>
<div class="bar" style="--pct: {{ pct }}"></div>

<!-- Option B: for colors / simple values, set directly -->
<span style="--item-color: {{ item.color }}; color: var(--item-color);">text</span>

<!-- Option C: if only one dynamic value among static ones -->
<span style="font-weight: 700; --c: {{ item.color }}; color: var(--c);">text</span>
```

#### Detection:
```bash
grep -rn 'style="[^"]*{{' src/templates/ | grep -v '\-\-'
```

#### Automated Correction:
```bash
python3 -c "
import re, glob, os
for fpath in glob.glob('src/templates/**/*.html', recursive=True):
    with open(fpath) as f:
        content = f.read()
    original = content
    # Fix: width: {{ var }}%  →  --pct: {{ var }}
    content = re.sub(
        r'style=\"width:\s*(\{\{[^}]+\}\})%\"',
        r'style=\"--pct: \1\"',
        content
    )
    # Fix: color: {{ var }};  →  --c: {{ var }}; color: var(--c);
    content = re.sub(
        r'(?<=[;\"])color:\s*(\{\{[^}]+\}\});',
        r'--c: \1; color: var(--c);',
        content
    )
    if content != original:
        with open(fpath, 'w') as f:
            f.write(content)
        print(f'Fixed inline styles in: {fpath}')
"
```

---

## Template Validation Script

Execute this script after performing modifications on HTML template layouts to verify compiling health:

```bash
# Example for a Django host:
cd extensions/commerce && uv run python -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'commerce_test_settings')
django.setup()
from django.template.loader import get_template
templates = [
    'base.html',
]
ok = 0
for t in templates:
    try:
        get_template(t)
        print(f'✓ {t}')
        ok += 1
    except Exception as e:
        print(f'✗ {t}: {e}')
print(f'\n{ok}/{len(templates)} templates OK')
"
```


# ==========================================================================
# FILE: docs/runbooks/forge-provisioning.md
# ==========================================================================

# ContextForge provisioning

Wire Forge to Brain with an **operator bearer** — Forge never mints tokens locally.

## Local development (recommended)

First-run bootstrap:

```bash
contextunity local init          # contextunity.yml + .env skeleton + local auth login
# or manually:
contextunity config init
contextunity local auth login    # needs CU_PROJECT_SECRET in CLI env — mints profile=local
contextunity local up            # Brain/Router/Worker + Forge on :8300
```

CLI reads bearer from `credentials.json` and sets `CU_FORGE_BOOTSTRAP_BEARER` on the Forge subprocess. For local HMAC verification it also passes `CU_PROJECT_SECRET` and `CU_LOCAL_MODE=1`; Forge still does not mint tokens.
Forge dashboard: `http://127.0.0.1:8300/`

## Standalone Forge (without `local up`)

```bash
contextunity local auth login
export CU_FORGE_BOOTSTRAP_BEARER="$(jq -r '.profiles.local.token' "${CU_CONFIG_DIR:-$HOME/.contextunity}/credentials.json")"
export CU_PROJECT_SECRET="${CU_PROJECT_SECRET:?set local HMAC secret}"
export CU_LOCAL_MODE=1
export CU_BRAIN_GRPC_URL="${CU_BRAIN_GRPC_URL:-localhost:50051}"
python -m contextunity.forge
```

See `services/forge/.env.example`.

## Production / Enterprise

1. Provision the `contextforge` Shield project once:

   ```bash
   uv run contextshield create-forge
   ```

2. Operators authenticate via Shield:

   ```bash
   contextunity auth login --profile remote
   ```

3. Pass the operator bearer to Forge (`CU_FORGE_BOOTSTRAP_BEARER`) or paste at `/login/`.

Forge does **not** read `credentials.json` and does **not** call `IssueSessionToken` itself — it forwards the operator bearer to Brain. `CU_PROJECT_SECRET` is required only for local HMAC bearer verification; remote/Shield sessions use Shield public-key verification instead.

Optional:

- `FORGE_SESSION_SECRET` — Starlette cookie signing (not operator auth; dev default built-in)
- `CU_FORGE_MCP_BEARER` — same bearer for MCP HTTP on port 8301

## Runtime identity

```text
CLI mint (local auth login)  →  credentials.json
local up / manual export     →  CU_FORGE_BOOTSTRAP_BEARER
local HMAC verification      →  CU_PROJECT_SECRET + CU_LOCAL_MODE=1
Forge middleware             →  session cookie OR env bearer
BrainAdminClient / MCP       →  same bearer in gRPC metadata
Brain interceptor            →  verifies signature + scopes
```

Implementation: `forge/auth/operator_bearer.py`, `forge/data/brain_admin_client.py`.

## Verification

```bash
uv run pytest services/forge/tests -q
uv run pytest services/shield/tests/test_cli_create_forge.py -q
```

## Related

- [Operator auth](../reference/operator-auth.md) — canonical contract
- [ContextForge consolidation plan (complete)](../../../planner/plans/done/forge/H-forge-contextforge-consolidation-view-workshop-starlette-grid-view-spec.md)
- [Security model](../architecture/security-model.md)


# ==========================================================================
# FILE: docs/runbooks/mutation-testing.md
# ==========================================================================

# Mutation Testing (pytest-gremlins) Runbook

This document describes how to execute, configure, and interpret mutation testing within the ContextUnity ecosystem using `pytest-gremlins`.

---

## Overview
Mutation testing is the **quality gate** for all ContextUnity services. By injecting minor faults ("mutations") into code and verifying that tests fail, mutation testing ensures that test suites are actually validating code behavior.

---

## Running Mutation Tests

### 1. Manual Execution
To run mutation tests on a single service with caching and parallelism enabled:
```bash
# Single service — full run with caching + parallel
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=console \
       -o "addopts=" -q services/shield/tests/
```

### 2. Run for Uncommitted Changes
To run mutation tests only for changed services (e.g., during local pre-push checks):
```bash
scripts/gremlins-changed.sh
```

### 3. Generate HTML Reports
To generate an HTML report for visual analysis of zapped and surviving mutants:
```bash
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=html \
       -o "addopts=" -q services/shield/tests/
```

---

## Interpreting Results

| Status | Meaning | Action |
|--------|---------|--------|
| **Zapped** (killed) | Test detected the mutation (assert failed) | ✅ Good |
| **Survived** | Mutation did not break any test | Write tests specifically covering the mutated logic, or classify as equivalent |
| **Error** | Mutation caused an import or interpreter runtime error | Usually equivalent — verify manually |

---

## Performance Tuning & Optimizations

- **Cold run**: ~2 min per 500 mutants (4 workers, Linux).
- **Cached run**: ~8 seconds when no code changes are made.
- **Coverage-guided execution**: Automatically runs only the test cases that cover the mutated lines of code, reducing run times by ~90%.

### Key Flags
- `--gremlin-cache`: Skip zapping unchanged code on re-runs.
- `--gremlin-parallel` + `--gremlin-workers=N`: Parallel mutant execution.
- `--gremlin-batch`: Process mutants in batches to reduce subprocess overhead.
- `--gremlin-executor=fork`: Use Linux fork-based test isolation (fastest).


# ==========================================================================
# FILE: docs/runbooks/router-operations.md
# ==========================================================================

# ContextRouter Operations & Extensibility Runbook

This guide covers operational commands for the ContextRouter service, as well as the step-by-step procedure for adding new LLM providers.

## Service Management

### Running the API Gateway Server
```bash
cd services/router
uv run contextrouter serve --host 0.0.0.0 --port 8000
```

### Running Service Tests
```bash
cd services/router
uv run --package contextunity-router pytest
```

### Running Architecture Compliance Audits
Verify that no graph node instantiates LLM models directly:
```bash
cd services/router
uv run pytest tests/ -k "architecture"
```

---

## Golden Path: Adding a New LLM Provider

To integrate a new LLM provider backend into the Router registry, perform the following steps:

### 1. Implement the Model Class
Create a new provider module: `modules/models/llm/newprovider.py`. The class must subclass `BaseModel` / `BaseLLM` and implement `_generate()` and `_stream()` methods:
```python
from ..base import BaseLLM
from ..types import ModelResponse, ModelStreamChunk

class NewProviderLLM(BaseLLM):
    def __init__(self, name: str, **kwargs):
        super().__init__(provider="newprovider", model_name=name)
        # Disable provider-level SDK retries. BaseLLM handles retries natively.
        self.client = SDKClient(max_retries=0)

    async def _generate(self, request, **kwargs) -> ModelResponse:
        try:
            res = await self.client.complete(...)
            return ModelResponse(text=res.text, usage=...)
        except Exception as e:
            # Map native SDK errors to unified Router exceptions
            self._raise_unified_error(e)

    async def _stream(self, request, **kwargs):
        async for chunk in self.client.complete_stream(...):
            yield ModelStreamChunk(text=chunk.text)
```

### 2. Map Unified Exceptions
Inside `_raise_unified_error`, catch and translate errors to standard registry faults:
* `ModelRateLimitError` — Rate limits reached (triggers retry and backoff).
* `ModelQuotaExhaustedError` — Billing or quota exceeded (triggers immediate fallback, no retry).
* `ModelBudgetExceededError` — Exceeded the maximum budget requested (triggers immediate hard-stop).
* `ModelTimeoutError` — Network timeout.

### 3. Register the Provider Pattern
Add the matching pattern key to `BUILTIN_LLMS` inside `modules/models/registry.py`:
```python
BUILTIN_LLMS: dict[str, str] = {
    # Existing providers...
    "newprovider/*": "contextrouter.modules.models.llm.newprovider.NewProviderLLM",
}
```

### 4. Wire Section Configurations
Add target configuration parameters (e.g. API keys, base URLs) to the Pydantic configurations under `core/config/sections/`.

### 5. Validate the Implementation
Write and run unit tests mimicking rate limits, quota issues, and successful completion:
```bash
uv run pytest tests/unit/test_newprovider_llm.py
```


# ==========================================================================
# FILE: docs/runbooks/shield-policy-sync.md
# ==========================================================================

# Shield Policy Management and Sync Runbook

This runbook describes how to manage and synchronize policies in `contextunity.shield` when modifying project permissions, tools, or manifests.

---

## ⚠️ Core Concept: Zero-Trust Policy Sync
**Changing a project's local `contextunity.project.yaml` manifest does NOT automatically elevate its permissions in the running system.**

Policies enforced by `contextunity.shield` are stored inside the Shield database (`shield.db`). These policies dictate what Session Tokens are issued to the project at runtime. The policy must be **explicitly synchronized** by an administrative process using the `SHIELD_MASTER_KEY`.

---

## How to Synchronize a Project Policy

If you modified the permissions or `tools` in a project's `contextunity.project.yaml`, you must push these changes to Shield's database.

### 1. Manual CLI Sync

You can update a project's allowed permissions directly using the `contextshield` CLI tool.

#### Option A: Local DB Mode (requires SHIELD_MASTER_KEY)
If running directly on the Shield host or with access to the Shield database file:
```bash
# 1. Provide the infrastructure master key
export SHIELD_MASTER_KEY=your_base64_master_key_here

# 2. Update permissions locally
uv run contextshield project-policy <project_id> --set brain:read,tools:write,memory:read
```

#### Option B: Remote Mode (requires Admin Token)
If modifying policy remotely over the gRPC service mesh without database access:
```bash
# 1. Point to the contextunity.shield gRPC service
export CU_SHIELD_GRPC_URL=localhost:50054

# 2. Update permissions remotely using an admin token
uv run contextshield project-policy <project_id> --set brain:read,tools:write,memory:read --admin-token <admin_token>
```

**Expected output:**
```
✅ Policy updated locally/remotely for '<project_id>':
   Max TTL:         3600 seconds
   Allowed:         brain:read, tools:write, memory:read
```

### 2. Syncing/Registering via Ansible
We use a dedicated ansible playbook (`register_tenant.yml`) executed on the `cu-shield` host itself where TLS certificates and database access are configured.

From the repository root, run:
```bash
ansible-playbook -i infrastructure/ansible/inventory.ini infrastructure/ansible/playbooks/register_tenant.yml
```
You will be prompted for the Tenant ID (Project ID) and the list of services (e.g. `brain,router`).


### 3. Applying the New Policy
After syncing the policy, the running application might still be using a cached Session Token.
**You must restart the project's application server (e.g., Django / FastAPI)** to abandon the cached token and request a fresh one from Shield.

---

## Project Registration Flow

The registration flow bridges the gap between an independent project application (e.g., Django) and the central ContextUnity infrastructure.

```
┌─────────────────┐             ┌──────────────────┐             ┌────────────────┐
│   Project SDK   │             │   Router Service │             │ Shield Service │
└────────┬────────┘             └────────┬─────────┘             └────────┬───────┘
         │                               │                                │
         │  1. IssueSessionToken         │                                │
         ├───────────────────────────────┼───────────────────────────────>│
         │  2. Return Signed SessionToken│                                │
         |<──────────────────────────────┼────────────────────────────────┤
         │                               │                                │
         │  3. RegisterManifest(Token)   │                                │
         ├──────────────────────────────>│                                │
         │                               │  4. Verify Token (Ed25519)     │
         │                               ├───────────────────────────────>│
         │                               │  5. Transitive Trust Approved  │
         │                               |<───────────────────────────────┤
         │                               │                                │
```

---

## Incident: Revoking a Compromised Session Token

**A leaked session token is not fully contained by revoking the token alone.**
The project's HMAC bootstrap secret can mint a *new* session token at any time —
revoking only the leaked token leaves the minter in the attacker's hands. Always
do **both** steps below.

Both `--revoke-token` and `--revoke-all` are Redis-backed and therefore only
available remotely (`--admin-token`), not against the local DB.

### 1. Denylist the specific token (if you have its `revocation_id`)

`IssueSessionToken` returns a `revocation_id` alongside the `session_token`
(distinct from the token's `token_id`). If you captured it at issuance time:

```bash
uv run contextshield project-policy <project_id> \
  --admin-token <admin_token> \
  --revoke-token "session:<project_id>:<opaque-suffix>"
```

This adds the id to the Redis denylist; the interceptor rejects it fail-closed
on the next request, self-expiring with the token's remaining TTL (override
with `--revoke-token-ttl <seconds>` if it should outlive the server default).

### 2. If you do NOT have the `revocation_id` (or must assume multiple leaked tokens)

Bump the project's revoke-all epoch. This invalidates **every** outstanding
session token for the project in O(1) — no enumeration, no key rotation:

```bash
uv run contextshield project-policy <project_id> \
  --admin-token <admin_token> \
  --revoke-all
```

Any session token whose issue time predates the bump is rejected on next use.
New tokens issued after the bump are unaffected.

### 3. Always also rotate the HMAC bootstrap secret

Neither step above stops the attacker from minting a **new** session token if
they still hold the project's bootstrap HMAC secret. Rotate it in the same
incident — remotely, with the same admin token used above (no local
`SHIELD_MASTER_KEY` access required):

```bash
uv run contextshield project-reset-hmac <project_id> --admin-token <admin_token>
```

(If you do have local DB access instead, omit `--admin-token` to reset against
the local `shield.db` directly.)

Any service instance relying on the old HMAC secret for bootstrap auth must be
updated with the new one (it is returned in the response — treat it as a
secret, do not log it).

> **Rule of thumb:** revoke (token or all) **+** `reset_hmac`, together. Doing
> only one leaves an active path back in for the attacker.

---

## Troubleshooting Policies

### "Attenuation violation: requested permissions exceed parent scope"
- **Symptom**: The `contextunity.router` graph execution fails with an error that the requested tool permission exceeds the parent scope.
- **Cause**: The tool was not present in the project's policy in `shield.db` when the Session Token was minted.
- **Fix**: Run `sync-policy` for the project and **restart the project's web service**.

### "Shield: SyncProjectPolicy denied — invalid token"
- **Symptom**: The `sync-policy` command fails with a cryptographic verification error.
- **Cause**: The `SHIELD_MASTER_KEY` does not match the key that `contextunity.shield` was started with, or Shield is in an inconsistent PKI state.
- **Fix**: Verify `SHIELD_MASTER_KEY` matches the Shield environment configuration.

### "sqlite3.OperationalError: attempt to write a readonly database"
- **Symptom**: `sync-policy` fails on the Shield host.
- **Cause**: `shield.db` is owned by `root` but `contextunity.shield` runs as the `contextunity` user.
- **Fix**: Fix permissions:
  ```bash
  chown contextunity:contextunity /opt/contextunity.shield/data/shield.db
  chmod 660 /opt/contextunity.shield/data/shield.db
  ```


# ==========================================================================
# FILE: docs/runbooks/view-operations.md
# ==========================================================================

# ContextForge Operations Runbook

This guide covers operational commands and MCP tool listings for ContextForge. The old ContextView service was merged into `services/forge`; `view` remains only as a deprecated alias in local startup scripts.

## Operations & Execution

### Start Dashboard

```bash
uv run --package contextunity-forge python -m contextunity.forge
```

The Starlette dashboard listens on `127.0.0.1:8300` by default.

### Start FastMCP stdio Server

```bash
uv run --package contextunity-forge python -m contextunity.forge mcp
```

### Start FastMCP HTTP/SSE Server

```bash
uv run --package contextunity-forge python -m contextunity.forge mcp --http
```

HTTP/SSE MCP binds loopback by default on port `8301` and requires `CU_FORGE_MCP_BEARER` unless `FORGE_MCP_INSECURE=1` is explicitly set.

### Run Tests

```bash
uv run pytest services/forge/tests -q
```

## Brain Admin Access

Forge does not host a separate AdminService gRPC server and does not query Brain's database directly. Dashboard and MCP observability tools call ContextBrain Admin RPCs through `services/forge/src/contextunity/forge/data/brain_admin_client.py`.

## AI Administration Tools (FastMCP)

| Category | Available Tools |
|----------|-----------------|
| **Observability** | `search_traces`, `get_trace_details`, `list_tenants`, `get_filter_options`, `get_analytics_summary`, `get_system_analytics`, `get_cells`, `get_memory_layer_stats`, `search_episodes` |
| **DevTools** | `run_ruff`, `run_tests`, `list_services`, `get_service_structure`, `get_service_fulldoc` |
| **Docs** | `search_docs`, `get_doc`, `list_docs`, `doc_stats` |
| **Ingestion** | `refresh_docs`, `check_staleness`, `cleanup_stale` |

## Dashboard Routes

| Route | Purpose |
|-------|---------|
| `/` | Overview |
| `/traces/` | Trace search |
| `/traces/{trace_id}/` | Trace detail |
| `/agents/` | Agent records |
| `/agents/hierarchy/` | Agent hierarchy |
| `/events/` | Event search |
| `/memory/` | Memory statistics |
| `/memory/events/` | Episodic event search |
| `/api/chart-data/` | Chart data API |
| `/grid/preferences/` | Grid preference persistence |


# ==========================================================================
# FILE: docs/runbooks/worker-operations.md
# ==========================================================================

# Worker Service Operations Runbook

This guide covers operational commands and CLI parameters for managing background Temporal workers and workflows.

## Execution Modes

ContextWorker operates in one of two modes:
1. **gRPC Interface (Default)**: Handles request-response actions like starting workflows and querying task statuses.
2. **Temporal Executor**: Spawns actual worker processes listening on Temporal queues.

### Run gRPC Service
```bash
cd services/worker
uv run contextworker serve
```

### Run Temporal Worker (All Registered Modules)
```bash
cd services/worker
uv run contextworker temporal
```

### Run Temporal Worker (Selective Modules Only)
```bash
cd services/worker
uv run contextworker temporal --modules harvest gardener
```

### Run Worker Tests
```bash
cd services/worker
uv run --package contextunity-worker pytest
```

---

## Schedule Management CLI

Schedules can be registered, listed, paused, or triggered via the schedules sub-command:

### Provision Default Schedules for a Tenant
```bash
cd services/worker
uv run python -m contextunity.worker.schedules create --tenant-id <tenant_id>
```

### List All Active Schedules
```bash
cd services/worker
uv run python -m contextunity.worker.schedules list
```

### Toggle and Trigger Schedules
```bash
cd services/worker
# Pause a schedule
uv run python -m contextunity.worker.schedules pause <schedule_id>

# Run a schedule execution immediately
uv run python -m contextunity.worker.schedules trigger <schedule_id>

# Delete a schedule
uv run python -m contextunity.worker.schedules delete <schedule_id>
```


# ==========================================================================
# FILE: docs/testing/acdd_methodology.md
# ==========================================================================

# Agentic Contract-Driven Development / ACDD

ACDD is a development method for agentic systems where every feature is defined as a stack of contracts before it becomes production code.

It is designed for systems like ContextUnity: open, distributed, memory-driven, agent-operated, CLI-accessible, and security-first.

The core rule is simple:

> No feature is done until a human can understand it, a CLI can expose it, an agent can use it, and a test can prove it.

## 1. Golden Scenario First

Start with the observable result.

Before writing implementation code, define what “done” means in a form that can be verified.

This may be:

- a golden test;
- an acceptance scenario;
- a fixture-based regression case;
- a trace expectation;
- a CLI smoke test;
- a failure-mode scenario.

If a test cannot be written yet, write the scenario first.

The goal is not to force premature unit tests, but to prevent vague features.

A feature without a verifiable success condition is not ready for development.

## 2. Contract Documentation Second

Document the feature before implementing it.

This is not marketing documentation.

This is the human contract.

It must explain:

- goal;
- inputs;
- outputs;
- invariants;
- permissions;
- failure modes;
- expected side effects;
- validation method.

If the feature cannot be explained clearly to a human, the design is not ready.

For ContextUnity, this documentation should live close to the project knowledge layer, so agents can retrieve it later through the shared memory/documentation system.

This matches the broader ContextUnity idea: projects should not start from emptiness, but from accumulated context and reusable knowledge.

## 3. Interface Third

Define the smallest usable interface before building internals.

Usually this should be a CLI command.

For example:

```bash
contextunity memory inspect <id>
contextunity forge run <blueprint>
contextunity skill validate <skill-name>
```

The CLI is not just a user tool.

It is a design pressure test.

If the CLI command is hard to name, hard to explain, or requires too many flags, the API surface is probably too complex.

For non-CLI-first features, define the smallest equivalent interface:

* API endpoint;
* UI action;
* config entry;
* event type;
* manifest field;
* debug command.

Every non-trivial feature should still have at least one inspectable CLI/debug surface.

## 4. Agent Skill Fourth

Make the feature usable by agents before treating it as complete.

An agent skill is the agent-facing contract.

It defines when and how an agent may use the feature.

Minimum skill structure:

```md
# Skill: <name>

## Goal
What the agent can accomplish.

## Inputs
Required context, files, commands, permissions.

## Preconditions
What must be true before execution.

## Procedure
Step-by-step workflow.

## Allowed Tools
Commands, APIs, MCP tools, services.

## Validation
How the agent proves success.

## Failure Modes
What to do when execution fails.

## Output Contract
What artifact or result must be produced.
```

This is the “platform eating its own dog food” moment.

If ContextUnity exposes capabilities to agents, those capabilities must be described, constrained, executable, and testable.

This fits the manifesto’s model where agents exchange references, operate through shared memory, and write reusable procedural knowledge rather than passing uncontrolled blobs of context.

## 5. Development Last

Only now implement.

Implementation must satisfy all previous contracts:

* golden scenario passes;
* documentation remains accurate;
* interface works;
* agent skill is executable;
* failure modes are observable;
* permissions are minimal;
* traces are inspectable.

Development is not delayed for bureaucracy.

It is delayed until the target is stable enough to avoid waste.

The loop should stay short:

```text
scenario → contract → interface → skill → thin implementation → validation → refinement
```

ACDD is not waterfall.

It is a compact contract loop.

## Required Invariants

Every ACDD feature should preserve these invariants:

* works locally first;
* does not require hidden state;
* exposes inspectable behavior;
* has explicit permissions;
* has defined failure modes;
* produces auditable traces;
* keeps documentation near implementation;
* can be used by humans and agents;
* does not bypass security boundaries;
* can be validated without guessing.

For ContextUnity specifically:

* memory must be reference-oriented where possible;
* agent execution must be sandbox-aware;
* capabilities must be attenuated;
* generated code must pass policy checks;
* secrets must remain inside the owning perimeter;
* every cross-boundary action must be explicit and signed.

These invariants align with the manifesto’s security model: security is not a layer, but part of the architecture itself.

## Validation Levels

Use progressive validation instead of a single “done” flag.

```text
L0 — contract exists
L1 — interface exists
L2 — smoke test passes
L3 — golden scenario passes
L4 — agent skill executes successfully
L5 — regression test added
L6 — traces and failure modes verified
```

A feature can be merged only after the required level for its risk class is met.

Low-risk internal utility may require L2-L3.

Agent-executed or security-sensitive functionality should require L4-L6.

## Failure Modes

Every feature must define what happens when:

* context is missing;
* memory is stale;
* permissions are insufficient;
* tool execution fails;
* agent output is ambiguous;
* partial success occurs;
* external service is unavailable;
* generated code is rejected;
* validation fails;
* confidence is too low.

Failure behavior is part of the contract.

A feature that only works on the happy path is not complete.

## ACDD Contract Stack

Each feature has five contracts:

```text
1. Test Contract       — how success is proven
2. Human Contract      — how humans understand it
3. Interface Contract  — how humans operate it
4. Agent Contract      — how agents use it
5. Code Contract       — how implementation satisfies all above
```

This is the core of ACDD.

Not “write tests, then docs, then code.”

Rather:

> Build every feature as a contract stack before building it as code.

## Short Definition

Agentic Contract-Driven Development is a method for building agentic systems where every feature is specified through verifiable scenarios, human-readable contracts, usable interfaces, executable agent skills, and only then implementation.

## One-Line Formula

```text
ACDD = Golden Scenario + Human Contract + Interface Contract + Agent Skill + Implementation
```

## Final Rule

```text
If it cannot be tested, it is vague.
If it cannot be documented, it is confused.
If it cannot be exposed through an interface, it is overcomplicated.
If it cannot be used by an agent, it is not agentic.
If it cannot be audited, it is not production-ready.
```


# ==========================================================================
# FILE: docs/testing/agent_boundary_examples.md
# ==========================================================================

# Agent Boundary Examples

## Allowed
- Agent uses `mcp_lean-ctx_ctx_read` to scan `services/brain/`.
- Agent generates a unit test locally using a disposable sandbox.
- Agent writes a plan to `planner/plans/active/`.

## Forbidden
- Agent uses `ctx_shell` to run `git push origin main` autonomously.
- Agent connects to `redis://prod.contextunity.internal` to clear cache.
- Agent ignores ContextToken boundaries when suggesting code for `services/shield/`.


# ==========================================================================
# FILE: docs/testing/codebase_inspection.md
# ==========================================================================

# Codebase Inspection Checklist

**Context:** Phase 0 Preflight (CU-235)

## Instructions
Execute this checklist to verify physical codebase layout before commencing Phase 1 architectural changes. Check off items as they are audited.

## The Checklist

### 1. Service Paths
- [ ] Locate `Router` service and entrypoints.
- [ ] Locate `Brain` service and entrypoints.
- [ ] Locate `Worker` service and entrypoints.
- [ ] Locate `Shield` service and entrypoints.
- [ ] Locate `View` (Forge/Workshop) service and entrypoints.
- [ ] Check for presence of legacy `Zero` service.

### 2. Database & State
- [ ] Identify location of `Brain` Alembic migrations.
- [ ] Identify location of `View` Django migrations.
- [ ] Locate main database model definitions for each service.

### 3. Contracts & Interfaces
- [ ] Locate `.proto` definitions for gRPC boundaries.
- [ ] Confirm synchronization mechanism for protos (e.g., `build_protos.py`).

### 4. Tests & CI
- [ ] Locate unit and integration test anchors for each core service.
- [ ] Locate CI pipeline definitions (e.g., GitHub Actions or equivalent).

### 5. Manifest & Compiler
- [ ] Locate the `Cortex` manifest compiler implementation within the Router.
- [ ] Identify manifest validation rules and dependencies.

### 6. CLI & Local Bootstrap
- [ ] Locate local environment deployment definitions (e.g., `docker-compose.yml`, CLI entrypoints).

### 7. Security Boundaries
- [ ] Locate `Shield` interception and `ContextToken` verification boundaries.
- [ ] Note any security shortcuts (e.g., test modes, bypassed checks).


# ==========================================================================
# FILE: docs/testing/extension_boundary_examples.md
# ==========================================================================

# Extension Boundary Examples

Extensions (`extensions/`) are vertical business integrations. They must never dictate platform behavior.

## Allowed
- Implementing a custom `ProductEnricher` graph for `commerce`.
- Creating a new API route in `view` that imports from `extensions/commerce/`.

## Forbidden
- Modifying `packages/core/protos/` to add an e-commerce specific field.
- Modifying `services/router/` to hardcode `commerce` logic.


# ==========================================================================
# FILE: docs/testing/naming_lint_sample.md
# ==========================================================================

# Naming Lint Sample

This serves as a golden sample for future AST/linting rules to enforce canonical terminology.

## Allowed (Canonical)
```python
class ContextUnit:
    pass

class ContextBrainClient:
    pass

class ShieldToken:
    pass
```

## Forbidden (Legacy/Ad-hoc)
```python
# ERROR: Use ContextUnit, not PromptTask
class PromptTask:
    pass

# ERROR: Use ContextBrainClient, not VectorDB
class VectorDB:
    pass

# ERROR: Use Extension, not Plugin
class SearchPlugin:
    pass
```


# ==========================================================================
# FILE: docs/testing/phase0_rollback_rules.md
# ==========================================================================

# Phase 0 Rollback and Change Control Rules

This document specifies how changes to the Phase 0 doctrine (naming, authority, boundaries) are managed and rolled back.

## 1. Change Control Requirements
Any modification to Phase 0 artifacts must include:
- A documented reason for the shift.
- A scan of impacted downstream artifacts (e.g., if renaming a concept, all related `phase-*.md` documents must be updated).
- An update entry in `planner/roadmap/progression.md`.

## 2. Rollback Triggers
Roll back a Phase 0 change if:
- It introduces an unresolvable contradiction with the `ContextUnity_Manifest`.
- It breaks the `Source Authority Stack` (e.g., creating a local override that obscures a canonical rule).
- It creates a regression in Agent boundaries (e.g., accidentally permitting uncontrolled egress).

## 3. Rollback Procedure
1. Revert the markdown file to the previous stable commit.
2. Search and revert any downstream updates that applied the flawed rule.
3. Add a post-mortem note in `planner/roadmap/progression.md`.

## 4. Examples
- **Terminology Rollback:** If `ContextUnit` was mistakenly renamed to `PromptTask`, revert the `canonical_vocabulary.md` and run `git revert` on the associated commits.
- **Tenant Doctrine Change:** If a new tenant rule is added, it *must* immediately generate a follow-up ticket for Phase 1 to write a test asserting the new isolation boundary.


# ==========================================================================
# FILE: docs/testing/phase_gate_template.md
# ==========================================================================

# Phase Gate Template

## Phase Summary
- **Phase:** [Number] - [Title]
- **Owner:** [Agent/Human]

## ACDD Readiness Checklist (Per Feature)
- [ ] **Golden Scenario:** Golden tests or explicit acceptance scenarios written.
- [ ] **Contract Documentation:** Human-readable goals, I/O, permissions, and invariants documented.
- [ ] **Interface:** Minimal usable surface defined (API, CLI, Config).
- [ ] **Agent Skill:** Skill created in `.agents/skills/` (Agents can use the feature).
- [ ] **Development:** Implementation matches the contract, golden tests pass.

## System Readiness Checklist
- [ ] Rollback rule tested and verified.
- [ ] Tenant Isolation proven (tests passing).
- [ ] Performance metrics within SLAs.
- [ ] Tracing and logs correctly emit to UniversalDebugBus.
- [ ] Idempotent behaviors / failure states proven.

## Approval
- **Status:** [Ready | Blocked]
- **Notes:** ...


# ==========================================================================
# FILE: docs/testing/phase_readiness_contract.md
# ==========================================================================

# Phase Readiness Contract

Every implementation phase in ContextUnity (Phase 1–8) MUST prove readiness before completion using the **Agentic Contract-Driven Development (ACDD)** methodology. This ensures no half-baked state is merged into the mainline, and that all features are immediately usable by both humans and AI agents.

## The ACDD Loop (Per Feature)

Every feature developed in a phase must pass through the ACDD loop:
1. **Golden Scenario First:** Observable success defined (via tests or explicit acceptance cases) before implementation.
2. **Contract Documentation Second:** Goal, I/O, invariants, and failure behaviors documented for humans.
3. **Interface Third:** The smallest usable surface (CLI, API, UI, or Config) defined.
4. **Agent Skill Fourth:** A structured skill created in `.agents/skills/` so agents know how to use the feature.
5. **Development Last:** Implementation proceeds only when the target is clear, tests pass, and the skill is executable.

## Required System Proofs for Completion

Beyond the feature-level ACDD loop, the phase as a whole must prove:
1. **Rollback Rule:** Explicit instructions to revert the phase on catastrophic failure.
2. **Tenant Isolation Proof:** Tests asserting that data/execution context cannot bleed between tenants.
3. **Performance & Reliability Baseline:** Benchmarks ensuring the change does not regress SLAs.
4. **Observability & Debug Proof:** Log emission, tracing spans, and UniversalDebugBus integration verification.
5. **No-Change / Failure-State Proof:** Tests verifying system stability and idempotent behavior.


# ==========================================================================
# FILE: docs/testing/rollback_template.md
# ==========================================================================

# Rollback Template

## Trigger Condition
[Define what event or failure rate triggers the rollback]

## Execution Steps
1. [Step 1: E.g., Reverse migrations: `alembic downgrade ...`]
2. [Step 2: E.g., Restore previous Docker image tag]
3. [Step 3: E.g., Flush impacted Redis caches]

## Verification
- [ ] Confirm service health endpoint returns `200 OK`.
- [ ] Confirm no orphaned tenant data remains.


# ==========================================================================
# FILE: docs/testing/source_rescan_checklist.md
# ==========================================================================

# Source Rescan Checklist

Use this checklist before beginning any new architectural phase or milestone.

- [ ] I have read the Canonical Vocabulary (`docs/naming/canonical_vocabulary.md`).
- [ ] I have read the Agent Work Contract (`docs/boundaries/agent_work_contract.md`).
- [ ] I have reviewed the `planner/roadmap/phase-XX/phase-XX.md` doctrine for the active phase.
- [ ] I have verified the current system architecture in `planner/code/components/`.
- [ ] My proposed design does not violate the Source Authority Stack.


# ==========================================================================
# FILE: docs/testing/tenant_policy_examples.md
# ==========================================================================

# Tenant Policy — Verifiable Edge Cases

These examples define strict, testable boundaries for `_system`, `_doc`, `_test`, and project tenants.
Each scenario maps directly to the policies defined in `docs/tenant_policy.md` and serves as a Phase 1 RLS test derivation source.

## 1. Cross-Tenant Denial

| Scenario | Expected Result |
|---|---|
| A graph running under `contextmed` queries `cells` without `WHERE tenant_id = 'contextmed'` | RLS denies all rows; query returns empty set |
| Project A (`pinkpony`) attempts to read a BrainCell owned by Project B (`contextmed`) | Zero rows returned; no error leaks metadata about the target record |
| An agent running under `contextmed` issues `SELECT * FROM cells WHERE tenant_id = '_system'` | Zero rows returned |

## 2. System Tenant (`_system`)

| Scenario | Expected Result |
|---|---|
| Reading global configuration and emitting UniversalDebugBus metrics | Allowed |
| Reading or writing `project_*` data from `_system` | Forbidden — RLS denies cross-tenant access |
| Platform API exposing filtered, aggregated `_system` metrics to authorized users | Allowed through explicit platform API boundaries only |

## 3. Doc Tenant (`_doc`)

| Scenario | Expected Result |
|---|---|
| A project tenant queries `_doc` cells without explicit doc-read `ContextToken` permission | Zero rows returned |
| A project tenant queries `_doc` cells **with** valid `ContextToken` carrying doc-read permission and matching `visibility` tier | Rows returned for the matching visibility tier only |
| An agent attempts to `INSERT` into `_doc` without the Documentation Builder role | RLS or application-level check rejects the write |
| Applying a blanket `USING true` RLS policy to `_doc` | Forbidden — must use metadata-driven access |

## 4. Test Tenant (`_test`)

| Scenario | Expected Result |
|---|---|
| A project tenant queries `_test` golden fixtures directly | Zero rows returned; `_test` is invisible to project RLS policies |
| Dream Cycle consolidation sweep includes `_test` tenant records | `_test` records are filtered out; never appear in BrainEngram compilation input |
| LoRA distillation pipeline queries BrainSynapse Q-values from `_test` | Zero rows returned; `_test` is excluded from training data |
| Cross-tenant queries between `_test` and project tenants | Physically impossible by design |

## 5. Audit Tenant (`_audit`)

| Scenario | Expected Result |
|---|---|
| An agent attempts to `INSERT` directly into `_audit` tenant | Application-level check rejects; only `WorkerAuditor` pipeline may write |
| `_audit` artifact missing `subject_tenant_id` or evidence hash | Ingestion rejected by the pipeline validation |
| An `_audit` record references raw tenant evidence | Forbidden — `_audit` stores derived artifacts only; raw evidence remains under the original tenant |

## 6. Token and Session Variable Enforcement

| Scenario | Expected Result |
|---|---|
| A database transaction executes without `SET LOCAL contextunity.current_tenant = '...'` | Query fails or returns zero rows for all tenant-scoped tables |
| A `ContextToken` with `tenant_id = 'contextmed'` is used, but the DB session variable is set to `pinkpony` | Token validation fails before the query reaches the database |
| A `ContextToken` has expired (`TTL` exceeded) | gRPC interceptor rejects the request before any DB access |

## 7. Project Tenant (`project_*`)

| Scenario | Expected Result |
|---|---|
| `project_pinkpony` reads its own vectors, creates its own extensions | Allowed |
| `project_pinkpony` discovers or queries vectors belonging to `project_nszu` | Forbidden — zero rows returned |
| Cross-tenant sharing between two project tenants via direct DB reads | Forbidden; only via explicit Platform API boundaries (e.g., Provider mode via ContextRouter) |


# ==========================================================================
# FILE: docs/testing/type-checking.md
# ==========================================================================

# Type Checking

ContextUnity uses [basedpyright](https://docs.basedpyright.com/) for static type analysis across all packages and services.

## Running Locally

```bash
# Full monorepo (same as pre-commit quality gate):
uv run basedpyright --project pyrightconfig.json --warnings

# Stricter warnings on core only:
uv run basedpyright packages/core/src --warnings
```

## Configuration

Single root [`pyrightconfig.json`](../../pyrightconfig.json) extends [`types/django/pyrightconfig.base.json`](../../types/django/pyrightconfig.base.json):

- **Included**: `packages/{core,cli}/src`, all `services/*/src`, `extensions/{commerce,rag,spatial}/src`
- **Excluded**: protobuf stubs, tests, migrations
- **Mode**: `typeCheckingMode: strict`, **Python 3.13**
- **Django stubs**: `types/django/stubs` via `stubPath` + per-package `executionEnvironments` (strict model field checks; no `report*`: `"none"` overrides)
- **Third-party stubs**: `reportMissingTypeStubs: false` in baseline — targeted stubs in `types/django/stubs/` instead of CI noise per PyPI package
- External Django hosts extend the same baseline — see [`types/django/README.md`](../../types/django/README.md)

## Pre-Commit Hook

Via [`.pre-commit-config.yaml`](../../.pre-commit-config.yaml): protos, ruff (`check --fix` + `format`), basedpyright (`--warnings`, zero errors/warnings), pytest for staged areas.

```bash
uv run pre-commit run --all-files
```

## Pre-Push Hook

Full pytest including `tests/integration_inproc` and all extension tests — see [`scripts/hooks/pre-push`](../../scripts/hooks/pre-push).

## Rules

1. **No `type: ignore`** in production code without inline justification.
2. **No `Any`** without an inline comment explaining why stronger typing is not feasible.
3. **No `cast()`** unless dealing with untyped third-party code or generated stubs. Prefer `isinstance` narrowing, `Protocol`, or **`contextunity.core.narrowing`** (`as_str`, `as_json_dict`, …) for bare `object`; use `sdk.payload.get_*` for L3 payload keys — see [type-boundaries.md §4.5](../architecture/type-boundaries.md).
4. **All exception codes** must be registered in `ErrorRegistry` via `@register_error`.
5. **All `except Exception`** handlers in service code must either re-raise as a domain exception or have a `# graceful-degrade: <reason>` comment.

## Error Contract Tests

```bash
uv run pytest packages/core/tests/test_exceptions_contract.py -v
```
