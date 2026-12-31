---
id: W-201
title: WorkerTestMan Evaluation Gates and WorkerAuditor Signed Findings
doc_type: contract
status: planned
services:
- worker
- brain
- core
release: '0.11'
depends_on:
- W-102
- S-201
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/testman.py
- services/worker/src/contextunity/worker/testman/
- services/worker/src/contextunity/worker/auditor/
- services/brain/src/contextunity/brain/audit_scope.py
- services/worker/tests/test_testman_gates.py
- services/worker/tests/test_worker_auditor.py
- services/brain/src/contextunity/brain/service/handlers/cell_write.py
- services/brain/tests/test_audit_scope_admission.py
invariants:
- 'INV-TESTMAN-EVIDENCE-BOUND: TestMan emits typed TestRunRecord and EvaluationSummary bound to exact candidate/suite/golden digests and never fabricates passing scores when deterministic or oracle checks are skipped.'
- 'INV-AUDITOR-SIGNED-DERIVED-ONLY: WorkerAuditor is the only publisher into the Brain _audit scope; it publishes strictly Shield-signed (S-201) metadata-only derived findings keyed by subject_tenant_id, raw tenant evidence stays in its owning store, and Brain rejects any unsigned or raw-evidence _audit write. Later milestones (B-201 Memory Linter) run as Auditor policies and reference this invariant instead of restating it.'
---

# `WorkerTestMan` Evaluation Gates and `WorkerAuditor` Signed Findings

## Outcome and Purpose

Implement the two verification/assurance actors in `0.11`:

1. **`WorkerTestMan`**: deterministic, neural/LLM-oracle (calibrated), and hybrid evaluation suites executing safely over `WorkerSandman`, producing `TestRunRecord` and `EvaluationSummary` consumed by Lab Mode, Governance, and Forge Evaluation views.
2. **`WorkerAuditor`**: scheduled/on-demand audit workflows inspecting operational/memory/security evidence and emitting Shield-signed `_audit` findings (`S-201`).
3. **Brain `_audit` admission**: Brain accepts `_audit` writes only with a valid S-201 signature, so the `_audit` contract is complete in `0.11`. [B-201](../brain/B-201-governed-memory-lifecycle-dualgating-threads-and-linter.md) (`0.12`) adds the Memory Linter as one more Auditor policy.

---

## Tasks in this milestone

### task: worker-testman-evaluation-gates

```yaml
task_ref: worker-testman-evaluation-gates
target: "Implement WorkerTestMan actor supporting deterministic, calibrated LLM-oracle, and hybrid evaluation suites emitting TestRunRecord and EvaluationSummary"
contract_revision: 1
depends_on:
  - W-102
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/testman.py
  - services/worker/src/contextunity/worker/testman/
  - services/worker/tests/test_testman_gates.py
status: planned
invariants:
  - "INV-TESTMAN-EVIDENCE-BOUND"
acceptance_criteria:
  - "GIVEN a candidate and pinned evaluation suite WHEN executed by WorkerTestMan THEN deterministic and oracle scores, pass/fail verdict, and provenance digests persist in TestRunRecord and EvaluationSummary."
  - "GIVEN missing golden suite, oracle timeout, or sandbox failure WHEN evaluated THEN TestMan records fail-closed evaluation failure rather than a partial pass."
subtasks:
  - subtask_ref: testman-models-and-runner
    title: "Define TestRunRecord/EvaluationSummary contracts and deterministic/hybrid TestMan workflow runtime"
  - subtask_ref: testman-calibration-and-fail-tests
    title: "Add tests covering deterministic pass/fail, oracle calibration failure, and PATH L/T parity"
```

### task: worker-auditor-signed-findings

```yaml
task_ref: worker-auditor-signed-findings
target: "Implement WorkerAuditor actor workflows emitting Shield-signed _audit finding envelopes via S-201 without mutating domain state"
contract_revision: 2
depends_on:
  - S-201
  - brain-audit-scope-signed-admission
tags: [default]
scope:
  - services/worker/src/contextunity/worker/auditor/
  - services/worker/tests/test_worker_auditor.py
status: planned
invariants:
  - "INV-AUDITOR-SIGNED-DERIVED-ONLY"
acceptance_criteria:
  - "GIVEN an Auditor workflow run detecting anomalies or drift WHEN emitting findings THEN each finding is signed by Shield (S-201) with exact subject digest and tenant binding."
  - "GIVEN Shield signing unavailable WHEN WorkerAuditor runs THEN unsigned findings are rejected fail-closed and never published as verified _audit evidence."
subtasks:
  - subtask_ref: auditor-workflow-and-signing
    title: "Implement WorkerAuditor actor workflow and Shield signed-finding publication seam"
  - subtask_ref: auditor-fail-closed-tests
    title: "Add tests verifying signed finding emission, tenant isolation, and unsigned-rejection fail-closed"
```

### task: brain-audit-scope-signed-admission

```yaml
task_ref: brain-audit-scope-signed-admission
target: "Make Brain admit writes into the _audit scope only when they carry a valid S-201 signed finding envelope with metadata-only content"
contract_revision: 1
depends_on:
  - S-201:signed-audit-finding-envelope
tags: [default]
scope:
  - services/brain/src/contextunity/brain/audit_scope.py
  - services/brain/src/contextunity/brain/service/handlers/cell_write.py
  - services/brain/tests/test_audit_scope_admission.py
status: planned
invariants:
  - "INV-AUDITOR-SIGNED-DERIVED-ONLY"
acceptance_criteria:
  - "GIVEN a write into _audit WHEN the envelope is unsigned, forged, cross-tenant, or carries raw-evidence fields THEN Brain rejects it; a valid S-201 envelope from WorkerAuditor is stored keyed by subject_tenant_id."
subtasks:
  - subtask_ref: audit-scope-admission-check
    title: "Add the Brain _audit admission check over S-201 envelope verification with rejection tests"
```
