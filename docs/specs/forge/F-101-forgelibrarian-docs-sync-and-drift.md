---
id: F-101
title: ForgeLibrarian Continuous Documentation Sync, Drift Detection, and Lifecycle Routing
doc_type: contract
status: planned
services:
- forge
release: '0.8'
depends_on:
- F-001
- B-101
guidance:
  hitl: pro
owners:
- services/forge/src/contextunity/forge/librarian/
- services/forge/src/contextunity/forge/documentation/
- services/forge/src/contextunity/forge/dashboard/
- services/forge/tests/test_forgelibrarian.py
invariants:
- 'INV-FORGELIBRARIAN-SINGLE-DOC-AUTHORITY: ForgeLibrarian detects documentation drift and hands every add, change, rename, and delete to the B-101 Headless Lab indexer (INV-DOC-INDEX-SINGLE-AUTHORITY); it never writes _doc cells itself, keeps no second docs store, and exposes no competing MCP search authority.'
- 'INV-FORGELIBRARIAN-CONFINED-DRIFT: Rename, delete, content-hash, and [DOC:type] comment drift detection stays strictly confined to allowlisted roots and flags lifecycle conflicts without mutating _doc ACLs.'
---

# `ForgeLibrarian` Continuous Documentation Sync, Drift Detection, and Lifecycle Routing

## Outcome and Purpose

Deliver `CP-8A` M02 (`ForgeLibrarian`) in `0.8` directly on top of `F-001` and `B-101` (while Security & Tenant Evidence View lands in `F-201` in `0.12` once `S-201` `SecurityEvidenceQuery` and `S-301` land): continuous documentation synchronization, rename/delete/content-hash drift detection, and `[DOC:type]` / `.proto` / config extraction over canonical `_doc` `BrainCells`.

[B-101](../brain/B-101-headless-lab-memory-kernel.md) owns the only `_doc`
documentation writer. ForgeLibrarian owns change detection and scheduling and
calls that indexer for every change.

---

## Tasks in this milestone

### task: forgelibrarian-continuous-docs-sync-and-drift

```yaml
task_ref: forgelibrarian-continuous-docs-sync-and-drift
target: "Implement ForgeLibrarian continuous docs/ADRs/proto/config drift detection that drives the B-101 indexer for add, edit, rename, and delete"
contract_revision: 3
depends_on:
  - F-001
  - B-101:headless-lab-application-service-and-blueprint-indexer
tags: [default]
scope:
  - services/forge/src/contextunity/forge/librarian/
  - services/forge/src/contextunity/forge/documentation/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_forgelibrarian.py
status: planned
invariants:
  - "INV-FORGELIBRARIAN-SINGLE-DOC-AUTHORITY"
  - "INV-FORGELIBRARIAN-CONFINED-DRIFT"
acceptance_criteria:
  - "GIVEN tracked docs, ADRs, proto, and config sources WHEN files are added, edited, renamed, or deleted THEN ForgeLibrarian detects drift deterministically, calls the B-101 indexer to update or tombstone the affected _doc BrainCells, and surfaces drift status in Forge without altering ACLs."
  - "GIVEN symlink escapes, binary/oversized files, or secret-bearing inputs WHEN scanned by ForgeLibrarian THEN sync rejects fail-closed with zero _doc writes."
subtasks:
  - subtask_ref: librarian-sync-and-drift-detector
    title: "Add ForgeLibrarian drift module driving the B-101 indexer and a Forge dashboard drift view"
  - subtask_ref: librarian-drift-and-confinement-tests
    title: "Add integration tests for add/edit/rename/delete drift, DeleteDocument propagation, and fail-closed path confinement"
```
