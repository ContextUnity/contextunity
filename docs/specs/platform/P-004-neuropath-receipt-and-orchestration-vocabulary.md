---
id: P-004
title: Core NeuroPath Receipt, ActivationReceipt, and TaskDagPlan Contract Vocabulary
doc_type: contract
status: planned
services:
- core
release: '0.8'
depends_on: []
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/neuropath.py
- packages/core/tests/test_neuropath_contracts.py
- docs/architecture/core-contracts.md
invariants:
- 'INV-NEUROPATH-SINGLE-VOCABULARY: Core owns one closed vocabulary for TaskDagPlan, TaskDagPlanCandidate, ArtifactCandidateRef, NeuroPathReceipt (checkpoints generated | shield_classified | testman_evaluated | forge_reviewed), and ActivationReceipt; producer milestones emit these types and never define parallel names or spellings.'
- 'INV-NEUROPATH-RECEIPT-BINDING: Every NeuroPathReceipt and ActivationReceipt binds the candidate content digest, issuing owner service, checkpoint, tenant, and project, and a missing or out-of-order checkpoint fails closed at the consumer.'
---

# Core NeuroPath Receipt, `ActivationReceipt`, and `TaskDagPlan` Contract Vocabulary

## Outcome and Purpose

Give the autonomy pipeline one contract owner before its producers ship. The
names `TaskDagPlan`, `NeuroPath`, and `ActivationReceipt` appear in
[R-201](../router/R-201-router-dynamic-task-dag-and-durable-continuation.md),
[R-301](../router/R-301-routerarchitect-goal-to-dag-planning-and-neuropath.md),
[S-202](../shield/S-202-constitution-lab-artifact-gate.md),
[W-202](../worker/W-202-candidate-execution-and-worker-surface.md),
[F-201](../forge/F-201-forge-worker-testman-views-and-review-queues.md),
[F-202](../forge/F-202-forge-supervised-lab-mode-adapters-and-cli.md),
[B-202](../brain/B-202-contextrank-procedures-eval-governance-and-cli.md), and
[B-501](../brain/B-501-contextseed-universal-package-and-ecosystem-registry.md).
This milestone freezes those names, their checkpoint order, and their digest
binding in one Core module. Producer milestones implement issuance and
verification for their own checkpoint.

Authority: [ADR-0006](../../adr/0006-sandwich-architecture.md) (proposal,
evaluation, promotion, rollback), [ADR-0012](../../adr/0012-aot-before-l3-autonomy.md)
(compile/verify gates before promotion), [core contracts](../../architecture/core-contracts.md).

---

## Tasks in this milestone

### task: neuropath-and-orchestration-contract-models

```yaml
task_ref: neuropath-and-orchestration-contract-models
target: "Define frozen closed Core models for TaskDagPlan, TaskDagPlanCandidate, ArtifactCandidateRef, NeuroPathReceipt checkpoints, and ActivationReceipt, and document the vocabulary in core contracts"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/neuropath.py
  - packages/core/tests/test_neuropath_contracts.py
  - docs/architecture/core-contracts.md
status: planned
invariants:
  - "INV-NEUROPATH-SINGLE-VOCABULARY"
  - "INV-NEUROPATH-RECEIPT-BINDING"
acceptance_criteria:
  - "GIVEN a NeuroPathReceipt chain WHEN validated THEN checkpoints must appear in order generated -> shield_classified -> testman_evaluated -> forge_reviewed with the same candidate digest, tenant, and project; a gap, reorder, or digest mismatch fails closed."
  - "GIVEN unknown fields, open Any bags, or a caller-supplied approval boolean WHEN any vocabulary model is parsed THEN validation fails closed (frozen=True, extra='forbid')."
subtasks:
  - subtask_ref: closed-neuropath-models
    title: "Add frozen TaskDagPlan, TaskDagPlanCandidate, ArtifactCandidateRef, NeuroPathReceipt, and ActivationReceipt models"
  - subtask_ref: vocabulary-doc-and-contract-tests
    title: "Document the vocabulary in core-contracts.md and add ordering, digest-binding, and closed-model tests"
```
