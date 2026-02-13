# Postgres + pgvector Knowledge Store Migration (All Sources) + Cognee KG (No Vertex Runtime)

## Problem

Today, RAG retrieval is still wired to **Vertex AI Search** for vector retrieval, and ingestion still deploys exports to Vertex. We want:

- **Migrating RAG retrieval completely off Vertex AI Search** onto **Postgres + pgvector** for **all source types**: `video`, `book`, `qa`, `web`, `knowledge`.
- **Cognee-based knowledge graph extraction during ingestion**, persisting KG into Postgres (nodes/edges), and doing **runtime KG retrieval from Postgres**.
- **Ditching Vertex AI dependencies/usage in runtime retrieval paths** (no `discoveryengine_v1`, no Vertex Search client, no datastore IDs in runtime).

Constraints:
- Preserve existing API contracts and frontend types; **do not change SSE event shapes**.
- Keep contextrouter project-agnostic.
- Prefer **plain Postgres + pgvector** (no graph DB extensions) unless strongly justified.

Out of scope (by design):
- **Session persistence DB migration** (sessions/messages) lives in `apps/api` and is tracked separately in `PLAN/03-sql-session-persistence.md`.

## Security-by-Design Invariants (MANDATORY)

- **Tenant isolation is enforceable**: every record is scoped by `tenant_id/user_id` (or equivalent) and enforced at query time; prefer **Postgres RLS** where viable.
- **No string-built SQL**: all queries are parameterized; prefer a typed query layer / repository boundary.
- **Least privilege DB roles**: separate roles for runtime read, runtime write (if any), ingestion write, and migrations.
- **Row/field redaction**: never return raw internal metadata to the UI; expose only the UI citation schema.
- **Input/output bounds**: cap query length, embedding size, result set sizes, and payload sizes to prevent resource exhaustion.
- **Secrets and credentials**: require TLS for DB connections; do not store credentials in repo/config. Enterprise secret/KMS posture is defined in `security/high-enterprise-security-controls.md`.

## 1) Current-state inventory (exact wiring)

### Runtime retrieval (Vertex AI Search)

- **Retrieval orchestrator**: `src/contextrouter/modules/retrieval/rag/pipeline.py` (`RetrievalPipeline`)
  - Calls `BaseRetrievalPipeline` to execute provider + connector retrieval.
  - Provider selection is controlled by `RagRetrievalSettings.providers/provider` (`src/contextrouter/modules/retrieval/rag/settings.py`).
- **Retrieval step entrypoint (cortex)**: `src/contextrouter/cortex/steps/rag_retrieval/retrieve.py`
  - Runs `RagPipeline().execute(state)` and returns `retrieved_docs`, `citations`, `graph_facts`.
- **Vertex provider boundary**:
  - `src/contextrouter/modules/providers/storage/vertex_search.py` (Vertex Search)
  - `src/contextrouter/modules/providers/storage/vertex_grounding.py` (grounding path; optional)

### Ingestion deployment (Vertex AI Search import)

- **Stage 6 deploy**: `src/contextrouter/modules/ingestion/rag/stages/deploy.py` (+ CLI wrapper `src/contextrouter/cli/ingest/deploy.py`)
  - Uses modular upload providers to upload and index.
- **Default upload provider**: `src/contextrouter/modules/ingestion/rag/upload_providers/gcloud.py`
  - Uploads JSONL to GCS and triggers Vertex AI Search import (`discoveryengine_v1.DocumentServiceClient.import_documents`).
- **Vertex import JSONL format export**: `src/contextrouter/modules/ingestion/rag/stages/export.py`
  - Produces Vertex-shaped JSONL (`struct_data` is canonical ingestion payload; stored as JSONB in Postgres later).

### Vertex integration surface

- Runtime and ingestion currently depend on Google Cloud SDKs via:
  - providers (`modules/providers/storage/vertex_*.py`)
  - upload provider (`modules/ingestion/rag/upload_providers/gcloud.py`)

### Runtime graph access (local file, not DB)

- `src/contextrouter/cortex/services/graph.py`
  - Loads `knowledge_graph.pickle`, `taxonomy.json`, `ontology.json` from disk.
  - Emits “graph facts” filtered by `ontology.relations.runtime_fact_labels` (when present).

## Goals

