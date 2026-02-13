# ContextRouter: Retrieval & Reasoning Architecture

## Overview

ContextRouter is the **Reasoning Engine** of the platform. It has shed its storage responsibilities (moved to Brain) to focus purely on:
1.  **Orchestration**: Managing complex agent flows (LangGraph).
2.  **Retrieval**: Executing RAG pipelines using data from Brain.
3.  **Tooling**: Exposing external capabilities (Search, Code, Commerce) to LLMs.

## 1. Runtime Retrieval (RAG)

Retrieval logic remains in Router but the *backend* is now Brain (Postgres).

### Pipeline
1.  **Query Analysis**: Decompose user query into sub-queries.
2.  **Retrieval (Hybrid)**:
    *   Call Brain gRPC `Search` endpoint.
    *   Brain executes `pgvector` (semantic) + `tsvector` (keyword) search.
    *   Router receives `RetrievedDoc` objects.
3.  **Graph Expansion (Optional)**:
    *   If query implies structural need ("How are X and Y related?"), Router calls Brain `GraphTraverse`.
    *   Retrieves neighbors via `knowledge_edges`.
4.  **Reranking**: Router applies optional cross-encoder reranking (if configured).
5.  **Synthesis**: LLM generates answer using retrieved context.

## 2. Agent Graph Architecture (`cortex`)

Router uses **LangGraph** to define agent behaviors.

### Core Graphs
*   **`brain.py`**: The main chat agent (Answer interactions).
*   **`gardener.py`**: Taxonomy & Enrichment agent (invoked by Worker).
*   **`matcher.py`**: Product matching agent (invoked by Commerce/Worker).

### Cortex Steps
*   Reusable atomic logic blocks (`cortex/steps/`) used by nodes in graphs.
*   Examples: `rag_retrieval`, `tool_execution`, `reflection`.

## 3. Tool System

Router exposes tools via MCP or direct python functions.
*   **Brain Tools**: wrappers around Brain gRPC (search, graph).
*   **Commerce Tools**: wrappers around Commerce DB/Service (product lookup, matching).
*   **Google Tools**: Search, etc.

## 4. Security & Auth

Router validates `ContextToken` on incoming requests and forwards the identity to downstream services (Brain/Commerce).
