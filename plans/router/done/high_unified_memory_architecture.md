# Unified Memory Architecture (5-Layer Memory System) — Hybrid (Redis + Postgres)

## Context / Dependency on Base backend

This plan **sits on top of** the Base Postgres+pgvector knowledge store introduced in:
- `../archive/high_postgres_pgvector_knowledge_store.md`

Execution sequencing is covered in:
- `../archive/high_memory_cache_transition.md`

## 1) Architecture Overview

### The 5 Layers (storage + purpose)

1. **Semantic Memory (Postgres, pgvector)**:
   - **Source**: `knowledge_nodes` from the Base knowledge store.
   - **Purpose**: stable world/enterprise knowledge (corpus + ontology/graph facts).
2. **Episodic Memory / Journal (Postgres, pgvector)**:
   - **Purpose**: “What happened recently?” per user + session; supports time decay.
3. **Entity Memory / Profile (Postgres)**:
   - **Purpose**: persistent “facts” about user (preferences, goals, constraints), with confidence + provenance.
4. **Procedural Memory / Tool Registry (Postgres, pgvector)**:
   - **Purpose**: retrieve the most relevant tool(s) dynamically based on user intent and tool docstrings/schema.
5. **Working Memory / Hot State (Redis)**:
   - **Purpose**: fast mutable state for the current thread; LangGraph checkpointing (`StateSnapshot`) + variable stack.

### Retention & Lifecycle
- **Episodic Memory Retention**: 30 days.
- **Fact Distillation**: After 30 days, episodes are refined by a background agent to extract persistent facts into **Entity Memory**, then deleted.
- **Time Decay**: Retrieval weights recent entries higher using the `created_at` timestamp.

### Boundary: brain vs transport

Keep the shared-brain constraint: **contextrouter stays project-agnostic and transport-free**.

- `contextunity.router` **owns**:
  - the `MemoryManager` *interface* and typed inputs/outputs used by graph nodes/prompt assembly
  - logic for assembling a **context block** from returned memory records (formatting + truncation)
- `apps/api` **owns**:
  - concrete Postgres/Redis implementations (connection pools, row-level security, tenancy, session cookies/JWT)
  - write-path triggers (when to write episodes, when to extract facts)

### Data flow (per turn)

```mermaid
flowchart LR
  U[User message] --> API[apps/api transport]
  API --> LG[LangGraph run\ncontextrouter]

  subgraph Memory["Memory System (this plan)"]
    WM[Working Memory\nRedis\nStateSnapshot] --> MM[MemoryManager.compile_context]
    SM[Semantic Memory\nPostgres\nknowledge_nodes] --> MM
    EM[Episodic Memory\nPostgres\nepisodic_events] --> MM
    UM[Entity Memory\nPostgres\nuser_facts] --> MM
    PM[Procedural Memory\nPostgres\ntool_skills] --> MM
  end

  LG --> MM
  MM --> P[Prompt assembly\n(system context block)]
  P --> LLM[LLM + tools]
  LLM --> LG
```

## 2) Schema Design (SQLModel sketch)

Notes:
- Use the same Postgres cluster/extensions as Base:
  - `vector` (pgvector)
  - `ltree` (optional for facts, but allowed if helpful)
- All tables must be **tenant-safe**: every query is scoped by `user_id` (and optionally `tenant_id`, `session_id`) in the application layer.

### A) Semantic Memory (existing)

Use `knowledge_nodes` from the Base backend:
- Stores ingested documents (chunks) and KG concepts.
- Used for: corpus retrieval and graph facts.

### B) Episodic Memory (The Journal)

#### Table: `episodic_events`

Fields (required):
- `id` (UUID, PK)
- `user_id` (UUID, indexed)
- `session_id` (TEXT, indexed; API session/thread identifier)
- `content` (TEXT)
- `embedding` (VECTOR)
- `created_at` (TIMESTAMPTZ, indexed) — **critical** for time decay
- `metadata` (JSONB)

Indexes:
- HNSW on `embedding` (`vector_cosine_ops`)
- BTREE on `user_id`
- BTREE on `created_at` (and/or composite `(user_id, created_at DESC)`)

### C) Entity Memory (User Profile)

#### Table: `user_facts`

Fields (required):
- `user_id` (UUID)
- `fact_key` (TEXT)
- `fact_value` (JSONB)
- `confidence` (FLOAT 0–1)
- `source_event_id` (UUID, FK → `episodic_events.id`) — provenance

Constraint:
- Unique `(user_id, fact_key)`

### D) Procedural Memory (Tool Registry)

#### Table: `tool_skills`

Fields (required):
- `tool_name` (TEXT, PK)
- `description` (TEXT)
- `embedding` (VECTOR)
- `schema` (JSONB)

### E) Working Memory (Hot State) — Redis

Purpose:
- LangGraph checkpointing (`StateSnapshot`) + bounded scratch state (TTL/size caps)

## 3) The `MemoryManager` Interface

`MemoryManager` is a single façade used by the agent to read memory layers and produce a **prompt-ready context block**.

Hard requirements:
- async (I/O bound: Postgres + Redis)
- deterministic under identical inputs
- never includes cross-user data

Recommended surface:
- `compile_context(user_id, query, state) -> str`
- write-path hooks (post-turn / async job):
  - append episode
  - upsert fact
  - register tool skill

## Definition of Done

- [x] Postgres schema includes `episodic_events`, `user_facts`, `catalog_taxonomy` with required constraints and indexes
- [x] `MemoryManager.compile_context()` composes Semantic + Episodic + Entity memory into a stable context block
- [x] Working memory uses Redis for LangGraph checkpointing
- [x] No changes to frontend contracts or SSE event shapes