- **Runtime**:
  - Replace `VertexRetriever`/`retriever.py` usage with **Postgres + pgvector**.
  - Replace web retrieval (CSE) with retrieval from **ingested web pages** stored in Postgres (`source_type="web"`).
  - Keep reranking optional; default to deterministic ranking.
  - Preserve `RetrievedDoc` and citation mapping behavior (no frontend/API changes).
  - Move KG runtime retrieval off local pickle to **Postgres KG tables**.
- **Ingestion**:
  - Keep upstream stages (preprocess/taxonomy/shadow) as-is initially.
  - Add Cognee KG extraction stage and Postgres load stage.
  - Replace Vertex deploy with Postgres load.

## Related plans

- Base execution sequencing (recommended order + rollback points):
  - `./high-postgres-cognee-transition.md`
- Pro add-ons (Unified Memory + semantic cache):
  - `../pro/high-pro-postgres-memory-suite.md`

## 2) Target architecture diagram (mermaid)

```mermaid
flowchart LR
  subgraph Ingestion["Ingestion (contextrouter)"]
    A[Raw inputs\nsource/<type>/...] --> B[preprocess\n-> clean_text/<type>.jsonl]
    B --> C[taxonomy + ontology\n-> taxonomy.json + ontology.json]
    B --> D[shadow\n-> shadow/<type>.jsonl]
    B --> E[cognee_kg_extract\n-> knowledge_nodes.jsonl + knowledge_edges.jsonl]
    D --> F[embed_docs\n(doc chunks embeddings)]
    E --> G[embed_knowledge_nodes\n(optional embeddings)]
    F --> H[load_postgres_docs]
    G --> I[load_postgres_kg]
    C --> I
  end

  subgraph Postgres["Postgres + pgvector + ltree"]
    P1[(knowledge_nodes)]
    P2[(knowledge_edges)]
    P3[(knowledge_aliases)]
  end

  H --> P1
  I --> P2

  subgraph Runtime["Runtime Retrieval (contextrouter cortex)"]
    R1[normalize query] --> R2[embed query]
    R2 --> R3[pgvector search\n+ filters by source_type]
    R3 --> R4[deterministic rank\n(LLM rerank optional)]
    R4 --> R5[build citations\n(existing contract)]
    R2 --> R6[KG retrieval\n(1-hop / capped 2-hop)]
    R6 --> R7[graph facts\nfiltered by runtime_fact_labels]
    R5 --> R8[prompt assembly\n+ generation]
    R7 --> R8
  end

  P1 --> R3
  P2 --> R6
```

## 3) Postgres schema proposal (taxonomy + ontology)

### Extensions

Postgres is the **single source of truth** for both:
- Vector retrieval (pgvector)
- Hierarchical taxonomy scoping (ltree)
- Ontology relationships (plain relational edges)

Required extensions:

- `CREATE EXTENSION IF NOT EXISTS vector;` (embeddings)
- `CREATE EXTENSION IF NOT EXISTS ltree;` (taxonomy paths)

Optional extensions (only if justified by real query needs):
- `pg_trgm` (fast fuzzy keyword matching)

### Core tables: taxonomy + ontology on one graph

We model knowledge as nodes + edges:

- **Taxonomy**: encoded as `knowledge_nodes.taxonomy_path ltree` (hierarchy).
- **Ontology**: encoded as `knowledge_edges(relation, weight)` (semantic graph).

This keeps the schema “plain Postgres”, but enables Graph RAG behaviors.

### Taxonomy (ltree) modeling

Map hierarchical document structure into an `ltree` path:

- **Rule**: each label is a lowercase slug (letters/digits/underscore), concatenated with dots.
- **Examples**:
  - Document root: `think_grow_rich`
  - Chapter: `think_grow_rich.chapter_03`
  - Subtopic: `think_grow_rich.chapter_03.faith`
  - Paragraph/chunk: `think_grow_rich.chapter_03.faith.p_0012`

This enables “search only within Chapter 3”:

- Descendants of scope (recommended): `taxonomy_path <@ $scope::ltree`

### Ontology (graph) modeling

Edges store semantic relations between nodes:

- `requires_action`
- `relates_to`
- `supports`
- `contradicts`

Notes:
- Relation set must remain **project-agnostic** in code; treat these as *example relations* and keep the relation allowlist/config host-owned.
- Runtime “fact emission” is filtered by `ontology.json` allowlist (`runtime_fact_labels`) as already done today.

