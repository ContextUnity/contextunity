# Pro Plan: Unified Memory (5 layers) + Redis Semantic Cache (on top of Postgres baseline)

## Purpose

This Pro plan packages the “advanced memory” capabilities **on top of** the Base/OSS backend:

- Unified 5-layer memory system (Semantic/Episodic/Entity/Procedural/Working)
- Semantic cache (Redis multi-tenant) to reduce latency/cost for retrieval and context compilation

## Canonical implementation plans (Core)

The detailed architecture and step-by-step migration is maintained in the Core plans:

- Base backend (Postgres+pgvector retrieval + Cognee KG):
  - `../archive/high_postgres_pgvector_knowledge_store.md`
- Unified Memory Architecture (5 layers):
  - `./high_unified_memory_architecture.md`
- Execution sequencing (Pro rollout):
  - `../archive/high_memory_cache_transition.md`

## Packaging guidance

Recommended tier split:
- **Base / OSS**: Postgres+pgvector runtime retrieval + Cognee KG (no long-term memory layers)
- **Pro**: enable Unified Memory layers + Redis semantic cache via flags

## Definition of Done

- Pro distribution documents the flags and requirements for enabling memory layers + cache.
- Core contracts remain stable (SSE event shapes, citation schema).

