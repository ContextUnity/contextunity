---
id: B-201
title: Governed Memory Lifecycle, DualGating, Lightweight Problem Threads, Memory Linter, and Derived Audit
doc_type: contract
status: planned
services:
- brain
- worker
- core
- sdk
release: '0.12'
depends_on:
- B-001
- B-002
- S-201
- W-201
- F-201
- P-205
guidance:
  hitl: pro
owners:
- packages/core/protos/brain.proto
- packages/sdk/src/contextunity/sdk/clients/brain/
- services/brain/src/contextunity/brain/governance/
- services/worker/src/contextunity/worker/jobs/memory_linter.py
- services/brain/tests/test_governed_lifecycle.py
- services/brain/tests/test_dualgating_and_tombstones.py
- services/brain/tests/test_memory_linter.py
- services/worker/tests/test_memory_linter_job.py
invariants:
- 'INV-GOVERNANCE-EXTENDS-PHASE5: Governed memory lifecycle (C0 brain.yml governance.enabled=false default) extends Phase 5 materialization_state (draft | active | superseded | archived | rejected) and governance_state (provisional | review_required | durable | deprecated | blocked) with signed policies, all 8 durable-promotion gates (tenant, source, novelty, relevance, contradiction, evidence, redaction, review), derived Engram View states (generated | verified | stale | regenerate_required | blocked), _doc lifecycle states (draft | review | published | deprecated | blocked with independent private | tenant | public ACL), and lightweight ProblemThread correlation over canonical governance transitions & UDB refs.'
- 'INV-DUALGATING-CONFIDENCE-CAPS: Source-type confidence caps, novelty/relevance DualGating, and explicit first-class no-change governance outcomes (no_evidence_found | no_state_change | uncertainty_increased | candidate_rejected) reject unverified high-confidence inflation and empty-delta memory theater fail-closed.'
- 'INV-TOMBSTONE-PROPAGATION: Tombstoned or deleted source documents propagate deterministically across dependent BrainCells, CellEdges, BrainEngrams, and Engram Views with complete impact evidence and zero silent resurrection.'
---

# Governed Memory Lifecycle, `DualGating`, Lightweight Problem Threads, `Memory Linter`, and Derived Audit

## Outcome and Purpose

Deliver the streamlined `0.12` Brain governance core (`brain.yml`: `governance.enabled`, `governance.promotion_gates_enabled`, `governance.confidence_caps_enabled`, `governance.dual_gating_enabled`, `governance.problem_threads_enabled`, `memory_linter.enabled`, all default `false`):

1. **Signed lifecycle/promotion gates & lightweight `ProblemThread` grouping**: enforce all 8 durable-promotion gates (`tenant`, `source`, `novelty`, `relevance`, `contradiction`, `evidence`, `redaction`, and the `F-201` `review` gate read from Brain-owned review decisions), derived `Engram View` regeneration states, `_doc` documentation lifecycle preserving independent `private | tenant | public` ACLs, and lightweight `thread_id` correlation over existing `governance_transitions`, `BrainEngram` revisions, and `UDB` `DebugCase` refs.
2. **Confidence caps, `DualGating`, and tombstone propagation**: per-source confidence caps, novelty/relevance gating, first-class no-change outcomes ([ADR-0009](../../adr/0009-no-change-is-state.md)), and complete source-tombstone propagation.
3. **`Memory Linter` as a `WorkerAuditor` policy**: detect contradictions, orphans, ACL/source-hash drift, dead edges, and `_test` leakage. Findings are published by `WorkerAuditor` through the signed `_audit` path that [W-201](../worker/W-201-worker-testman-and-auditor.md) owns (`INV-AUDITOR-SIGNED-DERIVED-ONLY`); this milestone does not restate that invariant. Linter findings that need a human decision are enqueued into the [F-201](../forge/F-201-forge-worker-testman-views-and-review-queues.md) review queues; F-201 does not depend on this milestone.

---

## Tasks in this milestone

### task: governed-lifecycle-promotion-gates-and-threads