### SQL DDL (deliverable)

Below is a proposed baseline schema. Adjust `vector(768)` to match the selected embedding model dimension.

```sql
-- Extensions
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS ltree;

-- Nodes: both content chunks and abstract concepts live here.
-- node_kind allows one unified table while keeping query filters explicit.
CREATE TABLE IF NOT EXISTS knowledge_nodes (
    id              TEXT PRIMARY KEY,
    node_kind       TEXT NOT NULL CHECK (node_kind IN ('chunk', 'concept')),

    -- Content payload (for chunk nodes)
    source_type     TEXT NULL CHECK (source_type IN ('video','book','qa','web','knowledge')),
    source_id       TEXT NULL,
    title           TEXT NULL,
    content         TEXT NOT NULL,
    struct_data     JSONB NOT NULL DEFAULT '{}'::jsonb,

    -- Ingestion deduplication (stage 1)
    -- Store a stable hash of canonicalized content (e.g., SHA-256 hex).
    -- Ingestion uses INSERT ... ON CONFLICT DO NOTHING.
    content_hash    TEXT NULL,

    -- Taxonomy: hierarchical scope (ltree)
    taxonomy_path   LTREE NULL,

    -- Full-text search for hybrid retrieval (keywords/IDs/names)
    -- Use 'simple' or per-language config; keep it configurable.
-- Note: Postgres doesn't provide BM25 natively; default ranking uses ts_rank_cd/tsquery.
-- If true BM25 becomes necessary later, evaluate an extension (keep optional; avoid coupling).
    search_vector   TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', content)) STORED,

    -- Embeddings
    embedding       VECTOR(768) NULL,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Fast taxonomy scope filtering
CREATE INDEX IF NOT EXISTS knowledge_nodes_taxonomy_path_gist
  ON knowledge_nodes USING GIST (taxonomy_path);

-- Fast vector search (choose ONE index strategy; hnsw is a good default)
CREATE INDEX IF NOT EXISTS knowledge_nodes_embedding_hnsw
  ON knowledge_nodes USING hnsw (embedding vector_cosine_ops);

-- Full-text index for hybrid keyword search
CREATE INDEX IF NOT EXISTS knowledge_nodes_search_vector_gin
  ON knowledge_nodes USING GIN (search_vector);

-- Operational filters
CREATE INDEX IF NOT EXISTS knowledge_nodes_source_type_idx ON knowledge_nodes (source_type);
CREATE INDEX IF NOT EXISTS knowledge_nodes_source_id_idx   ON knowledge_nodes (source_id);
CREATE INDEX IF NOT EXISTS knowledge_nodes_node_kind_idx   ON knowledge_nodes (node_kind);

-- Metadata queries (use sparingly; prefer derived columns for hot paths)
CREATE INDEX IF NOT EXISTS knowledge_nodes_struct_data_gin
  ON knowledge_nodes USING GIN (struct_data);

-- Unique ingestion dedupe index (chunks only); allow null hashes for concept nodes.
-- NOTE: If you can have identical content across different source_types but still want de-dupe,
-- include source_type in the unique key: (node_kind, source_type, content_hash).
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_nodes_chunk_content_hash_uq
  ON knowledge_nodes (node_kind, content_hash)
  WHERE node_kind = 'chunk' AND content_hash IS NOT NULL;

-- Ontology edges (semantic graph)
CREATE TABLE IF NOT EXISTS knowledge_edges (
    source_id   TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    target_id   TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    relation    TEXT NOT NULL,
    weight      DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    PRIMARY KEY (source_id, target_id, relation)
);

CREATE INDEX IF NOT EXISTS knowledge_edges_source_idx   ON knowledge_edges (source_id);
CREATE INDEX IF NOT EXISTS knowledge_edges_target_idx   ON knowledge_edges (target_id);
CREATE INDEX IF NOT EXISTS knowledge_edges_relation_idx ON knowledge_edges (relation);

-- Aliases for robust concept matching (optional but recommended)
CREATE TABLE IF NOT EXISTS knowledge_aliases (
    alias       TEXT PRIMARY KEY,
    node_id     TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    source      TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS knowledge_aliases_node_id_idx ON knowledge_aliases (node_id);
```

## 4) Code abstractions (Python/Pydantic) + hybrid_search

### Pydantic models (deliverable)

