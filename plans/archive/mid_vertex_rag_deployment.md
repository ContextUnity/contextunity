---
title: Vertex AI RAG Deployment (optional backend)
status: active
scope: core
---

## Goal

Provide a clear, production-safe deployment path for ContextRouter using **Vertex-based RAG** as the
optional backend, without requiring Postgres+pgvector or advanced memory layers.

## Target

- Runtime retrieval uses existing Vertex integration.
- Minimal Redis usage limited to hot state / LangGraph checkpointing (optional).
- No Postgres dependency for semantic memory / KG / episodic memory.
- API/SSE contracts preserved.

## Deployment outline

### 1) Configuration

- Provide Vertex credentials / project / location via core config.
- Configure default models via `[models]` and `[models.rag.*]` (intent, generation, suggestions, no_results).

### 2) Ingestion

- Produce ingestion artifacts and deploy to Vertex Search (current pipeline).
- Verify citations fields required by UI are present (url/title/page/timestamp/source_type).

### 3) Runtime

- Enable Vertex backend (`RAG_BACKEND=vertex` or equivalent).
- Set conservative bounds (query length, max docs, timeouts).

### 4) Observability

- Log retrieval latency, result counts, and citations counts (without leaking sensitive content).

## Rollback

- Keep configuration-only rollback (disable optional caches, revert model keys).

## Notes

Pro-only add-ons (memory layers + semantic cache) are tracked here:
- `../pro/high-pro-postgres-memory-suite.md`

