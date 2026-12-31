---
id: R-105
title: Router-Mediated Knowledge Ingestion, Multi-Scope Search, and Citation Grounding Tools
doc_type: contract
status: planned
services:
- router
- core
- brain
release: '0.7'
depends_on:
- R-104
guidance:
  hitl: pro
owners:
- services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/
- services/router/src/contextunity/router/service/
- services/router/tests/
- tests/integration_inproc/
- docs/architecture/platform-boundary.md
- docs/specs/router/R-105-router-knowledge-ingestion-and-grounding-tools.md
invariants:
- 'INV-R105-ROUTER-MEDIATED-KNOWLEDGE: External projects ingest source revisions (`CellSourceCommand`), run multi-branch scoped cell search, and ground citations exclusively through manifest-declared Router platform tools (`platform:brain_ingest_document`, `platform:brain_get_cell`, `platform:brain_search`) without direct `BrainClient` gRPC access.'
- 'INV-R105-AUTHORITY-AND-IDEMPOTENCY-PRESERVED: Router forwards caller tenant, project binding, and attenuated Brain scopes fail-closed on every knowledge tool call; `platform:brain_ingest_document` preserves Brain `operation_id + cell_source_command_hash` idempotency and exact readback receipts without widening authority.'
---

# R-105: Router-Mediated Knowledge Ingestion, Multi-Scope Search, and Citation Grounding Tools

## Outcome and Purpose

Close the missing Router platform-tool surface that currently forces extensions such as `contextunity-ext-kb` to open direct `BrainClient` gRPC connections for document ingestion (`IngestDocument`), multi-branch retrieval (`SearchCells`), and citation grounding (`GetCell`).

Router already owns `platform:brain_search` (single-scope) and `BrainClientProtocol.get_cell` inside [`services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/`](../../../services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/__init__.py), while `packages/core` already owns the typed `CellSourceCommand` / `CellSourceResult` and `SearchCellsResult` contracts. This milestone exposes the remaining knowledge ingestion and cell-grounding operations as first-class manifest-bound Router platform tools callable via `ExecuteTool` or declarative graphs, enforcing the platform rule that external projects connect only to Router (never directly to Brain or Shield).

## Boundaries

- Router stays the sole transport mediator to Brain for external projects; no extension-specific models (`BookPresentation`, KB SQLite tables, Commerce catalogues) enter `packages/core` or `services/router`.
- All Brain calls inside these tools reuse Router's existing `BrainTransportPool`, `BrainReadControlPlane`, and attenuated service/caller token seams delivered in `R-104`.
- Missing required scopes, tenant mismatches, or invalid `CellSourceCommand` payloads fail closed before invoking Brain.

## Edge cases

| Condition | Expected outcome |
| --- | --- |
| Caller invokes `platform:brain_ingest_document` with valid `CellSourceCommand` | Router validates tenant/scope, forwards to Brain `IngestDocument`, and returns typed `CellSourceResult` (including idempotent replay receipts) |
| Payload tenant differs from verified token tenant | Fails closed with authorization error before calling Brain |
| Caller invokes `platform:brain_get_cell` for a missing, stale, or cross-tenant cell | Cross-tenant fails closed; missing cell returns explicit absent result without synthesizing metadata |
| Multi-branch `platform:brain_search` receives empty branches or out-of-bounds limits | Fails closed at schema validation before querying Brain |

---

## Tasks in this milestone

### task: router-brain-ingest-and-get-cell-tools

```yaml
task_ref: router-brain-ingest-and-get-cell-tools
target: "Register manifest-bound platform:brain_ingest_document and platform:brain_get_cell platform tools in Router backed by BrainTransportPool and CellSourceCommand/GetCell contracts"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/
  - services/router/tests/
status: planned
invariants:
  - "INV-R105-ROUTER-MEDIATED-KNOWLEDGE"
  - "INV-R105-AUTHORITY-AND-IDEMPOTENCY-PRESERVED"
acceptance_criteria:
  - "GIVEN a manifest declaring platform:brain_ingest_document and platform:brain_get_cell WHEN called via ExecuteTool or a graph node THEN Router validates typed CellSourceCommand/cell_id payloads, forwards tenant-scoped credentials to Brain, and returns typed receipts or cell projections."
  - "GIVEN a token lacking write/read scope or spoofing another tenant in the payload WHEN either tool is invoked THEN Router rejects fail-closed without mutating or reading Brain."
```

### task: router-multi-branch-search-and-inproc-proof

```yaml
task_ref: router-multi-branch-search-and-inproc-proof
target: "Extend platform:brain_search for bounded multi-branch scope_path retrieval with deterministic RRF merging and prove the full ingest -> search -> get_cell flow in-process through RouterHarness + BrainHarness"
contract_revision: 1
depends_on:
  - router-brain-ingest-and-get-cell-tools
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/
  - tests/integration_inproc/
  - docs/architecture/platform-boundary.md
status: planned
invariants:
  - "INV-R105-ROUTER-MEDIATED-KNOWLEDGE"
  - "INV-R105-AUTHORITY-AND-IDEMPOTENCY-PRESERVED"
acceptance_criteria:
  - "GIVEN an in-process RouterHarness wired to BrainHarness WHEN an external-style caller uses only RouterClient (zero direct BrainClient calls) to ingest a CellSourceCommand, run multi-branch search, and verify cell provenance via brain_get_cell THEN all three steps succeed and cross-tenant reads fail closed."
  - "GIVEN updated docs/architecture/platform-boundary.md WHEN acdd build && acdd validate && acdd docs check && acdd lint --categories arch,docs run THEN all checks pass with 0 errors."
```
