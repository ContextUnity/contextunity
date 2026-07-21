# CellEdge Phase 5 handoff

Status: Phase 4 characterization complete; runtime replacement deferred to the
Phase 5 `cell-edges-api` vertical slice.

## Retained public/runtime surface

- Brain RPCs: `GraphSearch`, `CreateKGRelation`.
- Payloads: `GraphSearchPayload`, `CreateKGRelationPayload`.
- Internal graph DTOs: `GraphNode`, `GraphEdge`, bounded traversal projections.
- Storage protocol: `upsert_graph`, `graph_search`.
- Physical authority: tenant-scoped `cell_edges` plus canonical `cells`.
- Upgrade input: the idempotent `knowledge_nodes`/`knowledge_edges` rename in
  PostgreSQL and SQLite schema preflight remains migration-only evidence.

No Phase 4 `UpsertCellEdges` or `TraverseCellGraph` API exists. The retained
handlers live in `services/brain/src/contextunity/brain/service/handlers/cell_edges.py`
and are deliberately separate from canonical BrainCell search and writes.

## Current callers and data paths

- `CreateKGRelation` and `GraphSearch` remain SDK capabilities but have no
  accepted application caller in Phase 4.
- RAG graph loading writes `GraphNode`/`GraphEdge` through `upsert_graph`.
- Portable archive import/export preserves graph nodes and edges.
- SQLite and PostgreSQL parity suites exercise bounded traversal and edge
  persistence; existing rows must survive the Phase 5 migration.

## Security invariants for Phase 5

The replacement slice must ship atomically with a real caller and prove:

1. tenant identity comes from verified authority and rejects payload spoofing;
2. user/scope/visibility restrictions apply before nodes or edges are returned;
3. traversal has explicit entrypoints, relation allowlists, hop and result bounds;
4. missing or cross-tenant endpoints fail closed without partial edge writes;
5. SQLite and PostgreSQL return equivalent bounded projections under RLS;
6. portable restore and upgrade reconciliation preserve every retained edge;
7. old graph RPCs/DTOs are deleted only after structural zero-call and data
   reconciliation evidence passes.

## Phase 5 acceptance boundary

Phase 5 owns the golden caller, typed CellEdge API, migration/reconciliation,
rollback evidence, generated docs, security tests, and atomic deletion of the
retained graph surface. Execution Trace and UDB may carry stable CellEdge refs,
but neither is graph storage or migration authority.