```python
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Optional

from pydantic import BaseModel, Field


class TaxonomyPath(BaseModel):
    """A hierarchical taxonomy scope encoded as an ltree-compatible string."""

    path: str = Field(..., description="ltree path, e.g. think_grow_rich.chapter_03.faith")


class GraphNode(BaseModel):
    id: str
    content: str
    embedding: Optional[List[float]] = None
    node_kind: str = "concept"  # 'chunk' | 'concept'
    source_type: Optional[str] = None  # video/book/qa/web/knowledge for chunks
    source_id: Optional[str] = None
    taxonomy_path: Optional[str] = None  # ltree string
    metadata: dict = {}


class GraphEdge(BaseModel):
    source_id: str
    target_id: str
    relation: str  # e.g., supports/contradicts/requires_action/relates_to
    weight: float = 1.0
    metadata: dict = {}


class SearchResult(BaseModel):
    node: GraphNode
    score: float
    connected_nodes: List[GraphNode] = []


class KnowledgeStoreInterface(ABC):
    @abstractmethod
    async def upsert_graph(self, nodes: List[GraphNode], edges: List[GraphEdge]) -> None:
        """Store nodes+edges transactionally."""
        raise NotImplementedError

    @abstractmethod
    async def hybrid_search(
        self,
        *,
        query_text: str,
        query_vec: List[float],
        candidate_k: int = 50,
        limit: int = 8,
        scope: Optional[TaxonomyPath] = None,
        source_types: Optional[List[str]] = None,
        graph_depth: int = 2,
        allowed_relations: Optional[List[str]] = None,
    ) -> List[SearchResult]:
        """
        Combine:
        - vector similarity (pgvector)
        - taxonomy scoping (ltree)
        - full-text keyword search (tsvector) for hybrid retrieval
        - graph traversal (ontology neighbors) for context enrichment (single SQL round-trip)
        """
        raise NotImplementedError
```

### hybrid_search pseudocode (deliverable)

