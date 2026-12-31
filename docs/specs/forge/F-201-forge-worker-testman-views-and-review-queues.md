---
id: F-201
title: Forge Security/Tenant Evidence, Worker/TestMan Views, Deterministic Review Queues, and Outcome Feedback
doc_type: contract
status: planned
services:
- forge
- brain
- core
- sdk
release: '0.12'
depends_on:
- F-101
- W-201
- W-202
- S-301
- S-201
- R-301
- P-004
- P-205
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/review.py
- services/brain/src/contextunity/brain/review/
- services/forge/src/contextunity/forge/data/
- services/forge/src/contextunity/forge/dashboard/
- services/forge/src/contextunity/forge/review/
- services/forge/tests/test_security_evidence_views.py
- services/forge/tests/test_worker_testman_views.py
- packages/core/protos/brain.proto
- packages/sdk/src/contextunity/sdk/clients/brain/
- services/brain/tests/test_review_decision_store.py
- services/forge/tests/test_review_queues_and_feedback.py
invariants:
- 'INV-FORGE-SECURITY-METADATA-ONLY: Security and Tenant evidence views consume S-201 SecurityEvidenceQuery and S-301 tenant lifecycle APIs strictly read-only, rendering metadata receipts and decisions with zero raw secrets, zero key material, and zero plaintext offload bytes.'
- 'INV-FORGE-HONEST-WORKER-VIEW: Worker Operations and TestMan Evaluation Workspace render truthful PATH L/PATH T run status and immutable WorkerTestMan EvaluationSummary records through the W-202 Worker SDK client, without copying metrics, creating a second job/dataset ledger, or a Forge-local Worker client.'
- 'INV-REVIEW-RECORDS-BRAIN-OWNED: Brain is the durable owner of review items and append-only review decisions (bound to immutable subject/TestRun/NeuroPath digests); Forge renders and submits them through Brain RPCs and keeps no local review store, preserving F-001 INV-FORGE-ZERO-DIRECT-SQL.'
- 'INV-FORGE-REVIEW-AND-OUTCOME-FEEDBACK: Operator verdicts on FinalVerdict-backed traces emit authenticated Brain ReportOutcomeObservation (operator_review/v1) signals (resolved by Brain into role-scoped Synapse deltas) and invoke UpdateSynapseQ(review_id=...) only for explicit single-Synapse operator overrides (0.9 / 0.1), without directly minting Shield allow decisions or activating artifacts.'
---

# Forge Security/Tenant Evidence, Worker/`TestMan` Views, Deterministic Review Queues, and Outcome Feedback

## Outcome and Purpose

Close `CP-8A` and wire human-review reward feedback in `0.12`:

