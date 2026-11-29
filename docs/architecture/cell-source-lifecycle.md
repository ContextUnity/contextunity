---
title: "Cell-source lifecycle"
doc_type: architecture
---

# Cell-source lifecycle

The Brain source aggregate is the only authority for source-managed Cells. A
producer submits a complete normalized revision through `IngestDocument`. The
Brain source-lifecycle path does not open files or URLs, run ingestion loaders
or plugins, or normalize source text. Brain runs embedding models through its
embedding service.

> [!IMPORTANT]
> - INV-CELL-SOURCE-OPEN-CONTRACT: Source revisions use open format-agnostic [`CellSourceRef`](../../packages/core/src/contextunity/core/cell_source.py) and [`CellSourceRecord`](../../packages/core/src/contextunity/core/cell_source.py) contracts scoped by [`CellSourceSubject`](../../packages/core/src/contextunity/core/cell_source.py); Brain never hardcodes adapter-specific presentation schemas or closed normalization-profile allowlists.

## Key symbols and inputs/outputs

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`CellSourceRef`](../../packages/core/src/contextunity/core/cell_source.py) | Logical source identity | `(kind, source_uri, source_key)` -> bounded canonical source ref |
| [`CellSourceRecord`](../../packages/core/src/contextunity/core/cell_source.py) | Format-agnostic manifest member | `(record_key, search_text, title/url/locator/anchor/page_*, optional raw_content_hash, separately validated payload)` -> one source manifest record |
| [`CellSourceSubject`](../../packages/core/src/contextunity/core/cell_source.py) | Token-bound owner subject | `(tenant_id, user_id)` -> token-bound command ownership on `IngestDocument` and exact owner filter on `QueryCells` |

## Typed axes

The contract keeps independent meanings independent:

- `source_family` is `documentation` when `CellSourceRef.kind` is
  `"documentation"`; it is `ingestion` for every other kind.
- `CellSourceRef.kind` is an optional open string. Core bounds a declared value
  to 1–128 characters and 128 UTF-8 bytes; Brain records non-documentation
  values as `ingestion_kind`.
- `producer_source_type` is derived from verified authority by Brain.
- `cell_kind` uses Brain's canonical tenant-owned Cell-kind projection.
- source identity includes tenant, optional user, scope path, source family,
  optional ingestion kind, and source key.
- transport is the Core SDK/gRPC `ContextUnit`; it is not taxonomy.

Core validates profile IDs as 1–128 characters beginning with an alphanumeric
and containing only alphanumerics, `.`, `_`, or `-`. Profile versions use numeric
`major.minor.patch` syntax with an optional alphanumeric, dot, or hyphen
prerelease suffix and a 5–64 character bound. Brain accepts declared profiles
that meet this Core contract as provenance and records their IDs and versions
with the source revision. Brain resolves trusted adapter evidence only for the
recognized `documentation-symbols` profile.

## Generic document records

Core exposes no adapter-specific documentation taxonomy. `CellSourceRecord`
contains `record_key` and `search_text`, optional `title`, `url`, `locator`,
`anchor`, `page_start`, `page_end`, and `raw_content_hash` fields, plus a
canonical JSON `payload`. Core validates the bounded fields, canonicalizes the
payload, and rejects undeclared fields. Brain materializes the record fields and
payload in source-managed Cell metadata.

## Revisions, CAS, and replay

`SourceLifecycleUseCase` validates the normalization profile, checks operation
replay, and applies size bounds before asking Brain storage to commit a new
revision. `compose_source_lifecycle_use_case` binds the configured graph and
purge policies at the service composition boundary.

Persistence has exactly three aggregate authority tables:

- `cell_sources` owns identity, state, and the current revision pointer;
- `cell_source_revisions` owns immutable command/result receipts;
- `cell_source_revision_cells` owns each exact ordered manifest.

Create requires a null expected revision. Replacement, logical deletion, purge,
and reactivation require exact head CAS. Reactivation additionally requires
`reactivate_deleted=true`; replacement and reactivation cannot widen persisted
scope or visibility. Equal operation ID and canonical command bytes replay the
stored result. Different bytes conflict. A transaction either advances the
aggregate and all Brain-owned dependents or changes nothing.

Logical delete appends a deleted revision with an empty current manifest. Purge
is separately authorized and leaves the bounded metadata tombstone that prevents
resurrection. `active`, `deleted`, and `purged` are states; `created`, `replaced`,
`reactivated`, `deleted`, and `purged` are outcomes.

## Shared currentness

A source-managed Cell is current only when its source is active, its revision is
the source head, and its identity/content exactly matches the current manifest.
SQLite and PostgreSQL implement the same storage predicate. Search, query, get,
traversal, embedding work, and CellEdge validation consume it and fail closed for
replaced, deleted, malformed, or purged provenance.

`BrainClient.query_cells` and `query_all_cells` accept an optional typed
`CellSourceSubject` selector to filter stored cells to an exact `(tenant_id, user_id)`
owner before pagination in both SQLite and PostgreSQL without weakening requester
visibility checks.

`UpsertCell` remains the non-source-managed mutation API. It cannot mutate a
manifest-owned Cell; callers must not fabricate a source identity for generic
memory or traces.

## Extension boundary

External consumer extensions (such as `contextunity-ext-kb`) own file and
document loaders, format plugins, normalization, and publication orchestration.
Brain accepts the resulting normalized source command, records declared profiles
as provenance, establishes canonical revision state, authorizes publication, and
persists the resulting cells.

Extensions may declare a new non-documentation `CellSourceRef.kind` without a
Brain registry change. Core bounds the open kind value, and Brain records it as
`ingestion_kind`; `kind="documentation"` selects the documentation family.
Extensions declare normalization profiles using Core's ID and version syntax.
Brain records each declaration as provenance and resolves trusted adapter
evidence only for `documentation-symbols`. A document adapter maps its data
into the generic record fields and JSON payload. Brain stores that payload
without an adapter-specific codec or compatibility decoder.