```text
inputs:
  query_text
  query_vec
  scope: optional ltree string (e.g. "think_grow_rich.chapter_03" )
  source_types: optional list
  allowed_relations: typically from ontology.runtime_fact_labels
  candidate_k: raw candidates to fetch for rerank (e.g., 50)
  limit: final K for prompt (e.g., 5-8)

step 1: hybrid candidate fetch (vector + keyword) with optional ltree scope + source_type filter
  - goal: fetch ~candidate_k chunk nodes with good recall

  SQL (sketch):
    WITH scoped AS (
      SELECT n.*
      FROM knowledge_nodes n
      WHERE n.node_kind = 'chunk'
        AND n.embedding IS NOT NULL
        AND ($2::ltree IS NULL OR n.taxonomy_path <@ $2::ltree)
        AND ($3::text[] IS NULL OR n.source_type = ANY($3::text[]))
    ),
    vector_hits AS (
      SELECT id,
             1 - (embedding <=> $1::vector) AS vector_score,
             0.0::double precision          AS text_score
      FROM scoped
      ORDER BY embedding <=> $1::vector
      LIMIT $4
    ),
    text_hits AS (
      SELECT id,
             0.0::double precision                                AS vector_score,
             ts_rank_cd(search_vector, websearch_to_tsquery('simple', $5)) AS text_score
      FROM scoped
      WHERE search_vector @@ websearch_to_tsquery('simple', $5)
      ORDER BY text_score DESC
      LIMIT $4
    ),
    merged AS (
      SELECT id,
             max(vector_score) AS vector_score,
             max(text_score)   AS text_score
      FROM (
        SELECT * FROM vector_hits
        UNION ALL
        SELECT * FROM text_hits
      ) u
      GROUP BY id
    )
    SELECT n.*,
           m.vector_score,
           m.text_score
    FROM merged m
    JOIN knowledge_nodes n ON n.id = m.id
    ORDER BY (0.8 * m.vector_score + 0.2 * m.text_score) DESC
    LIMIT $4;

step 2: KG neighbor enrichment via single SQL round-trip (RECURSIVE CTE)
  - goal: avoid Python depth loops / N+1 queries

  SQL (sketch; starting from concept entrypoints derived from query or top chunks):
    WITH RECURSIVE walk AS (
      SELECT e.source_id, e.target_id, e.relation, 1 AS depth
      FROM knowledge_edges e
      WHERE e.source_id = ANY($entrypoints)
        AND ($allowed_relations::text[] IS NULL OR e.relation = ANY($allowed_relations))
      UNION ALL
      SELECT e.source_id, e.target_id, e.relation, w.depth + 1
      FROM walk w
      JOIN knowledge_edges e ON e.source_id = w.target_id
      WHERE w.depth < $max_depth
        AND ($allowed_relations::text[] IS NULL OR e.relation = ANY($allowed_relations))
    )
    SELECT
      w.*,
      ns.content AS source_content,
      nt.content AS target_content
    FROM walk w
    JOIN knowledge_nodes ns ON ns.id = w.source_id
    JOIN knowledge_nodes nt ON nt.id = w.target_id;

step 3: retrieval diversification (MMR) in Python
  - goal: avoid 5 near-duplicate chunks
  - MMR selects items balancing relevance and novelty:
      score = lambda * sim(query, doc) - (1-lambda) * max_sim(doc, selected)

step 4: rerank (cross-encoder) then trim to final K
  - goal: use a cross-encoder (Cohere / FlashRank / other) to rerank ~candidate_k to top 5-8
  - default: off behind flag; deterministic fallback keeps hybrid score ordering

step 5: citations shaping (preserve existing contract)
  - convert rows -> RetrievedDoc shape -> build_citations(...)

Python pseudo-code (Retrieve → MMR → Cross-Encoder Rerank):

```python
async def retrieve_for_prompt(
    *,
    store: KnowledgeStoreInterface,
    embedder: Embedder,
    query_text: str,
    scope: TaxonomyPath | None,
    source_types: list[str] | None,
    allowed_relations: list[str] | None,
    candidate_k: int,
    final_k: int,
    mmr_enabled: bool,
    mmr_lambda: float,
    reranker: CrossEncoderReranker | None,  # None when disabled
) -> tuple[list[RetrievedDoc], list[str]]:
    q_vec = await embedder.embed_query(query_text)

    # 1) DB recall: hybrid (pgvector + tsvector) + ltree scope
    candidates: list[SearchResult] = await store.hybrid_search(
        query_text=query_text,
        query_vec=q_vec,
        candidate_k=candidate_k,
        limit=candidate_k,
        scope=scope,
        source_types=source_types,
        graph_depth=2,
        allowed_relations=allowed_relations,
    )

    # 2) Diversify (avoid duplicates)
    if mmr_enabled:
        candidates = mmr_select(
            query_vec=q_vec,
            candidates=candidates,
            k=candidate_k,
            lambda_mult=mmr_lambda,
        )

    # 3) Cross-encoder rerank (optional, higher latency/cost)
    if reranker:
        candidates = await reranker.rerank(query_text=query_text, candidates=candidates)

    # 4) Trim for prompt + map to existing citation contract
    top = candidates[:final_k]
    retrieved_docs = [to_retrieved_doc(x.node) for x in top]  # keep existing shape
    citations = build_citations(retrieved_docs)

    # KG facts can be derived from the same hybrid_search SQL response (recursive CTE rows),
    # then filtered by runtime_fact_labels and formatted.
    graph_facts = build_graph_facts_from_neighbors(top, allowed_relations=allowed_relations)
    return retrieved_docs, graph_facts
```
```

## 5) Retrieval algorithm (runtime)

### Query normalization

<!-- Removed duplicate section heading (kept the updated section above). -->

### pgvector retrieval (topK)

1. Embed query → `q_vec` (dimension = `PGVECTOR_DIM`)
2. Retrieve topK from Postgres:
   - filter by `source_type` when running per-type mode
   - apply taxonomy scope via ltree:
     - `taxonomy_path <@ $scope::ltree`
   - hybrid keyword search via `search_vector @@ websearch_to_tsquery(...)` when enabled
   - optional metadata filters (jsonb) when needed
3. Score:
   - use pgvector distance (`cosine distance` recommended)
   - convert to similarity score for consistent downstream (e.g., `score = 1 - distance`)

### Reranking

Production-grade pipeline (recommended):

- **Candidate fetch** (DB):
  - pull ~`candidate_k` candidates using **hybrid search** (vector + tsvector), with ltree scope if provided
- **Stage 2 retrieval de-duplication (MMR)**:
  - diversify candidates to avoid redundant chunks
  - operates in Python using embeddings (or lightweight similarity proxy)