1. **Security & Tenant Evidence View**: bounded read-only views over `S-201` `SecurityEvidenceQuery` and `S-301` tenant lifecycle states & step receipts.
2. **Worker Operations View & `TestMan` Evaluation Workspace**: truthful `PATH L`/`PATH T` status/cancellation controls and side-by-side comparison of immutable `TestRunRecord`/`EvaluationSummary` runs, read through the Worker SDK client delivered by [W-202](../worker/W-202-candidate-execution-and-worker-surface.md).
3. **Brain-owned review records**: Brain stores review items and append-only decisions; this resolves who owns durable Forge review state while Forge itself stays stateless per [F-001](F-001-forge-posture-legacy-cleanup-and-lineage-views.md).
4. **Deterministic Review Queues + Brain outcome feedback**: append-only review lifecycle (`NeuroPath` checkpoint `forge_reviewed`, type owned by [P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md)) where `FinalVerdict`-backed trace verdicts emit authenticated `ReportOutcomeObservation` (`operator_review/v1`, resolved by Brain's `outcome_policy_version` into role-scoped `outcome_synapse_effects` deltas without Forge passing Synapse IDs or Q formulas) and explicit single-`BrainSynapse` review verdicts invoke `UpdateSynapseQ(review_id=...)` (`REVIEW_VERIFIED_SET_Q = 0.9` / `REVIEW_REJECTED_SET_Q = 0.1`).

Memory Linter findings are not a review source of this milestone.
[B-201](../brain/B-201-governed-memory-lifecycle-dualgating-threads-and-linter.md) builds
the Linter after this milestone and enqueues its findings into these review
queues, so the dependency runs one way (B-201 -> F-201).

Human gates do not park a workflow. A Shield `request_human_review` verdict, a
TestMan failure, or a candidate awaiting approval becomes a review item and the
producing run ends; an approval decision starts a new Worker workflow
([F-202](F-202-forge-supervised-lab-mode-adapters-and-cli.md) activation sync).
Durable wait-for-input (`BKL-WORKER-002`) is therefore not required here.

---

## Tasks in this milestone

### task: forge-security-and-tenant-evidence-view

```yaml
task_ref: forge-security-and-tenant-evidence-view
target: "Build bounded Security and Tenant evidence views over S-201 SecurityEvidenceQuery, ADR-0015 metadata receipts, and S-301 tenant lifecycle APIs"
contract_revision: 4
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
    title: "Add bounded Security & Tenant dashboard views in Forge over the SDK Shield client"
```

### task: forge-worker-ops-and-testman-evaluation-views

```yaml
task_ref: forge-worker-ops-and-testman-evaluation-views
target: "Build bounded Worker Operations view (honest PATH L/T status) and TestMan Evaluation Workspace over the W-202 Worker SDK client"
contract_revision: 4
depends_on:
  - forge-security-and-tenant-evidence-view
  - W-201
  - W-202:worker-grpc-sdk-cli-surface
tags: [default]
scope:
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_worker_testman_views.py
status: planned
invariants:
  - "INV-FORGE-HONEST-WORKER-VIEW"
acceptance_criteria:
  - "GIVEN active and completed Worker runs on PATH L and PATH T WHEN viewed in Forge THEN Worker Operations renders truthful engine posture, actor role, and status while TestMan Workspace compares immutable EvaluationSummary records without recomputing or copying metrics."
  - "GIVEN the Forge codebase WHEN searched THEN it contains no Worker gRPC client of its own; all Worker reads go through the W-202 SDK client."
subtasks:
  - subtask_ref: worker-operations-view
    title: "Add Worker Operations dashboard view over the W-202 SDK client with PATH L/T parity"
  - subtask_ref: testman-evaluation-workspace-view
    title: "Add TestMan Evaluation Workspace comparing immutable TestRunRecord and baseline refs"
```

### task: brain-review-decision-store

```yaml
task_ref: brain-review-decision-store
target: "Add Brain-owned review item and append-only review decision records with RPC and SDK client, bound to immutable subject/TestRun/NeuroPath digests"
contract_revision: 1
depends_on:
  - P-004:neuropath-and-orchestration-contract-models
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/review.py
  - packages/core/protos/brain.proto
  - packages/sdk/src/contextunity/sdk/clients/brain/
  - services/brain/src/contextunity/brain/review/
  - services/brain/tests/test_review_decision_store.py
status: planned
invariants:
  - "INV-REVIEW-RECORDS-BRAIN-OWNED"
acceptance_criteria:
  - "GIVEN a review item and an operator decision WHEN recorded through Brain THEN the decision is appended with the subject digest, NeuroPath digest, reviewer principal, tenant, and project, and an update or delete of a prior decision is rejected on SQLite and PostgreSQL."
  - "GIVEN a reviewer token without the review permission or for another tenant WHEN it records or reads decisions THEN Brain rejects with PERMISSION_DENIED."
subtasks:
  - subtask_ref: review-records-schema-and-rpc
    title: "Add review item/decision tables, append-only RPCs, and the SDK client"
```

### task: forge-review-queues-and-outcome-feedback

```yaml
task_ref: forge-review-queues-and-outcome-feedback
target: "Implement deterministic Forge Review Queues over Brain review records with NeuroPath digest binding and automatic Brain ReportOutcomeObservation feedback"
contract_revision: 4
depends_on:
  - forge-worker-ops-and-testman-evaluation-views
  - brain-review-decision-store
  - R-301
tags: [default]
scope:
  - services/forge/src/contextunity/forge/review/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_review_queues_and_feedback.py
status: planned
invariants:
  - "INV-REVIEW-RECORDS-BRAIN-OWNED"
  - "INV-FORGE-REVIEW-AND-OUTCOME-FEEDBACK"
acceptance_criteria:
  - "GIVEN reviewable items (BrainEngram, Sandman/TestMan failure, Shield request_human_review, TestRun baseline/golden candidate, RouterArchitect candidate) WHEN approved or rejected in Forge THEN Brain review receipts bind exact subject/NeuroPath digests, FinalVerdict-backed trace verdicts emit idempotent Brain ReportOutcomeObservation (operator_review/v1) resolved by Brain's outcome_synapse_effects policy, and explicit single-Synapse verdicts call UpdateSynapseQ(review_id=...) (0.9 / 0.1) without directly activating artifacts."
  - "GIVEN a Forge restart WHEN queues reload THEN every item and decision is read back from Brain and no Forge-local file or table holds review state."
subtasks:
  - subtask_ref: review-queue-service-and-outcome-observation
    title: "Implement Review Queue service over Brain review records and authenticated ReportOutcomeObservation dispatch on operator verdicts"
  - subtask_ref: review-queue-ui-and-integrated-evidence-tests
    title: "Add Review Queues dashboard UI and integrated cross-view navigation, Q-feedback, and redaction tests"
```
