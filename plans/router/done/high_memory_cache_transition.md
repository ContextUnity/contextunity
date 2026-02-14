# Transition Plan (PRO): Unified Memory (5 layers) + Redis Semantic Cache

## Purpose

This plan is the **Pro add-on execution bridge** on top of the Base backend:

- Unified 5-layer memory system (Semantic/Episodic/Entity/Procedural/Working)
- Redis semantic cache (multi-tenant) for retrieval/context compilation

Base backend migration is covered in:
- `../brain/high-postgres-cognee-transition.md`

## Dependencies (must-read)

- Base backend:
  - `../brain/high-postgres-pgvector-knowledge-store.md`
  - `../brain/high-postgres-cognee-transition.md`
- Unified Memory Architecture:
  - `./high-unified-memory-architecture.md`

## Semantic cache (Redis, multi-tenant)

**Goal**: reduce latency and cost for repetitive/near-duplicate queries while preserving correctness,
tenant isolation, and deterministic behavior.

This is an optional layer that sits in front of Postgres `hybrid_search(...)` and/or
`MemoryManager.compile_context(...)`.

### Multi-tenant cache key design (required)

All cache keys MUST include:
- `tenant_id` (and optionally `user_id` when caching per-user context)
- `backend` (vertex vs postgres)
- `index_version` / `corpus_version` (monotonic; bump on ingestion/deploy)
- normalized query hash + normalized filters

Recommended Redis key prefixes:
- `sc:retrieval:{tenant_id}:{index_version}:{hash}` → cached retrieval results
- `sc:context:{tenant_id}:{user_id}:{index_version}:{hash}` → cached compiled context blocks
- `sc:embed:{tenant_id}:{model}:{hash}` → cached query embeddings
- `sc:neg:{tenant_id}:{index_version}:{hash}` → negative cache (“no hits”) short TTL

### TTL guidance (defaults)

- Retrieval cache: 30s–5m
- Context cache (MemoryManager): 10s–60s
- Embedding cache: 5m–60m
- Negative cache: 10s–60s

### Cache value shapes (recommended)

- Retrieval cache value:
  - list of doc ids + scores + minimal citation metadata pointers
  - do NOT cache full doc content by default (size + privacy risk)
- Context cache value:
  - final prompt-ready context block string (bounded size)

### Retrieval variants supported

1) Postgres hybrid only (baseline)
2) Redis “result cache” + Postgres hybrid
3) Redis “context cache” + MemoryManager
4) Redis “semantic cache” (embedding-near match) + Postgres hybrid (advanced, opt-in)

Rollback:
- disable semantic cache flags

## Unified Memory rollout (5 layers)

**Goal**: enable agent behavior beyond RAG by adding episodic/entity/procedural memory layers and a
single orchestrator (`MemoryManager`).

Deliverables:
- `MemoryManager` interface (brain-side) used by cortex nodes
- Concrete stores (transport-side) with isolation and retention:
  - `episodic_events` (pgvector + recency weighting)
  - `user_facts` (upsert facts + confidence + provenance)
  - `tool_skills` (embedding-based tool retrieval)
  - Redis for LangGraph checkpointing (working memory)

Rollback:
- disable memory compilation and fall back to Base semantic retrieval + KG facts

