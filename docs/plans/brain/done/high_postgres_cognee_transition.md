# Transition Plan (BASE): Postgres + pgvector Retrieval + Cognee KG (no long-term memory)

## Purpose

This plan is the **execution bridge for the Base/OSS backend**:

- Postgres + pgvector **runtime retrieval** (hybrid search)
- Cognee-based **KG extraction** during ingestion, persisted into Postgres
- Runtime **KG facts** retrieval from Postgres
- Optional enrichment (taxonomy, NER, keyphrases) stored in `struct_data` / JSONB

It intentionally **excludes** Pro-only features:
- Unified Memory (episodic/entity/procedural layers)
- Redis semantic cache

Pro add-ons are covered in:
- `../pro/high-memory-cache-transition.md`

## Dependencies (must-read)

- `./high-postgres-pgvector-knowledge-store.md` (schema + hybrid_search + KG tables)

## Guiding principles (non-negotiable)

1. **Shared-brain separation**:
   - `contextunity.router` remains transport-agnostic and does not import from `apps/*`.
   - `apps/api` owns concrete Postgres pools, tenancy/RLS wiring, and session storage.
2. **Contracts stay stable**:
   - Do not change SSE event shapes or frontend citation schema.
3. **Security-by-design**:
   - all Postgres reads/writes scoped by `tenant_id/user_id` (and optionally `session_id`)
   - parameterized queries only (no string SQL)
4. **Incremental migration**:
   - feature-flagged cutovers (`RAG_BACKEND=postgres`, dual-read parity checks, etc.)
5. **Keep retrieval deterministic by default**:
   - reranking is optional; the baseline path must be debuggable and stable.

## Phased implementation plan (BASE)

### Phase 0 — Baseline + parity harness

**Goal**: compare Postgres retrieval vs current runtime without changing UI/API contract.

Deliverables:
- “dual read” mode (log-only parity) comparing:
  - top-K overlap
  - latency p50/p95
  - citation shape compatibility
- Caps and bounds everywhere (query length, candidate_k, payload sizes).

#### Implementation sketch (recommended)

**Key idea**: run *one* backend as the “response source” and optionally run the other backend in
parallel as “shadow” for parity metrics **without changing the returned SSE/events/citations**.

Suggested config flags:
- `RAG_BACKEND=postgres|vertex` (which backend actually serves the response)
- `RAG_DUAL_READ_ENABLED=true|false` (shadow query on/off)
- `RAG_DUAL_READ_SHADOW_BACKEND=postgres|vertex` (explicit shadow backend; usually the opposite of `RAG_BACKEND`)
- `RAG_DUAL_READ_SAMPLE_RATE=0.0..1.0` (default 0.01–0.1 in prod)
- `RAG_DUAL_READ_TIMEOUT_MS` (hard timeout for shadow path; e.g. 150–400ms)
- `RAG_DUAL_READ_LOG_PAYLOADS=false` (default false; log only hashes/ids, not text)

Runtime flow (per request):
1) Serve request using `RAG_BACKEND` → build `RetrievedDoc` + citations as usual.
2) If `RAG_DUAL_READ_ENABLED` and sampling passes:
   - fire a shadow retrieval to `RAG_DUAL_READ_SHADOW_BACKEND` with **stricter** bounds:
     - lower `candidate_k`
     - lower timeout
     - skip optional rerank
   - do **not** affect response; collect metrics only.

Metrics to log (no sensitive content):
- **overlap@k**: intersection of top-K doc identifiers (stable ids or content_hash) between backends
- **rank correlation** (optional): Spearman/Kendall on shared ids
- **citation completeness**:
  - missing required fields (url/title/source_type/page/timestamp) count
  - total citations count vs docs count
- **latency**:
  - primary backend latency
  - shadow backend latency
- **result shape invariants**:
  - doc count caps respected
  - payload sizes within bounds

Cost controls:
- sampling + hard timeout for shadow
- shadow runs retrieval-only (no generation)
- shadow uses cheaper model/embedding path if applicable (but keep schema-compatible ids)

Rollback:
- disable dual-read

---

### Phase 1 — Postgres Semantic Knowledge Store

**Goal**: Postgres + pgvector becomes the runtime retrieval backend.

Deliverables:
- Postgres schema:
  - `knowledge_nodes` with `embedding` and `search_vector` for hybrid retrieval
  - required indexes (HNSW, GIN tsvector, ltree scope when used)
- Ingestion load stage:
  - insert chunks into `knowledge_nodes` with dedupe (`content_hash`)
- Runtime retrieval:
  - `KnowledgeStoreInterface.hybrid_search(...)` backed by Postgres
  - citations stay identical to current contract

Rollback:
- `RAG_BACKEND=vertex` (while Vertex runtime path exists)

---

### Phase 2 — Cognee KG extraction + KG runtime retrieval (Postgres-backed)

**Goal**: move KG from local pickle files into Postgres tables and use it at runtime.

Deliverables:
- Ingestion stage:
  - Cognee extraction (local/hybrid) produces nodes/edges/aliases
  - persist into `knowledge_nodes`/`knowledge_edges`/`knowledge_aliases`
- Runtime graph retrieval:
  - entrypoint selection (concept vector search or alias lookup)
  - bounded traversal (1-hop / capped 2-hop)
  - allowlist relations via ontology `runtime_fact_labels`

Rollback:
- disable KG retrieval path (keep semantic retrieval)

---

### Phase 3 — Retrieval “enrichment layer” (taxonomy + NER + keyphrases)

**Goal**: improve retrieval quality and grounding without adding long-term memory.

What moves to ingestion (preferred):
- NER entities + keyphrases stored in `knowledge_nodes.struct_data` (JSONB)
- taxonomy canonicalization map persisted as aliases / or a dedicated table

What remains runtime (cheap + bounded):
- deterministic taxonomy concept injection into `retrieval_queries`
- optional keyphrase extraction on *user query* (only when needed; bounded)

How it helps Postgres retrieval:
- FTS (tsvector) benefits from keyphrases and domain terms
- JSONB filters can support entity-aware retrieval:
  - e.g. `struct_data->'ner_entities'` contains ORG X
- Graph entrypoints improve with canonicalization + aliases

Rollback:
- disable enrichment features via flags; fall back to pure hybrid_search

## Definition of Done

- [x] Runtime retrieval is Postgres-first for all sources
- [x] KG facts come from Postgres (no local pickle reads in runtime)
- [x] Contracts preserved (SSE, citations, UI types)
- [x] Migration reversible via flags
