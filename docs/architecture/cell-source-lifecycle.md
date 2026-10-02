---
title: "Cell-source lifecycle"
doc_type: architecture
---

# Cell-source lifecycle

The Brain source aggregate is the only authority for source-managed Cells. A
producer submits a complete normalized revision through `IngestDocument`; Brain
does not open files or URLs and does not run loaders, plugins, or models.

## Typed axes

The contract keeps independent meanings independent:

- `source_family` is `ingestion` or `document`.
- `ingestion_kind` is present only for ingestion sources and is one of
  `knowledge`, `book`, `qa`, `video`, or `web`.
- `producer_source_type` is derived from verified authority by Brain.
- `cell_kind` is the persisted Cell classification selected by the accepted
  normalization profile.
- source identity is either the ingestion identity union or the opaque
  `DocumentSourceRef.document_key`.
- transport is the Core SDK/gRPC `ContextUnit`; it is not taxonomy.

Brain accepts only the closed normalization registry. The five ingestion
profiles and `documentation-symbols@1.0.0` are versioned independently. Unknown
IDs, versions, or family/kind combinations fail before storage mutation.

## Generic document records

Core exposes no adapter-specific documentation taxonomy. Each complete document
record contains:

- a stable `record_key` and normalized `search_text`;
- `SourceRecordReference {label, locator, anchor?}` for generic citation;
- optional canonical tagged `adapter_detail` bytes.

Brain validates bounds and canonical base64 but never decodes adapter semantics.
An adapter may define a private envelope without changing Core or Brain.
Reference fields are materialized for current RAG reads; private detail remains
revision-manifest evidence and is not Cell metadata.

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

`UpsertCell` remains the non-source-managed mutation API. It cannot mutate a
manifest-owned Cell; callers must not fabricate a source identity for generic
memory or traces.

## Extension boundary

Add a new semantic ingestion kind by adding a versioned private normalization
profile and explicitly extending the closed Brain registry. Add a new document
adapter by defining its private envelope and mapping it to generic record fields.
Neither extension adds a Brain codec, an open metadata map, a compatibility
decoder, or another aggregate authority table.