- **Reranking step (cross-encoder)**:
  - rerank the diversified candidates using a cross-encoder (e.g., Cohere / FlashRank)
  - trim to `limit` (5–8) for prompt context

Defaults:
- MMR: **on** (cheap, deterministic)
- Cross-encoder rerank: **off by default**, enabled via config flag (cost/latency tradeoff)

### Citations mapping (preserve contract)

- We must keep `build_citations(...)` inputs compatible:
  - return `RetrievedDoc` objects with `content` and `metadata`/`struct_data` fields shaped like current Vertex-derived docs (snake_case keys preserved).
- Source types must match existing citation logic.
- `struct_data` should be sourced from `knowledge_nodes.struct_data` (derived from ShadowRecord `struct_data`).

### KG facts retrieval (1-hop + capped 2-hop)

Inputs:
- taxonomy concepts from state (`state.taxonomy_concepts`) and/or KG vector entrypoints
- `ontology.relations.runtime_fact_labels` allowlist (already present in `ontology.json`)

Algorithm (plain SQL, production-grade):

- **Step A (entrypoints)**:
  - if concept-node embeddings exist: vector-search `knowledge_nodes` where `node_kind='concept'` by `q_vec`, take top `KG_ENTRYPOINTS_TOPK`
  - else: alias lookup / exact-ish match on `knowledge_aliases` and node `content` normalization
- **Step B (neighbors, single round-trip)**:
  - fetch 1-hop/2-hop neighbors using a **PostgreSQL RECURSIVE CTE** (avoid Python depth loops / N+1 queries)
  - apply hard caps (`KG_MAX_HOPS`, `KG_EDGES_PER_NODE`, `KG_MAX_FACTS`) in SQL
- **Step C (filter)**:
  - restrict relations to `runtime_fact_labels` (from ontology)
- **Output**:
  - compact “Fact: X REL Y” strings, deduped, capped

## 6) Step-by-step code change plan (minimal diffs)

Principle: introduce Postgres backend behind an interface, keep existing shapes, then remove Vertex runtime code once parity is verified.

### Base implementation (what’s missing today)

1) **Implement Postgres retrieval provider** (currently a stub):
   - `src/contextrouter/modules/providers/storage/postgres.py` (`PostgresProvider.read/write`)
   - Ensure it returns envelopes/docs compatible with existing citation mapping (`RetrievedDoc` + `struct_data`).

2) **Add Postgres upload provider for ingestion deploy** (currently only `gcloud` exists):
   - Add `src/contextrouter/modules/ingestion/rag/upload_providers/postgres.py` implementing `UploadProvider`
   - Register in `src/contextrouter/modules/ingestion/rag/upload_providers/__init__.py`
   - Extend ingestion config (`RagIngestionConfig.upload`) to support `provider="postgres"` + connection details.

3) **Provider selection knobs** (so switching backend is config-only):
   - Extend `src/contextrouter/modules/retrieval/rag/settings.py` to allow env override for `provider`
     (e.g. `RAG_PROVIDER=postgres|vertex`), and default to `postgres` once cutover completes.

### Modify runtime retrieval to use Postgres

- `src/contextrouter/modules/retrieval/rag/pipeline.py`:
  - Switch `RagRetrievalSettings.providers/provider` to include `postgres`.
  - Keep citation building behavior unchanged.
- `src/contextrouter/cortex/services/graph.py`:
  - Add an optional DB-backed path (Postgres KG) to replace local pickle reads.
  - Keep current local-file path as fallback during migration.

### Feature-flag / remove Vertex runtime paths

- Gate Vertex usage behind config:
  - Keep `vertex` provider available for dual-read/parity during migration.
  - After cutover, Vertex providers and upload provider can be removed or kept as optional backend.

### Adjust ingestion (Postgres load + Cognee KG)

Deliverables (aligned to current ingestion wiring):
  - Add Cognee KG extraction stage outputting `knowledge_nodes/knowledge_edges` artifacts (or load directly).
  - Add Postgres load stage/provider (as upload provider or a dedicated stage) to persist:
    - chunks → `knowledge_nodes`
    - KG nodes/edges/aliases → `knowledge_nodes`/`knowledge_edges`/`knowledge_aliases`
  - **Dedup at ingestion**:
    - compute `content_hash` for chunk nodes
    - insert with `ON CONFLICT (node_kind, content_hash) DO NOTHING`
  - **DB schema migration step**:
    - add/verify `content_hash` + unique index for chunk dedupe
    - add/verify `search_vector` + GIN index for hybrid keyword search
    - build/verify `hnsw` index (or ivfflat) for embeddings and run `ANALYZE`
  - Wire into existing CLI `contextrouter ingest deploy` by adding the `postgres` upload provider.

