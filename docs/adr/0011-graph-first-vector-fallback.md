# ADR-0011: Graph-First, Vector-Fallback

## Status
Accepted

## Context
Vector search (e.g., pgvector) is often treated as a silver bullet for retrieval. However, it struggles with precise entity relationships, spatial boundaries, and explicit access controls, leading to irrelevant or out-of-scope results.

## Decision
**Graph-First, Vector-Fallback**. Vector search is a fallback mechanism, not the default retrieval path.

## Alternatives considered
* Pure vector-based semantic search for all retrieval. (Rejected: inaccurate for structured queries, harder to enforce strict tenant and graph boundaries).

## Consequences
* Retrieval must prefer spatial, graph (CellEdges), engram, structured, and keyword filters before invoking pgvector.
* Vector search is used to bridge semantic gaps only after structured boundaries have narrowed the search space.

## Non-goals
* Removing vector search entirely (it remains a powerful tool for unstructured semantic matching within a bounded subgraph).
