---
title: "Document graph enrichment operations"
doc_type: guide
---

# Document graph enrichment operations

This runbook is for Brain operators diagnosing the private document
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

Disabled execution is the only `skipped` outcome. It never permits a fallback
read or write.

## Safe failure response

1. Preserve the source receipt, job semantic identity, job state/fence, and
   first error code.
2. Do not alter job state, head, derived Cells, CellEdges, or source lifecycle
   rows directly.
3. Correct the source/configuration/deployment cause through its owning path.
   A later accepted revision may produce a new fenced job; it does not justify
   replaying or copying an old graph.
4. If retry is exhausted, investigate offline. Increasing retries beyond the
   C0 bound, extending an expired lease, or manually publishing is unsupported.
The document-graph schema is fail-closed. Resolve schema initialization
failures through the owning deployment path before resuming normal operation;
do not repair graph job or publication rows directly.

## Focused validation

Run from the repository root. These are validation commands, not runtime
operational controls:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/brain/tests/test_document_graph_publication.py -q --tb=line

UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/brain/tests/test_graph_enrichment_runner.py -q --tb=line

UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/brain/tests/test_config_env_contract.py -q --tb=line
```

For a release gate that requires live PostgreSQL/RLS evidence, use the named
Brain live gate in [`TESTS.md`](../../TESTS.md). Do not substitute a skipped
local result for that gate.
