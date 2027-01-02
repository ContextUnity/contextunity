---
title: "CellEdge Runtime Contract"
doc_type: architecture
---

# CellEdge Runtime Contract

Brain stores tenant-scoped CellEdge revisions and exposes bounded topology
traversal through its ContextUnit API.

## Retained public/runtime surface

- Public CellEdge RPCs are `CreateCellEdges`, `ReviseCellEdges`, and
  `TraverseCellGraph`; legacy graph RPCs and payloads are removed.
- Physical authority is tenant-scoped logical `cell_edges` heads,
  `cell_edge_revisions`, canonical `cells`, and the command ledger.
- Generic graph DTO/storage compatibility is removed. No Portable Archive,
  alternate writer, staged archive generation, restore host, or archive CLI
  remains in the Phase 5 runtime.

The canonical handler is [cell_edges.py](../../services/brain/src/contextunity/brain/service/handlers/cell_edges.py)
and is separate from BrainCell search, Synapses, and document ingestion.

## Universal envelope and BrainCell identity

- All three CellEdge RPCs use the platform-wide `ContextUnit` request and
  response envelope. `ContextUnit.payload` contains exactly
  `{format_version, canonical_payload_bytes}` for
  `contextunity.celledge/v1`; `canonical_payload_bytes` is tagged canonical RFC
  4648 base64.
- `contextunity.core.braincell_identity` is the sole BrainCell content-hash
  policy owner. Documentation hashes exact content bytes; synthesis requires a
  producer-owned `fact_key`; other sources use source-owned identity; a
  missing source type resolves to content-bound manual identity.
- Caller-supplied `source_type`, synthesis `fact_key`, and `content_hash` are
  assertions. Brain resolves producer authority, recomputes the canonical hash,
  and rejects a mismatch before storage I/O. SQLite, PostgreSQL, and every live
  ingestion producer use the same Core policy.

## Current callers and data paths

- Router and CLI call authorized topology traversal through the Core Brain SDK.
  `contextunity memory engrams edges create` and `edges revise` send operator
  batches through the same SDK to `CreateCellEdges` and `ReviseCellEdges`;
  `edges inspect` traverses. Brain handlers own tenant, permission, endpoint,
  and revision checks. No MCP tool writes CellEdges.
- The Brain API has no whole-Brain archive export, import, or restore operation.
- SQLite and PostgreSQL implement the same bounded traversal and revision
  contracts; migration reconciliation stays outside runtime mutation paths.

## Tenant and write invariants

> [!IMPORTANT]
> Invariant: CellEdge tenant identity comes from verified authority, and payload-supplied identity cannot widen it.
>
> Invariant: Scope and visibility checks run before nodes or edges are returned; traversal enforces explicit entrypoints, relation allowlists, hop limits, and result limits.
>
> Invariant: Missing or cross-tenant endpoints fail closed without partial writes; create and revise preserve immutable history and compare the expected head at commit.
>
> Invariant: SQLite and PostgreSQL return equivalent bounded projections, and downstream provenance carries an immutable `CellEdgeRevisionRef`.

Execution Trace and UniversalDebugBus are not CellEdge storage or migration
authority.