## 7) Configuration recommendations

Environment variables (suggested):

- **Core**
  - `RAG_PROVIDER=postgres` (or `vertex` during migration only; see `RagRetrievalSettings.provider`)
  - `POSTGRES_DSN=postgresql+psycopg://...` (driver chosen by implementation; keep config-owned)
  - `PGVECTOR_DIM=768` (or model-specific)
- **Retrieval**
  - `RAG_CANDIDATE_K=50` (raw candidates from DB hybrid search)
  - `RAG_FINAL_K=8` (after MMR + rerank)
  - `RAG_ENABLE_FTS=true` (enable keyword/tsvector branch)
  - `RAG_HYBRID_VECTOR_WEIGHT=0.8`
  - `RAG_HYBRID_TEXT_WEIGHT=0.2`
  - `RAG_MMR_ENABLED=true`
  - `RAG_MMR_LAMBDA=0.65`
  - `RAG_CROSS_ENCODER_RERANK_ENABLED=false`
  - `RAG_SOURCE_TYPE_CAPS='{"video":5,"book":5,"qa":5,"web":3,"knowledge":5}'` (or keep existing config fields)
- **KG**
  - `KG_ENABLED=true`
  - `KG_ENTRYPOINTS_TOPK=5`
  - `KG_EDGES_PER_NODE=8`
  - `KG_MAX_HOPS=2`
  - `KG_MAX_FACTS=40`
- **Migration toggles**
  - `RAG_DUAL_READ=false` (optional: run both backends and compare, but return one)
  - `RAG_LOG_PARITY=true` (log doc-id overlap, latency, etc.)

Rollback strategy:
- Switch `RAG_BACKEND=vertex` (while Vertex ingestion/deploy still exists).

## 8) Testing plan

- Unit
  - `PostgresKnowledgeStore.vector_search(...)` returns deterministic ordering for fixed embeddings.
  - Hybrid search: keyword-only query hits via `search_vector` even when embeddings are weak.
  - Ingestion dedupe: identical `content_hash` does not create duplicate rows.
  - Graph traversal SQL: recursive CTE returns same neighbors as a reference traversal (small fixture).
  - Citation shaping: retrieved docs map to `build_citations(...)` without schema changes.
  - KG retrieval: recursive CTE respects `max_depth` and allowed relations (`runtime_fact_labels`).
- Integration (local Postgres)
  - Spin up Postgres with pgvector in tests.
  - Load a small fixture:
    - ~10 chunks across all 5 source types
    - a tiny KG with 10 nodes / 15 edges and a small runtime_fact_labels allowlist
  - Assert end-to-end retrieval output shape matches current expectations.

## 9) Cutover plan

1. **Backfill**
   - Load Postgres from existing ingestion artifacts (`shadow/<type>.jsonl`), embedding chunks and inserting into `knowledge_nodes` (`node_kind='chunk'`).
   - Run Cognee KG extraction on the same corpus and insert KG tables.
2. **Parity validation**
   - In staging, run a query set and compare:
     - overlap of top results (doc IDs)
     - citation counts by type
     - latency (p50/p95)
   - Keep SSE/output unchanged; only compare retrieval internals.
3. **Switch runtime**
   - Set `RAG_BACKEND=postgres` in production.
4. **Decommission Vertex**
   - Remove ingestion deploy stage and Vertex configs after stable period.
   - Delete `integrations/vertex/*` and `retriever.py` once no longer referenced.

## Definition of Done

- [x] Runtime retrieval uses Postgres+pgvector for **video/book/qa/web/knowledge** with stable citation output.
- [x] KG extraction uses Cognee in ingestion, KG stored in Postgres, runtime facts retrieved from Postgres.
- [x] No runtime dependency on Vertex AI Search (Discovery Engine client removed from runtime paths).
- [x] Tests cover pgvector retrieval + citation shaping + KG facts retrieval.