```yaml
task_ref: governed-lifecycle-promotion-gates-and-threads
target: "Add signed governance policies, the 8 durable-promotion gates (including the F-201 Brain review-decision gate), Engram View and _doc lifecycle states, and lightweight ProblemThread correlation"
contract_revision: 5
depends_on:
  - B-001
  - B-002:brain-dead-code-and-duplicate-cleanup
  - F-201:brain-review-decision-store
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/core/protos/brain.proto
  - packages/sdk/src/contextunity/sdk/clients/brain/
  - services/brain/src/contextunity/brain/governance/lifecycle.py
  - services/brain/src/contextunity/brain/governance/threads.py
  - services/brain/tests/test_governed_lifecycle.py
status: planned
invariants:
  - "INV-GOVERNANCE-EXTENDS-PHASE5"
acceptance_criteria:
  - "GIVEN BrainCells, BrainSynapses, CellEdges, BrainEngrams/Engram Views, and _doc cells WHEN governance transitions or durable promotion requests execute on SQLite and PostgreSQL THEN signed policy rules enforce all 8 promotion gates (the review gate reads F-201 Brain review decisions), enforce derived Engram View states and _doc lifecycle states without classification-driven ACL widening, and record optional ProblemThread correlation over canonical governance and UDB tables."
subtasks:
  - subtask_ref: signed-governance-lifecycle
    title: "Extend the Brain governance state machine, C0 flags, review-gate verification, and _doc lifecycle"
  - subtask_ref: lightweight-problem-threads
    title: "Add ProblemThread correlation over governance transitions and UDB refs"
```

### task: confidence-caps-dualgating-and-tombstones

```yaml
task_ref: confidence-caps-dualgating-and-tombstones
target: "Enforce per-source confidence caps, novelty/relevance DualGating, first-class no-change outcomes, and complete idempotent source-tombstone propagation"
contract_revision: 1
depends_on:
  - governed-lifecycle-promotion-gates-and-threads
tags: [default]
scope:
  - services/brain/src/contextunity/brain/governance/gating.py
  - services/brain/src/contextunity/brain/governance/tombstones.py
  - services/brain/tests/test_dualgating_and_tombstones.py
status: planned
invariants:
  - "INV-DUALGATING-CONFIDENCE-CAPS"
  - "INV-TOMBSTONE-PROPAGATION"
acceptance_criteria:
  - "GIVEN a promotion with no governed delta WHEN evaluated THEN Brain records an explicit no-change outcome (no_evidence_found | no_state_change | uncertainty_increased | candidate_rejected) instead of an empty revision, and source confidence caps reject unverified high-confidence inflation."
  - "GIVEN an authorized DeleteDocument tombstone WHEN governance propagation runs THEN every dependent BrainEngram, Engram View, and projection records an explicit stale/blocked/regenerate/deleted/retained-under-hold disposition with zero actionable residue."
subtasks:
  - subtask_ref: confidence-caps-and-dualgating
    title: "Implement per-source confidence caps, DualGating, and no-change outcomes"
  - subtask_ref: tombstone-propagation
    title: "Implement complete idempotent tombstone propagation with impact evidence"
```

### task: memory-linter-as-auditor-policy

```yaml
task_ref: memory-linter-as-auditor-policy
target: "Build the Brain-governed Memory Linter, run it as a W-201 WorkerAuditor policy that publishes signed _audit findings, and enqueue human-decision findings into F-201 review queues"
contract_revision: 4
depends_on:
  - confidence-caps-dualgating-and-tombstones
  - W-201:worker-auditor-signed-findings
  - W-201:brain-audit-scope-signed-admission
  - F-201:brain-review-decision-store
tags: [default]
scope:
  - services/brain/src/contextunity/brain/governance/linter.py
  - services/worker/src/contextunity/worker/jobs/memory_linter.py
  - services/brain/tests/test_memory_linter.py
  - services/worker/tests/test_memory_linter_job.py
status: planned
invariants:
  - "INV-TOMBSTONE-PROPAGATION"
acceptance_criteria:
  - "GIVEN a tenant memory graph with contradictions, orphans, source-hash/ACL/visibility drift, dead edges, or _test leakage WHEN the Memory Linter policy runs through WorkerAuditor on PATH L/T THEN violations are published only as W-201 signed derived findings in _audit."
  - "GIVEN a linter finding that requires an operator decision WHEN published THEN a Brain review item is created for the F-201 queue with the finding digest."
subtasks:
  - subtask_ref: memory-linter-rules-and-runner
    title: "Implement Memory Linter checks for contradictions, orphans, staleness, ACL/source-hash drift, dead edges, and _test leakage"
  - subtask_ref: auditor-policy-and-review-enqueue
    title: "Register the Linter as a WorkerAuditor policy and enqueue decision-needing findings as Brain review items"
```
