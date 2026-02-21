---
title: "Knowledge Store (pgvector & KG)"
description: "How ContextBrain manages hybrid vector retrieval and Knowledge Graph entity extraction via PostgreSQL."
---

Historically, ContextUnity's RAG architecture relied on external managed vector databases (e.g., Google Cloud Vertex AI Search). With the introduction of the Unified Architecture, ContextBrain acts as the definitive single source of truth, natively embedding vector retrieval alongside a structured Knowledge Graph in **PostgreSQL**.

The Knowledge Store serves two main components:
1. **Semantic Search** using `pgvector`.
2. **Knowledge Graph Engine** extracting ontology mappings during ingestion.

## 1. Database Schema

The core foundation relies on two primary entities in Postgres utilizing the `vector` (for embeddings) and `ltree` (for taxonomic boundaries) extensions:

### `knowledge_nodes`
Stores distinct pieces of information. Nodes can be distinct entities (`node_kind = 'concept'`) or distinct pieces of unstructured text (`node_kind = 'chunk'`).
- `embedding vector(768)` computes Euclidean or Cosine distances.
- `taxonomy_path ltree` restricts vector searches rigidly within a specific hierarchy (e.g., `*.*.camping.tents`).

### `knowledge_edges`
Maps relationships across `knowledge_nodes` directly via standard SQL associations.
- Stores relationship semantics via the `relation` string (e.g., `supports`, `contradicts`, `requires_action`).

## 2. Ingestion & Cognee Pipeline

ContextBrain doesn't perform real-time extraction at the query phase. Entities are extracted *asynchronously* during document ingestion.

When an unclassified document is submitted to the Router RAG subsystem, the pipeline utilizes **Cognee** (or comparable Knowledge Extraction paradigms) to evaluate the chunks against a static JSON `ontology.json`.

```
Document → Brain Pipeline → LLM Extraction Engine → knowledge_nodes + knowledge_edges
```

This enforces strict separation: extraction is slow and comprehensive during ingestion, while runtime operation is near-instantaneous.

## 3. Hybrid Retrieval Mechanism

During runtime (e.g. an agent requesting `query_knowledge_graph` or `search`), ContextBrain resolves the request using a **Hybrid Candidate Fetch**.

Instead of solely relying on vector similarity, the query evaluates a weighted combination of semantic meaning (`pgvector` distance score) and precise Keyword matching (`ts_rank_cd`), merging them dynamically:

`ORDER BY (0.8 * vector_score + 0.2 * text_score) DESC`

### Graph Facts
If the retrieved chunks (`knowledge_nodes`) possess edges linking them to extracted conceptual records (`knowledge_edges`), ContextBrain automatically appends these defined "Graph Facts" onto the extracted chunks context. This empowers LLM reasoning steps with pre-calculated inferential associations previously discovered during the background ingestion phase without burning inference tokens searching blindly.
