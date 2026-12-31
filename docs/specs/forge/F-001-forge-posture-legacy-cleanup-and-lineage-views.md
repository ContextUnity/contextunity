---
id: F-001
title: Forge Service Posture, Legacy Admin/AgentStore Decommission, and Graph Journey/UDB/Lineage Views
doc_type: contract
status: planned
services:
- forge
- core
release: '0.8'
depends_on:
- F-002
- P-205
guidance:
  hitl: pro
owners:
- packages/core/protos/admin.proto
- services/forge/src/contextunity/forge/store/
- services/forge/src/contextunity/forge/dashboard/
- services/forge/src/contextunity/forge/data/
- packages/core/src/contextunity/core/admin_pb2.py
- packages/core/src/contextunity/core/admin_pb2_grpc.py
- services/forge/tests/test_admin_decommission.py
- services/forge/tests/test_forge_lineage_views.py
invariants:
- 'INV-FORGE-ZERO-DIRECT-SQL: Forge reads and writes exclusively through typed Brain, Router, Worker, and Shield owner APIs; zero direct database queries or local SQLite shadow stores (agents.sqlite3) survive.'
- 'INV-NO-PHANTOM-ADMIN-PROTO: Unimplemented packages/core/protos/admin.proto (AdminService) and its generated stubs/exports are removed after verifying every real admin operation belongs to its owning service.'
- 'INV-FORGE-BOUNDED-VIEWS: Evidence views (Graph Journey, UDB/DebugCases, Context Lineage) are separate bounded owner-backed application queries rather than a single platform-wide union or Forge-owned ledger.'
---

# Forge Service Posture, Legacy Admin/AgentStore Decommission, and Graph Journey/UDB/Lineage Views

## Outcome and Purpose

Clean out Forge's remaining legacy scaffolding and ship the first wave of bounded owner-backed evidence views over already-live Phase 4–5 APIs (`CP-8A` foundation in `0.8`):
1. Remove phantom `packages/core/protos/admin.proto` (18 unimplemented `AdminService` RPCs) and migrate `/agents/` off local `store/agents.py` (`agents.sqlite3`) onto Router registration + Execution Trace.
2. Decompose oversized `dashboard/pages/specs.py` (753 LOC) and add bounded **Graph Journey + UDB** and **Context Lineage** (`BrainCell → BrainSynapse → BrainEngram`) evidence views.

Forge serving posture (TLS, host binding, CSRF, redirects) is hardened first by
[F-002](archive/F-002-forge-web-surface-hardening.md) in `0.6`. Forge keeps no durable
state of its own: review decisions, registry entries, and sync requests that
later Forge milestones introduce are stored by their owner services (Brain and
Worker), as named in [F-201](F-201-forge-worker-testman-views-and-review-queues.md),
[F-202](F-202-forge-supervised-lab-mode-adapters-and-cli.md), and
[B-501](../brain/B-501-contextseed-universal-package-and-ecosystem-registry.md).

---

## Tasks in this milestone

### task: remove-phantom-admin-proto-and-local-agent-store

```yaml
task_ref: remove-phantom-admin-proto-and-local-agent-store
target: "Delete unimplemented admin.proto/AdminService stubs and migrate Forge /agents/ pages from local store/agents.py SQLite onto Router registration and Execution Trace"
contract_revision: 2
depends_on:
  - F-002:forge-serving-posture-and-tls-guard
tags: [default]
scope:
  - packages/core/protos/admin.proto
  - packages/core/src/contextunity/core/admin_pb2.py
  - packages/core/src/contextunity/core/admin_pb2_grpc.py
  - services/forge/src/contextunity/forge/store/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_admin_decommission.py
status: planned
invariants:
  - "INV-FORGE-ZERO-DIRECT-SQL"
  - "INV-NO-PHANTOM-ADMIN-PROTO"
acceptance_criteria:
  - "GIVEN the workspace after decommission WHEN searched for AdminService or agents.sqlite3 THEN zero phantom admin.proto stubs and zero Forge-local agent SQLite tables remain."
  - "GIVEN /agents/ and /agents/{id}/ routes in Forge WHEN requested THEN agent identity, config metadata, and traces resolve from Router registration and Brain Execution Trace APIs."
  - "F4 (AgentStore.upsert has no caller, so agents pages are always empty): GIVEN registered agents WHEN /agents/ renders THEN they appear from Router registration, and AgentStore is deleted."
subtasks:
  - subtask_ref: delete-admin-proto-and-stubs
    title: "Verify zero callers and remove packages/core/protos/admin.proto plus generated stubs and exports"
  - subtask_ref: migrate-agents-off-local-sqlite
    title: "Replace services/forge/.../store/agents.py with Router registration + Execution Trace read adapters"
```

### task: forge-graph-journey-udb-and-context-lineage-views

```yaml
task_ref: forge-graph-journey-udb-and-context-lineage-views
target: "Decompose dashboard/pages/specs.py and ship bounded Graph Journey, UDB/DebugCase, and Context Lineage evidence views"
contract_revision: 1
depends_on:
  - remove-phantom-admin-proto-and-local-agent-store
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/src/contextunity/forge/data/
  - services/forge/tests/test_forge_lineage_views.py
status: planned
invariants:
  - "INV-FORGE-ZERO-DIRECT-SQL"
  - "INV-FORGE-BOUNDED-VIEWS"
acceptance_criteria:
  - "GIVEN live Brain Execution Traces, UDB DebugCases/faults, and BrainCell/BrainSynapse/BrainEngram refs WHEN rendered in Forge dashboard THEN bounded Graph Journey, UDB, and Context Lineage views load without N+1 queries or direct SQL."
  - "F4 (page builders swallow errors as 200 with empty content; duplicate Brain admin and fault-spool clients in forge/data/ vs the SDK): GIVEN an owner API failure WHEN a page builds THEN Forge renders an explicit error state with a non-200 status; forge/data/brain_admin_client.py and router_fault_spool_client.py are replaced by the SDK clients."
subtasks:
  - subtask_ref: decompose-specs-and-journey-udb-views
    title: "Split dashboard/pages/specs.py and harden Graph Journey + UDB/DLQ inspection views"
  - subtask_ref: context-lineage-view
    title: "Add bounded Brain-owned Context Lineage view (BrainCell -> BrainSynapse -> BrainEngram) with tenant isolation tests"
```
