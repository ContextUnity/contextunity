---
id: F-201
title: "Forge Security/Tenant Evidence, Worker/TestMan Views, Deterministic Review Queues, and Outcome Feedback"
doc_type: contract
status: planned
services:
  - forge
  - worker
  - shield
  - brain
  - core
release: "0.12"
owners:
  - packages/core/src/contextunity/core/sdk/review.py
  - services/forge/src/contextunity/forge/data/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/src/contextunity/forge/review/
depends_on:
  - F-101
  - W-201
  - S-301
  - S-201
  - R-301
invariants:
  - "INV-FORGE-SECURITY-METADATA-ONLY: Security and Tenant evidence views consume S-201 SecurityEvidenceQuery and S-301 tenant lifecycle APIs strictly read-only, rendering metadata receipts and decisions with zero raw secrets, zero key material, and zero plaintext offload bytes."
  - "INV-FORGE-HONEST-WORKER-VIEW: Worker Operations and TestMan Evaluation Workspace render truthful PATH L/PATH T run status and immutable WorkerTestMan EvaluationSummary records without copying metrics or creating a second job/dataset ledger."
  - "INV-FORGE-REVIEW-AND-OUTCOME-FEEDBACK: Forge Review Queues persist append-only human review decisions bound to immutable subject/TestRun/NeuroPath digests, emit authenticated Brain ReportOutcomeObservation (operator_review/v1) signals for FinalVerdict-backed traces (resolved by Brain into role-scoped Synapse deltas), and invoke UpdateSynapseQ(review_id=...) only for explicit single-Synapse operator overrides (0.9 / 0.1), without directly minting Shield allow decisions or activating artifacts."
---

# Forge Security/Tenant Evidence, Worker/`TestMan` Views, Deterministic Review Queues, and Outcome Feedback

## Outcome and Purpose

Close `CP-8A` and wire human-review reward feedback in `0.12`:

1. **Security & Tenant Evidence View**: bounded read-only views over `S-201` `SecurityEvidenceQuery` and `S-301` tenant lifecycle states & step receipts.
2. **Worker Operations View & `TestMan` Evaluation Workspace**: truthful `PATH L`/`PATH T` status/cancellation controls and side-by-side comparison of immutable `TestRunRecord`/`EvaluationSummary` runs.
3. **Deterministic Review Queues + Brain outcome feedback**: append-only review lifecycle (`NeuroPath` Checkpoint 4) where `FinalVerdict`-backed trace verdicts emit authenticated `ReportOutcomeObservation` (`operator_review/v1`, resolved by Brain's `outcome_policy_version` into role-scoped `outcome_synapse_effects` deltas without Forge passing Synapse IDs or Q formulas) and explicit single-`BrainSynapse` review verdicts invoke `UpdateSynapseQ(review_id=...)` (`REVIEW_VERIFIED_SET_Q = 0.9` / `REVIEW_REJECTED_SET_Q = 0.1`).

---

## Tasks in this milestone

### task: forge-security-and-tenant-evidence-view

```yaml
task_ref: forge-security-and-tenant-evidence-view
target: "Build bounded Security and Tenant evidence views over S-201 SecurityEvidenceQuery, ADR-0015 metadata receipts, and S-301 tenant lifecycle APIs"
contract_revision: 3
depends_on:
  - F-101
  - S-201
  - S-301
tags: [default]
scope:
  - services/forge/src/contextunity/forge/data/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_security_evidence_views.py
status: planned
invariants:
  - "INV-FORGE-SECURITY-METADATA-ONLY"
acceptance_criteria:
  - "GIVEN S-201 SecurityEvidenceQuery and S-301 tenant lifecycle records WHEN rendered in Forge THEN EffectAuthorizationDecisions, ADR-0015 signed metadata receipts, and tenant states/run receipts display read-only with strict tenant scoping and zero raw secrets or plaintext bytes."
subtasks:
  - subtask_ref: shield-tenant-evidence-client-and-views
    title: "Add typed Shield/Tenant evidence client and bounded Security & Tenant dashboard views in Forge"
```

### task: forge-worker-ops-and-testman-evaluation-views

```yaml
task_ref: forge-worker-ops-and-testman-evaluation-views
target: "Build bounded Worker Operations view (honest PATH L/T status) and TestMan Evaluation Workspace over immutable Worker APIs"
contract_revision: 3
depends_on:
  - F-101
  - W-201
tags: [default]
scope:
  - services/forge/src/contextunity/forge/data/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_worker_testman_views.py
status: planned
invariants:
  - "INV-FORGE-HONEST-WORKER-VIEW"
acceptance_criteria:
  - "GIVEN active and completed Worker runs on PATH L and PATH T WHEN viewed in Forge THEN Worker Operations renders truthful engine posture, actor role, and status while TestMan Workspace compares immutable EvaluationSummary records without recomputing or copying metrics."
subtasks:
  - subtask_ref: worker-operations-view
    title: "Add typed Worker client and Worker Operations dashboard view with PATH L/T parity"
  - subtask_ref: testman-evaluation-workspace-view
    title: "Add TestMan Evaluation Workspace comparing immutable TestRunRecord and baseline refs"
```

### task: forge-review-queues-and-outcome-feedback

```yaml
task_ref: forge-review-queues-and-outcome-feedback
target: "Implement deterministic Forge Review Queues with append-only history, NeuroPath digest binding, and automatic Brain ReportOutcomeObservation feedback"
contract_revision: 3
depends_on:
  - forge-security-and-tenant-evidence-view
  - forge-worker-ops-and-testman-evaluation-views
  - R-301
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/review.py
  - services/forge/src/contextunity/forge/review/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_review_queues_and_feedback.py
status: planned
invariants:
  - "INV-FORGE-REVIEW-AND-OUTCOME-FEEDBACK"
acceptance_criteria:
  - "GIVEN reviewable items (BrainEngram, Memory Linter, Sandman/TestMan failure, Shield request_human_review, TestRun baseline/golden candidate, RouterArchitect candidate) WHEN approved or rejected in Forge THEN append-only review receipts bind exact subject/NeuroPath digests, FinalVerdict-backed trace verdicts emit idempotent Brain ReportOutcomeObservation (operator_review/v1) resolved by Brain's outcome_synapse_effects policy, and explicit single-Synapse verdicts call UpdateSynapseQ(review_id=...) (0.9 / 0.1) without directly activating artifacts."
subtasks:
  - subtask_ref: review-queue-schema-and-outcome-observation
    title: "Implement closed ReviewQueue models, append-only transitions, and authenticated Brain ReportOutcomeObservation dispatch on operator verdicts"
  - subtask_ref: review-queue-ui-and-integrated-evidence-tests
    title: "Add Review Queues dashboard UI and integrated cross-view navigation, Q-feedback, and redaction tests"
```
