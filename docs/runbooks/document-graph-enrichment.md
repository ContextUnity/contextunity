# Document graph enrichment operations

This runbook is for Brain operators diagnosing the private CU-489 document
graph path. It supplies no public graph API, manual publisher, or recovery
writer. The architecture contract is
[document graph enrichment](../architecture/document-graph-enrichment.md).

## Expected behavior

With `CU_BRAIN_GRAPH_ENRICHMENT_ENABLED=false` (the default), accepted source
revisions create no graph job, extraction does not run, and publication is
unavailable. With the gate enabled, only accepted, non-replayed source
ingestion creates a durable job for its exact immutable revision. The Brain
server or local Brain runner sweeps configured tenants, then publishes a full
deterministic graph or none.

Private readers return only a current graph or `GraphUnavailable`. Treat an
unavailable result as a fail-closed outcome, not evidence that a source or
previous graph exists. Never attempt to expose a stale batch after source
replacement, deletion, purge, failed currentness check, authorization failure,

## Diagnostics

1. Confirm the loaded C0 values are valid and that the intended configured
   tenant is in `BrainConfig.tenants`. The only graph environment variables are
   listed in the architecture document; `extractor_id` is fixed and has no
   environment override.
2. Confirm the source lifecycle accepted the exact revision. Replayed source
   operations intentionally do not enqueue another graph job.
3. Inspect the private job's semantic identity: tenant, source, source revision,
   fixed extractor, snapshot digest, and semantic digest must agree. A repeated
   semantic input reuses its receipt; an operation ID with divergent identity is
   `BRAIN_GRAPH_ENRICHMENT_OPERATION_CONFLICT`.
4. Inspect state and fence together. `claimed` and `publishing` require claimant,
   positive lease epoch, and unexpired lease. A lease loss is a fence outcome,
   not a reason to publish through it.
5. For a current read failure, inspect source state, exact current revision,
   source owner, scope/visibility, derived provenance, graph head, and the
   application tenant/user RLS context as one invariant. Do not use a wildcard,
   system, admin, or missing user context as substitute evidence.

The durable failure vocabulary is:

| Code | Safe interpretation |
|---|---|
| `BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED` | The exact immutable snapshot did not validate. |
| `BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED` | The deterministic output exceeded a bound or violated the fixed extractor contract. |
| `BRAIN_GRAPH_ENRICHMENT_LEASE_LOST` | A worker lost its lease fence; it must stop. |
| `BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT` | The source head or active state changed before publication. |
| `BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED` | The batch differs from the canonical snapshot output. |
| `BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED` | Source-owner, scope, visibility, endpoint, or evidence authority did not validate. |
| `BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED` | The private publication composition could not complete. |
| `BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED` | The closed retry budget is exhausted. |

`BRAIN_GRAPH_UNAVAILABLE` is the single non-oracular result for disabled
publication or private reader denial/unavailability. It never permits a
fallback read or write.

## Safe failure response

1. Preserve the source receipt, job semantic identity, job state/fence, and
   first error code.
2. Leave the graph unavailable. Do not alter job state, head, derived Cells,
   CellEdges, or source lifecycle rows directly.
3. Correct the source/configuration/deployment cause through its owning path.
   A later accepted revision may produce a new fenced job; it does not justify
   replaying or copying an old graph.
4. If retry is exhausted, investigate offline. Increasing retries beyond the
   C0 bound, extending an expired lease, or manually publishing is unsupported.
5. For PostgreSQL authorization issues, reproduce with the application role and
   exact concrete tenant/user context. Administrative success is not RLS parity.

Migration `0034_document_graph_strict_fail_closed` is terminal. Do not attempt
to downgrade it or recreate removed stale/model/provider/policy/token delivery
surfaces. Keep the service fail-closed and resolve migration failures before
resuming normal operation.

## Focused validation

Run from the repository root. These are validation commands, not runtime
operational controls:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/brain/tests/unit/test_document_graph_publication.py -q --tb=line

UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/brain/tests/unit/test_graph_enrichment_runner.py -q --tb=line

UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/brain/tests/test_config_env_contract.py -q --tb=line
```

For a release gate that requires live PostgreSQL/RLS evidence, use the
repository-owned `CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push` procedure. Do not
substitute a skipped local result for that gate.
