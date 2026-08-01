# CellEdge Phase 5 handoff

Status: Phase 5 `cell-edges-api` implementation closure is pending one
non-degraded terminal review. This document records the canonical v1 cutover,
not a compatibility contract.

## Retained public/runtime surface

- Public CellEdge RPCs are `CreateCellEdges`, `ReviseCellEdges`, and
  `TraverseCellGraph`; legacy graph RPCs and payloads are removed.
- Physical authority is tenant-scoped logical `cell_edges` heads,
  `cell_edge_revisions`, canonical `cells`, and the command ledger.
- Generic graph DTO/storage compatibility is removed. No Portable Archive,
  alternate writer, staged archive generation, restore host, or archive CLI
  remains in the Phase 5 runtime.
- The idempotent `knowledge_nodes`/`knowledge_edges` rename in PostgreSQL and
  SQLite schema preflight remains migration-only evidence.

The canonical handler lives in
`services/brain/src/contextunity/brain/service/handlers/cell_edges.py` and is
separate from BrainCell search, Synapses, and document ingestion.

## Universal envelope and BrainCell identity

- All three CellEdge RPCs use the platform-wide `ContextUnit` request and
  response envelope. `ContextUnit.payload` contains exactly
  `{format_version, canonical_payload_bytes}` for
  `contextunity.celledge/v1`; `canonical_payload_bytes` is tagged canonical
  RFC 4648 base64. `CellEdgeEnvelope`, alternate payloads, fallback decoders,
  and compatibility bridges do not exist.
- `contextunity.core.braincell_identity` is the sole BrainCell content-hash
  policy owner. Documentation hashes exact content bytes; synthesis requires a
  producer-owned `fact_key`; other sources use source-owned identity; a
  missing source type resolves to content-bound manual identity.
- Caller-supplied `source_type`, synthesis `fact_key`, and `content_hash` are
  assertions. Brain resolves producer authority, recomputes the canonical hash,
  and rejects a mismatch before storage I/O. SQLite, PostgreSQL, and every live
  ingestion producer use the same Core policy.

## Current callers and data paths

- Router, CLI, and Forge call authorized topology traversal through the Core
  Brain SDK. External CellEdge curation remains deferred; the canonical Core
  SDK/gRPC create and revise contracts are not exposed as CLI or MCP writers.
- There is no source-to-CellEdge producer in this slice. The former RAG path is
  deleted rather than renamed; a future producer needs its own approved,
  authority-bound private invocation contract and named production caller.
- There is no archive export/import/restore production path. The deleted
  prototype had no production caller and coupled a partial Brain record union
  to CellEdge staging. A future whole-Brain portability product is deferred to
  [`H-platform-brain-portable-archive.md`](../../../planner/plans/backlog/deferred/H-platform-brain-portable-archive.md)
  and must start with a fresh owner, complete domain-disposition registry, and
  newly reviewed format.
- A one-time final SQLite-to-PostgreSQL Brain move is a separate Phase 10 task:
  [`brain-sqlite-postgresql-migration.md`](../../../planner/roadmap/phase-10/tasks/brain-sqlite-postgresql-migration.md).
  It is an offline one-way database migration, not an archive contract.
- SQLite and PostgreSQL parity suites exercise bounded traversal and edge
  persistence. Every legacy CellEdge row must be reconciled: only deterministic
  UUID endpoint/closed-relation mappings survive runtime storage; unresolved
  rows go solely to the bounded offline migration artifact.

## Security invariants for Phase 5

The replacement slice must ship atomically and prove:

1. tenant identity comes from verified authority and rejects payload spoofing;
2. user/scope/visibility restrictions apply before nodes or edges are returned;
3. traversal has explicit entrypoints, relation allowlists, hop and result bounds;
4. missing or cross-tenant endpoints fail closed without partial edge writes;
5. SQLite and PostgreSQL return equivalent bounded projections under RLS;
6. create/revise preserve immutable revision history and commit-time expected-head
   compare-and-swap semantics;
7. upgrade reconciliation accounts for every retained row and leaves zero invalid
   runtime residual;
8. old graph RPCs/DTOs and the Portable prototype are absent from runtime,
   schema, CLI, tests, and generated documentation.

## Phase 5 acceptance boundary

Phase 5 mutation acceptance is the canonical Brain SDK/gRPC boundary followed by
real create and revise mutations on SQLite and live PostgreSQL. No archive path
is used to manufacture mutation reachability. Phase 5 also owns the typed
CellEdge API, migration/reconciliation, rollback evidence, generated docs,
security tests, and atomic deletion of the retained graph surface. Downstream
provenance may carry only exact immutable
`CellEdgeRevisionRef(edge_id, revision_id, content_hash)` values, never a bare
logical edge ref. Execution Trace and UDB are not graph storage or migration
authority.
