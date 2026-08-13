# Revision-bound document graph enrichment

CU-489 is a Brain-private, revision-bound `document_graph/v1` derived-graph
slice. It owns no public RPC, Core contract, SDK surface, generic Cell reader,
or graph writer. The source lifecycle remains the authority for source identity,
revision, currentness, deletion, and purge.

## Ownership and flow

Only an enabled, non-replayed accepted result from
`SourceLifecycleUseCase.ingest` enqueues work. The enqueue is bound to an exact
accepted-revision projection formed in the source write transaction; it is not
a mutable source-head lookup. The worker later obtains the same revision through
`read_immutable_source_revision` before extraction and publication.

```text
accepted current source revision
  -> C0 enabled gate -> durable semantic job
  -> immutable snapshot -> local document_graph/v1 extraction
  -> lease-fenced Brain server/local runner
  -> one outer transaction: derived Cells + canonical CellEdges + head + job
  -> private current-or-unavailable read
```

The Brain server and local service host the bounded runner. Worker, Router, and
Forge do not enqueue, extract, publish, or write document graphs. The extractor
does no network, provider, LLM, filesystem, generic-retrieval, model-profile,
or token work.

## Immutable deterministic v1

The closed `SnapshotMember/v1` member contains ordinal, record key, content and
SHA-256 content hash, manifest Cell ID, nullable title and reference fields,
scope path, and source visibility. All keys are present; missing presentation
or reference values are `null`. Members are persisted in contiguous ordinal
order; record keys are unique; an anchor requires a locator. Snapshot fields and
members are canonical UTF-8 JSON with sorted keys, and `snapshot_digest` is the
SHA-256 of those bytes.

`document_graph/v1` has no selection policy. Each member becomes a node whose
key is `r:` plus SHA-256 of its UTF-8 record key and whose Cell ID is UUIDv5
from the source revision and node key. Adjacent ordinal members alone create
directed `RELATED_TO` edges. Their command IDs are UUIDv5 from the source
revision and adjacent node keys; every edge has one `brain_cell` manifest-Cell
evidence reference and `not_required` review. One member produces no edge;
empty snapshots reject.

Nodes and edges have canonical sorted order. The batch carries canonical byte
length and SHA-256 digest, both strictly recomputed. Unknown fields, changed
identity, non-adjacent topology, invalid provenance, and output over a C0 bound
reject rather than truncate.

## C0 configuration

`GraphEnrichmentConfig` is frozen and rejects unknown fields. It is the sole
feature gate for graph enqueue, extraction, and publication; it defaults off.
`CellEdgesConfig.enabled` remains independent and controls only ordinary public
CellEdge operations.

| Setting | Default and accepted range | Environment variable |
|---|---|---|
| `enabled` | `false` | `CU_BRAIN_GRAPH_ENRICHMENT_ENABLED` |
| `extractor_id` | fixed `document_graph/v1` | no override |
| `max_nodes` | `256`, 1..256 | `CU_BRAIN_GRAPH_ENRICHMENT_MAX_NODES` |
| `max_edges` | `1024`, 1..1024 | `CU_BRAIN_GRAPH_ENRICHMENT_MAX_EDGES` |
| `max_batch_bytes` | `1048576`, 1..1048576 | `CU_BRAIN_GRAPH_ENRICHMENT_MAX_BATCH_BYTES` |
| `lease_ttl_seconds` | `300`, 1..300 | `CU_BRAIN_GRAPH_ENRICHMENT_LEASE_TTL_SECONDS` |
| `max_concurrency` | `4`, 1..4 | `CU_BRAIN_GRAPH_ENRICHMENT_MAX_CONCURRENCY` |
| `retry_limit` | `3`, 0..3 | `CU_BRAIN_GRAPH_ENRICHMENT_RETRY_LIMIT` |

The runner sweeps only the configured `BrainConfig.tenants` list and claims no
more than `max_concurrency` jobs in one pass. Invalid values fail config load;
there is no C1 tenant override or caller-selected policy.

## Durable state and publication

Semantic identity is canonical UTF-8 JSON over `tenant_id`, `source_id`,
`source_revision_id`, `extractor_id`, and `snapshot_digest`, followed by
SHA-256. The unique semantic key is `(tenant_id, source_id,
source_revision_id, extractor_id, snapshot_digest)`. A repeated matching
operation returns the prior job reference; the same `(tenant_id, operation_id)`
with different semantic input rejects with an operation conflict.

States are `queued`, `claimed`, `publishing`, `published`, `skipped`, and
`failed`. A claimant carries ID, epoch, expiry, attempt count, retry limit, and
closed error code. Claims, renewals, transitions, and publication require the
exact state, claimant, epoch, and unexpired lease. Expired claimed or publishing
work is reaped to queued with an incremented attempt, or to failed when the
retry limit is exhausted. Terminal work never resumes.

`DocumentGraphStoragePort.publish_fenced_in_transaction` owns the one outer
SQLite or PostgreSQL transaction. It rechecks the active source head and lease,
then composes only source-lifecycle derived-Cell persistence and
`CellEdgeUseCase.create_in_transaction_for_document_graph`. The latter accepts
only resolver-derived source-owner authority, the locked snapshot, a validated
v1 batch, and the caller-supplied transaction. It is not a public or general
bypass. Job state, batch/head, derived Cells, and CellEdges commit together;
any rejection or exception rolls all of them back.

## Private reads and lifecycle

`CurrentDocumentGraphReader.read(tenant_id, user_id, source_id)` is a private
Brain interface. Callers require a concrete authenticated user. A user-visible
source produces private derived Cells readable only by its exact owner. A
tenant-visible source produces tenant derived Cells readable by a same-tenant
user; both retain the source owner. SQLite applies this predicate in its store;
PostgreSQL applies tenant/user connection context and RLS plus the source-head
predicate.

All denied, unavailable, missing, non-current, deleted, purged,
scope/visibility/provenance-invalid, or RLS-failed reads return `GraphUnavailable`.
They do not disclose existence and never serve a prior graph. Source replacement,
logical delete, and purge therefore make an old graph unavailable; no stale
projection is a CU-489 behavior.

CU-489 deliberately provides no production consumer for this private reader.
The first authenticated consumer is deferred to the named BrainEngram / Graph-First
successor. This slice proves the storage boundary and its current-or-unavailable
behavior only; it adds no public read API, SDK, Router, Worker, or Forge path.

## Explicit exclusions

CU-489 forbids `serve-last-good`, stale result types or flags, refresh policy,
model/profile/provider/token or policy-digest fields, direct graph SQL, and an
alternate Cell or CellEdge writer. It adds no public SDK/RPC, generic retrieval,
or worker/router/forge graph path.

Migrations `0032_graph_enrichment_jobs` and `0033_graph_enrichment_batches`
are historical inputs. `0034_document_graph_strict_fail_closed` is terminal: it
removes rejected legacy model and policy fields, installs strict state, lease,
error, and semantic-identity constraints, and refuses downgrade because removed
delivery semantics cannot be safely reconstructed.

Runtime authority: `services/brain/src/contextunity/brain/graph_enrichment/`,
`services/brain/src/contextunity/brain/storage/protocols/document_graph.py`,
and `services/brain/src/contextunity/brain/core/config/main.py`.
