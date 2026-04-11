# ContextBrain: Knowledge Architecture & Implementation

## Overview

ContextBrain serves as the central **Knowledge Store** and **Ingestion Engine** for the ContextUnity ecosystem. It has transitioned from a simple wrapper around Vertex AI to a sovereign, Postgres-based Knowledge Graph and Vector Store.

## 1. Storage Architecture

**Primary Store:** PostgreSQL (with `pgvector` and `ltree` extensions).

### Schema Components
1.  **Knowledge Nodes (`knowledge_nodes`)**:
    *   Unified storage for both **Chunks** (text segments) and **Concepts** (entities).
    *   `embedding`: Vector representation (768d).
    *   `taxonomy_path`: Hierarchical classification (ltree).
    *   `search_vector`: TSVector for hybrid keyword search.
    *   `struct_data`: JSONB for metadata (NER results, arbitrary attributes).

2.  **Knowledge Edges (`knowledge_edges`)**:
    *   Semantic relationships between nodes (e.g., `product:123 --[USES]--> tech:gore-tex`).
    *   Supports the "Graph" in GraphRAG.

3.  **Aliases (`knowledge_aliases`)**:
    *   Alternative names for concepts (synonyms) to improve recall.

4.  **Gardener Pending (`gardener_pending`)**:
    *   DEPRECATED/MIGRATING. Logic is moving to `DealerProduct.enrichment` in Commerce/Worker, but Brain may retain a generic "human verification queue" table if needed. *(Current checks show `gardener_pending` migration exists, but Commerce plans use internal field via Gardener agent).*

## 2. Ingestion Pipeline (`src/cu/brain/ingestion`)

Ingestion has moved from Router to Brain. It follows a staged ETL approach:

1.  **Load**: Read from sources (Files, Web, DB).
2.  **Transform**: Clean and chunk text.
3.  **Embed**: Generate vectors.
4.  **Graph Extraction (Cognee)**:
    *   Uses **Cognee** to extract entities and relationships from unstructured text.
    *   Populates `knowledge_edges` and `knowledge_nodes`.
5.  **Persist**: Write to Postgres.

## 3. Cognee Integration

**Status:** Integrated into Ingestion pipeline.
**Usage:**
*   Extracts Knowledge Graph from unstructured documents.
*   Enables "GraphRAG" - retrieving answers by traversing relationships, not just vector similarity.

## 4. Migration Status

*   [x] **Schema**: Postgres tables created (`0001_postgres_knowledge_store.py`).
*   [x] **Ingestion Code**: Moved to `contextunity.brain`.
*   [x] **Vector Search**: `pgvector` enabled and indexed.
*   [ ] **API Layer**: gRPC services for Router/Worker to access data (partially prototyped).

## 5. Next Steps

1.  **Finalize gRPC Contracts**: Ensure `brain.proto` covers all Router retrieval needs (hybrid search, graph traversal).
2.  **Cognee Tuning**: Optimize extraction for Commerce domain (Product descriptions).
3.  **Unified Auth**: Enforce `ContextToken` ACLs on all gRPC endpoints.
