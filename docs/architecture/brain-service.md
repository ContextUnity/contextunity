---
title: "ContextBrain architecture"
doc_type: architecture
---

# ContextBrain architecture

ContextBrain is the tenant-scoped persistence, retrieval, graph, trace, and
memory service. Its public boundary is the Brain gRPC contract in
`packages/core/protos/brain.proto`; service code is under
`services/brain/src/contextunity/brain/`.

## Runtime layers

| Layer | Current location | Responsibility |
|---|---|---|
| server and interceptors | `service/server.py`, `service/interceptors.py` | gRPC lifecycle, token verification, request context |
| application service | `service/brain_service.py` | RPC dispatch and shared dependencies |
| handlers | `service/handlers/` | memory, knowledge, embedding, taxonomy, traces, blackboard, synapses, commerce, admin |
| stores | `storage/postgres/`, `storage/sqlite/` | production and local persistence with equivalent tenant semantics |
| transient analytics | `storage/duckdb_store.py` | bounded DuckDB matching/analytics paths |
| embedding providers | `service/embeddings/` | deterministic, ONNX, HTTP, and sentence-transformers adapters |
| configuration | `core/config/` | pure parse/validation followed by runtime endpoint resolution |

Production startup requires `POSTGRES_DSN`. Local CLI startup uses
`create_local_brain` with `SqliteBrainStore` and the configured
`CU_BRAIN_SQLITE_PATH` (default `~/.contextunity/brain_local.sqlite3`). Clients
never open that SQLite file; the Brain process owns storage and exposes gRPC.

> [!IMPORTANT]
> Invariant: Brain owns its persistence connection and durable record lifecycle;
> clients access Brain data through the authenticated service boundary.

## Text knowledge ingestion

`TextPlugin` loads `.txt` and `.md` files as knowledge sources. Its `transform`
method requires a taxonomy path, groups paragraphs near 1000 characters, and
creates one `ShadowRecord` per group. A long paragraph remains intact and can
exceed that target size. Each record carries enriched retrieval text plus
`struct_data` containing the source filename and a short description. Its
`_extract_taxonomy_terms` helper ranks matching `all_keywords` entries by
substring frequency, returning at most ten.

## RPC families

`packages/core/protos/brain.proto` is the exact method inventory. The implemented
families include:

- semantic and graph search, KG relation creation, and general upsert;
- memory query/write, typed cells, conversation history, and synapses;
- embedding capability, durable embedding jobs, and enrichment support;
- terminal Execution Trace, protected trace-artifact lifecycle, and admin observability;
- taxonomy, blackboard, commerce matching, and DuckDB matching.

Do not document an RPC by an old helper name. Verify it in `brain.proto`, then
verify the handler and store call path.

### Engram source grants and consolidation

Brain owns source grants, the active publisher for each Tenant audience,
canonical engrams, and operation receipts. `SetTenantEngramAuthority`,
`GrantEngramSource`, and `RevokeEngramSourceGrant` require both `brain:write`
and `admin:write`, a verified project binding, and the exact tenant. Grant
changes use compare-and-swap revisions and pin current source revisions;
replaced or revoked sources cannot enter a new selection.

`SelectEngramSources` returns bounded current sources for an exact Project or
Tenant audience and a half-open UTC window. Tenant selection also pins the
current publisher authority revision. `CheckEngramSourceEligibility` uses the
same signed audience and publisher checks, then returns only whether a current
grant remains usable; it does not return source metadata.
`RecordEngramOperationAttempt` and
`FinalizeEngramConsolidation` write the Brain-owned `engram_operations` row;
`GetEngramOperationReceipt` reads the same row. A selection with no usable
sources finishes as `no_change` without a canonical engram. A commit stores
the canonical engram and its terminal receipt in one transaction. Replay uses
the exact audience, operation identifier, and input digest, and rejects a
conflicting attempt.

Canonical Project and Tenant engrams have explicit typed owners. Existing User
engram reads retain their exact user scope and cannot return those service
owned records. The Router orchestrates selection and model generation; Brain
validates the selected evidence and remains the only persistence owner.

### Engram View reads

Brain provides four typed, unary Engram View RPCs: `GetEngramView`,
`FocusEngramView`, `ExpandEngramView`, and `GetEngramViewCells`. Their SDK
methods use strict payload models. Every call carries the exact parent pins
`engram_id`, `expected_revision`, `expected_source_hash`, and
`expected_content_hash`, plus a token-authorized narrowing `SearchScope`.
`FocusEngramView` accepts one bounded `line_id`; `ExpandEngramView` accepts one
declared closed evidence reference; `GetEngramViewCells` accepts one to 128
declared BrainCell identifiers.

Brain reauthorizes the canonical parent and validates every pin before it reads
the derived projection. `GetEngramView` returns a valid View only when all pins
match; an absent or stale projection is unavailable, not a degraded View.
`FocusEngramView`, `ExpandEngramView`, and `GetEngramViewCells` therefore do
not accept unpinned or open-ended selectors. View generation runs after the
canonical transaction as best effort. The projection and its status are derived
and disposable; neither changes canonical Markdown, Engram lifecycle, or
authorization.

`ExpandEngramView` materializes only a typed current canonical BrainCell source
or exact current CellEdge revision whose declared closed reference still
matches. `GetEngramViewCells` materializes only typed current BrainCell sources
for declared identifiers and rejects the entire request on any absent, foreign,
stale, or mismatched source. These operations do not decode View sections or
recreate canonical source content from the projection.
They retain the authorized project and exact or descendant `SearchScope` for
every canonical Cell and CellEdge read, rejecting tenant-visible source members
outside that scope.

