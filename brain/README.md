# ContextBrain Plans

This directory contains plans for ContextBrain component - RAG and Knowledge Store services.

## ContextBrain Overview

**URL:** contextbrain.dev
**Role:** RAG engine and knowledge store

**Technical Stack (Actual):**
- Python, PostgreSQL with `pgvector` extension
- `ltree` for hierarchical taxonomy paths
- Cognee for Knowledge Graph extraction
- Direct DB access (no separate vector DB)

**Architecture:**
- `knowledge_nodes` - unified storage for Chunks and Concepts
- `knowledge_edges` - semantic relationships (GraphRAG)
- `catalog_taxonomy` - hierarchical classification with embeddings

## Plans to Create

### Ingestion & ETL
- **high-ingestion-pipelines.md** - Unified ETL for PDF, MD, Notion, etc.
- **high-graphrag-implementation.md** - Graph-enhanced RAG with NetworkX
- **mid-vector-db-selection.md** - LanceDB vs Qdrant comparison and recommendation

### Knowledge Management
- **high-knowledge-graph-extraction.md** - Automated KG extraction from documents
- **mid-spatial-indexing.md** - 3D coordinate calculation for VR visualization
- **high-entity-relationship-extraction.md** - NER and relation extraction

### Performance & Scaling
- **high-query-optimization.md** - Indexing strategies for large datasets
- **mid-lancadb-scaling.md** - LanceDB cluster configuration
- **pro-distributed-ingestion.md** - Parallel ingestion for large corpora

### Integration Points
- **high-contextrouter-integration.md** - How ContextBrain integrates with ContextRouter
- **mid-cognee-knowledge-graphs.md** - Cognee integration details
- **pro-hybrid-search-algorithms.md** - Vector + Keyword + Graph fusion

## Status

Currently requires detailed planning after ContextRouter migration is complete.

## Dependencies

- ContextRouter core infrastructure (Bisquit protocol, providers)
- Postgres with pgvector (or LanceDB/Qdrant) for storage
- Unstructured.io for ingestion
- NetworkX for graph operations