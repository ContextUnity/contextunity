---
id: B-201
title: "Governed Memory Lifecycle, DualGating, Lightweight Problem Threads, Memory Linter, and Derived Audit"
doc_type: contract
status: planned
services:
  - brain
  - worker
  - shield
  - forge
  - core
release: "0.12"
owners:
  - packages/core/protos/brain.proto
  - packages/core/src/contextunity/core/sdk/clients/brain/
  - services/brain/src/contextunity/brain/governance/
  - services/worker/src/contextunity/worker/jobs/memory_linter.py
depends_on:
  - B-001
  - S-201
  - W-201
  - F-201
invariants:
  - "INV-GOVERNANCE-EXTENDS-PHASE5: Governed memory lifecycle (C0 brain.yml governance.enabled=false default) extends Phase 5 materialization_state (draft | active | superseded | archived | rejected) and governance_state (provisional | review_required | durable | deprecated | blocked) with signed policies, all 8 durable-promotion gates (tenant, source, novelty, relevance, contradiction, evidence, redaction, review), derived Engram View states (generated | verified | stale | regenerate_required | blocked), _doc lifecycle states (draft | review | published | deprecated | blocked with independent private | tenant | public ACL), and lightweight ProblemThread correlation over canonical governance transitions & UDB refs."
  - "INV-DUALGATING-CONFIDENCE-CAPS: Source-type confidence caps, novelty/relevance DualGating, and explicit first-class no-change governance outcomes (no_evidence_found | no_state_change | uncertainty_increased | candidate_rejected) reject unverified high-confidence inflation and empty-delta memory theater fail-closed."
  - "INV-AUDIT-DERIVED-ONLY: WorkerAuditor writes only Shield-signed derived findings keyed by subject_tenant_id into _audit; raw tenant evidence stays strictly in its owning store."
  - "INV-TOMBSTONE-PROPAGATION: Tombstoned or deleted source documents propagate deterministically across dependent BrainCells, CellEdges, BrainEngrams, and Engram Views with complete impact evidence and zero silent resurrection."
---

# Governed Memory Lifecycle, `DualGating`, Lightweight Problem Threads, `Memory Linter`, and Derived Audit

## Outcome and Purpose

Deliver the streamlined `0.12` Brain governance core (`brain.yml`: `governance.enabled`, `governance.promotion_gates_enabled`, `governance.confidence_caps_enabled`, `governance.dual_gating_enabled`, `governance.problem_threads_enabled`, `memory_linter.enabled`, all default `false`):

1. **Signed lifecycle/promotion gates & lightweight `ProblemThread` grouping**: enforce all 8 durable-promotion gates (`tenant`, `source`, `novelty`, `relevance`, `contradiction`, `evidence`, `redaction`, and `F-201` `review`), source confidence caps, `DualGating`, derived `Engram View` regeneration states (`generated | verified | stale | regenerate_required | blocked`), `_doc` documentation lifecycle (`draft | review | published | deprecated | blocked` preserving independent `private | tenant | public` ACLs), complete source-tombstone propagation, and lightweight `thread_id` correlation over existing `governance_transitions`, `BrainEngram` revisions, and `UDB` `DebugCase` refs.
2. **`Memory Linter` & `WorkerAuditor` `_audit` integration**: detect contradictions, orphans, ACL/source-hash drift, dead edges, and `_test` leakage, writing only `S-201` Shield-signed derived findings to `_audit`.

---

## Tasks in this milestone

### task: governed-memory-lifecycle-dualgating-and-threads

```yaml
task_ref: governed-memory-lifecycle-dualgating-and-threads
target: "Add signed governance policies, all 8 durable-promotion gates (tenant, source, novelty, relevance, contradiction, evidence, redaction, review), Engram View & _doc lifecycle states, per-source confidence caps, DualGating, lightweight ProblemThread correlation, and complete source-tombstone propagation"
contract_revision: 4
depends_on:
  - B-001
  - F-201
tags: [default]
scope:
  - packages/core/protos/brain.proto
  - packages/core/src/contextunity/core/sdk/clients/brain/
  - services/brain/src/contextunity/brain/governance/
  - services/brain/tests/test_governed_lifecycle_dualgating.py
status: planned
invariants:
  - "INV-GOVERNANCE-EXTENDS-PHASE5"
  - "INV-DUALGATING-CONFIDENCE-CAPS"
  - "INV-TOMBSTONE-PROPAGATION"
acceptance_criteria:
  - "GIVEN BrainCells, BrainSynapses, CellEdges, BrainEngrams/Engram Views, and _doc cells WHEN governance transitions or durable promotion requests execute THEN signed policy rules enforce all 8 promotion gates (tenant, source, novelty, relevance, contradiction, evidence, redaction, F-201 review), emit explicit no-change outcomes (no_evidence_found | no_state_change | uncertainty_increased | candidate_rejected) instead of empty revisions when no governed delta exists, enforce derived Engram View states, _doc lifecycle states without classification-driven ACL widening, source confidence caps, DualGating, and optional ProblemThread correlation on SQLite and PostgreSQL directly over canonical governance and UDB tables."
  - "GIVEN an authorized DeleteDocument tombstone WHEN governance propagation runs THEN every dependent BrainEngram, Engram View, and projection records an explicit stale/blocked/regenerate/deleted/retained-under-hold disposition with zero actionable residue."
subtasks:
  - subtask_ref: signed-governance-lifecycle-and-problem-threads
    title: "Extend Brain governance state machine, C0 flags, F-201 review-gate verification, _doc lifecycle, and lightweight ProblemThread correlation over governance transitions & UDB refs"
  - subtask_ref: confidence-caps-dualgating-and-tombstones
    title: "Enforce per-source confidence caps, novelty/relevance DualGating, and complete idempotent tombstone propagation"
```

### task: memory-linter-and-auditor-policy-binding

```yaml
task_ref: memory-linter-and-auditor-policy-binding
target: "Build Brain-governed Memory Linter and bind WorkerAuditor policy runs producing Shield-signed _audit findings"
contract_revision: 3
depends_on:
  - governed-memory-lifecycle-dualgating-and-threads
  - S-201
  - W-201
tags: [default]
scope:
  - services/brain/src/contextunity/brain/governance/linter.py
  - services/worker/src/contextunity/worker/jobs/memory_linter.py
  - services/brain/tests/test_memory_linter.py
  - services/worker/tests/test_memory_linter_job.py
status: planned
invariants:
  - "INV-AUDIT-DERIVED-ONLY"
  - "INV-TOMBSTONE-PROPAGATION"
acceptance_criteria:
  - "GIVEN a tenant memory graph with contradictions, orphans, source-hash/ACL/visibility drift, dead edges, or _test leakage WHEN Memory Linter and WorkerAuditor run on PATH L/T THEN violations are detected and only S-201 Shield-signed derived findings write to _audit."
subtasks:
  - subtask_ref: memory-linter-rules-and-runner
    title: "Implement Memory Linter checks for contradictions, orphans, staleness, ACL/source-hash drift, dead edges, and _test leakage"
  - subtask_ref: auditor-governance-policy-integration
    title: "Bind Brain audit policy to W-201 WorkerAuditor writing S-201 signed derived findings to _audit"
```