Router performs a separately authorized canonical Engram read before using
Markdown as a fallback. It rechecks the canonical record after a missing or
rejected View and does not use fallback content when that recheck fails or the
record is no longer eligible.

## Memory-read bulkhead

Brain independently protects the canonical retrieval RPCs used by Router and
other clients: `SearchCells`, `QueryCells`, `QueryConversationHistory`, and
`QuerySynapses`. `read_bulkhead` is on by default and uses round-robin tenant
queues, global/per-tenant active limits, global/per-tenant queue limits, and one
server deadline covering both bulkhead acquisition and handler work. Saturation maps to
gRPC `RESOURCE_EXHAUSTED`; deadline expiry maps to `DEADLINE_EXCEEDED`.
Configuration replacement rebuilds the process-local scheduler. This service
boundary is not disabled when Router's optional client controls are gate-off.
Operators configure it with `CU_BRAIN_READ_BULKHEAD_ENABLED`,
`CU_BRAIN_READ_BULKHEAD_GLOBAL_LIMIT`,
`CU_BRAIN_READ_BULKHEAD_PER_TENANT_LIMIT`,
`CU_BRAIN_READ_BULKHEAD_DEADLINE_MS`, `CU_BRAIN_READ_BULKHEAD_MAX_QUEUE`, and
`CU_BRAIN_READ_BULKHEAD_PER_TENANT_QUEUE_LIMIT`.

## Canonical scope-path retrieval

`SearchCells` is the sole semantic/hybrid BrainCell search RPC. Core owns one
strict `SearchCellsRequest`, one universal `SearchScope`, tagged cell/summary
stream items, and the EOF-validated `SearchCellsResult`. `SearchScope` explicitly
selects `tenant`, `exact`, or `descendants`; only descendants carries a bounded
`max_depth`. Every caller handles the terminal `applied` or `gate_off` summary.
There is no cells-only decoder, capability marker, versioned alias, or fallback.

Brain validates the request and token-selected tenant before composing one
`SearchCellsAuthority`. Its private authorizer resolves the Core scope into an
`AuthorizedSearchScope` before the uniform gate, bulkhead, embedder, or storage.
SQLite and Postgres apply equivalent tenant, visibility, source, metadata, exact,
and descendant predicates. Validation and authorization remain transport
failures; gate-off is the only non-applied successful summary and contains no
cells.

The Brain-owned `search_cells.enabled` gate defaults to `true`. Emergency
`false` applies uniformly to all modes after authorization and before dependency
I/O. `search_cells.max_descendant_depth` defaults to `8` and may narrow, but never
clamp or widen, Core's hard maximum of `64`. Environment overrides are
`CU_BRAIN_SEARCH_CELLS_ENABLED` and
`CU_BRAIN_SEARCH_CELLS_MAX_DESCENDANT_DEPTH`.

Tenant identity comes only from the verified token. `_doc` retrieval additionally
requires `docs:read` and the documentation source type. `_test` is readable only
when the verified token explicitly includes that tenant; production graph tokens
do not receive it. Policy rejection is not reported to UDB; queue, deadline and
Brain-unavailable failures retain the existing infrastructure recovery path.

## Storage and isolation

`PostgresBrainStore` is the production store and applies transaction-scoped tenant
context and RLS when enabled. `SqliteBrainStore` is the local parity store and
applies tenant filters in service/store logic. `BRAIN_SCHEMA` selects the Postgres schema; the server
ensures the current schema at startup, including enabled commerce structures.

The embedding dimension is a contract: the canonical PostgreSQL migration fixes
the vector dimension at 768, and the configured provider dimension must agree.
The default provider profile is defined in `core/config/providers.py`; operators
should inspect effective configuration for the selected model names.

`0001_brain_v1_canonical` is the only Alembic root and installs the complete
Brain schema and RLS catalog, including Engram and operation-receipt tables,
into a clean schema. It rejects historical revision IDs and an empty ledger
paired with existing target-schema objects before Brain DDL. An exact canonical
revision is accepted only when the installed catalog still matches the startup
validation artifact. Existing databases need an explicit backup/rebuild or a
separately authorized data-migration path; this migration does not stamp or
delete existing Brain data.

Documentation access is a special `_doc` policy. It requires documentation
scopes and documentation record kinds; visibility/lifecycle metadata is not an
independent authorization system.

## Configuration authority

`BrainConfig` and its environment mappings live in `core/config/`. Important
production inputs include `POSTGRES_DSN`, pool and RLS settings, `PGVECTOR_DIM`,
embedding provider/model/dimension settings, `BRAIN_SCHEMA`,
`CU_BRAIN_SEARCH_CELLS_ENABLED`,
`CU_BRAIN_SEARCH_CELLS_MAX_DESCENDANT_DEPTH`, and service identity.
`CU_BRAIN_SQLITE_PATH` is a local-store setting, not a production substitute for
Postgres.

`engram_view.enabled` / `BRAIN_ENGRAM_VIEW_ENABLED` defaults to `false`. If
YAML and its environment counterpart are both set, they must be equal; Brain
rejects startup on a conflict before normal configuration precedence applies.
Engram View evidence is typed JSON; obsolete derived rows fail closed and later
permitted curation may replace them.

Configuration parsing performs no Redis or mesh I/O. Runtime startup resolves
endpoints once and installs the resolved singleton.

## Development

```bash
contextbrain serve
cd packages/core && ./compile_protos.sh
uv run pytest services/brain/tests
```

SDK clients are under `packages/core/src/contextunity/core/sdk/clients/brain/`.
Contract changes require protobuf regeneration, adapter updates, production
caller coverage, store parity tests, and authentication/tenant reject tests.
