---
title: "PostgreSQL & pgvector"
description: "ContextBrain's primary vector knowledge store and graph database using PostgreSQL."
---

**ContextBrain** utilizes PostgreSQL with a suite of extensions (primarily `pgvector` and `ltree`) to act as the single source of truth for both traditional Relational data, RAG embeddings, and Hierarchical Taxonomies.

By moving RAG from external platforms (like Vertex AI) to a highly consolidated, self-hosted Postgres solution, ContextUnity achieves total multi-tenant isolation, rigorous RLS enforcement, and deep flexibility across structural + semantic queries.

## Core Schema Extensions

ContextBrain relies on specific extensions to merge different types of reasoning:

1. **`vector` (pgvector)**: Handles high-dimensional, dense embeddings for semantic search retrieval.
2. **`ltree` (Label Tree)**: Provides ultra-fast hierarchical filtering (e.g. querying a product category path `Electronic.Computers.Laptops`).
3. **`pg_trgm`**: Trigram matching for fast, fuzzy keyword/exact lookups.

---

## Database Schema Highlights

The Brain schema natively supports "Hybrid RAG", Graph Nodes (chunks, concepts, products), and Semantic Connections (edges).

### 1. `knowledge_nodes` (The Entities)
Every snippet of text, user profile, or product is a "Node".

```sql
CREATE TABLE knowledge_nodes (
    id              TEXT PRIMARY KEY,
    tenant_id       TEXT NOT NULL,
    node_kind       TEXT NOT NULL,       -- 'chunk', 'concept', 'product', 'user'
    name            TEXT NULL,

    -- Text contents
    content         TEXT NOT NULL,
    source_type     TEXT NULL,           -- 'web', 'pdf', 'csv', 'db'

    -- Embeddings (768 for fast local, 1536 for OpenAI)
    embedding       vector(768) NULL,

    -- Taxonomy: hierarchical scope 'Europe.Ukraine.Kyiv'
    taxonomy_path   LTREE NULL,          

    -- Derived keyword search
    fts_vector      TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', content)) STORED
);
```

### 2. `knowledge_edges` (The Ontology)
Defines semantic relationships between nodes (Knowledge Graph), replacing complex, external graph databases (like Neo4j) with simple, efficient relational edges.

```sql
CREATE TABLE knowledge_edges (
    source_id       TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    target_id       TEXT NOT NULL REFERENCES knowledge_nodes(id) ON DELETE CASCADE,
    relation        TEXT NOT NULL,       -- 'requires_action', 'relates_to', 'supports'
    weight          DOUBLE PRECISION DEFAULT 1.0,
    PRIMARY KEY (source_id, target_id, relation)
);
```

---

## Hybrid Search & Retrieval SQL

The core retrieval step (`BrainClient.search()`) performs a Hybrid Search that fetches the most relevant results using both Vector similarity (Cosine/Dot) and Full-Text match (BM25 or FTS), dynamically fused together.

1. **Candidate Fetch**:
   A primary CTE filters locally for the executing tenant (mandatory Row-Level Security rule):
   ```sql
   WITH scoped AS (
     SELECT n.* FROM knowledge_nodes n
     WHERE n.node_kind = 'chunk' AND n.embedding IS NOT NULL
   )
   ```

2. **Vector Sub-Query**:
   ```sql
   vector_ranks AS (
     SELECT id, 1.0 - (embedding <=> $1) AS vector_score
     FROM scoped
     ORDER BY embedding <=> $1 LIMIT $2
   )
   ```

3. **Combined Fusion**:
   The `vector_score` and `text_score` are weighted and ordered, bringing both broad concept matches and exact keywords to the top of the prompt.

## Multi-Tenant Security (Row-Level Security)

As formalized in the **Security-by-Design** principles, application logic validation is not enough. The `PostgresStoreBase.tenant_connection()` uses connection-scoped variables and Postgres RLS to physically isolate tenants.

```sql
-- Set the tenant ID upon connecting in code:
SET LOCAL app.current_tenant = 'tenant_a';

-- Applied policy:
CREATE POLICY tenant_isolation ON knowledge_nodes
    USING (tenant_id = current_setting('app.current_tenant', true))
    WITH CHECK (tenant_id = current_setting('app.current_tenant', true));
```
Any query without an active `app.current_tenant` parameter instantly errors out, preventing cross-tenant data leaks or accidental `SELECT *` extractions across accounts.
