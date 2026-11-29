---
id: W-201
title: "WorkerTestMan Evaluation Gates and WorkerAuditor Signed Findings"
doc_type: contract
status: planned
services:
  - worker
  - shield
  - core
release: "0.11"
owners:
  - packages/core/src/contextunity/core/sdk/testman.py
  - services/worker/src/contextunity/worker/testman/
  - services/worker/src/contextunity/worker/auditor/
depends_on:
  - W-102
  - S-201
invariants:
  - "INV-TESTMAN-EVIDENCE-BOUND: TestMan emits typed TestRunRecord and EvaluationSummary bound to exact candidate/suite/golden digests and never fabricates passing scores when deterministic or oracle checks are skipped."
  - "INV-AUDITOR-SIGNED-DERIVED-ONLY: WorkerAuditor publishes strictly Shield-signed _audit finding envelopes (S-201) without mutating domain records or self-approving remediations."
---

# `WorkerTestMan` Evaluation Gates and `WorkerAuditor` Signed Findings

## Outcome and Purpose

Implement the two verification/assurance actors in `0.11`:

1. **`WorkerTestMan`**: deterministic, neural/LLM-oracle (calibrated), and hybrid evaluation suites executing safely over `WorkerSandman`, producing `TestRunRecord` and `EvaluationSummary` consumed by Lab Mode, Governance, and Forge Evaluation views.
2. **`WorkerAuditor`**: scheduled/on-demand audit workflows inspecting operational/memory/security evidence and emitting Shield-signed `_audit` findings (`S-201`).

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
contract_revision: 1
depends_on:
  - S-201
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
