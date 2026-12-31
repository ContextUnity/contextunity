---
id: W-101
title: WorkerStrongman Heavy-Job Budgets, Cancellation, and Encrypted Output
doc_type: contract
status: planned
services:
- worker
release: '0.10'
depends_on:
- W-001
- S-101
guidance:
  hitl: pro
owners:
- services/worker/src/contextunity/worker/strongman/
- services/worker/tests/test_strongman_budgets.py
- services/worker/tests/test_strongman_encrypted_output.py
invariants:
- 'INV-STRONGMAN-RESOURCE-BUDGETS: Every Strongman heavy job enforces bounded CPU, RAM, GPU, and wall-clock timeout ceilings with cooperative cancellation and deterministic terminal status.'
- 'INV-STRONGMAN-ENCRYPTED-OUTPUT: External heavy-job outputs cross the storage boundary strictly via S-101 Effect Authorization and ADR-0015 EncryptedExternalObjectRef with zero plaintext external writes.'
---

# `WorkerStrongman` Heavy-Job Budgets, Cancellation, and Encrypted Output

## Outcome and Purpose

Implement the `WorkerStrongman` actor over `W-001` and `S-101` for bounded heavy compute/batch jobs with explicit resource ceilings, cancellation propagation, and encrypted-only external output delivery.

---

## Tasks in this milestone

### task: strongman-budget-and-cancellation-runtime

```yaml
task_ref: strongman-budget-and-cancellation-runtime
target: "Implement WorkerStrongman actor runtime with CPU/RAM/GPU/timeout budgets, cooperative cancellation, and PATH L/T parity"
contract_revision: 1
depends_on:
  - W-001
tags: [default]
scope:
  - services/worker/src/contextunity/worker/strongman/
  - services/worker/tests/test_strongman_budgets.py
status: planned
invariants:
  - "INV-STRONGMAN-RESOURCE-BUDGETS"
acceptance_criteria:
  - "GIVEN a Strongman job exceeding its configured timeout or memory ceiling or receiving cancellation WHEN executed THEN execution terminates cleanly and records terminal budget_exceeded/cancelled status in WorkflowRunRecord."
subtasks:
  - subtask_ref: strongman-contracts-and-runner
    title: "Define Strongman job contracts, resource ceiling enforcement, and cancellation hooks"
  - subtask_ref: strongman-budget-tests
    title: "Add unit and PATH L/T tests proving budget enforcement, cancellation, and gate-off rejection"
```

### task: strongman-encrypted-external-output

```yaml
task_ref: strongman-encrypted-external-output
target: "Wire Strongman large-artifact output path through S-101 Effect Authorization and ADR-0015 EncryptedExternalObjectRef"
contract_revision: 1
depends_on:
  - strongman-budget-and-cancellation-runtime
  - S-101
tags: [default]
scope:
  - services/worker/src/contextunity/worker/strongman/
  - services/worker/tests/test_strongman_encrypted_output.py
status: planned
invariants:
  - "INV-STRONGMAN-ENCRYPTED-OUTPUT"
acceptance_criteria:
  - "GIVEN a Strongman job producing an external artifact WHEN Shield EffectAuthorization approves THEN only ciphertext is uploaded and the signed EncryptedExternalObjectRef is recorded; denied/unavailable Shield proves zero external writes."
subtasks:
  - subtask_ref: strongman-offload-wiring
    title: "Connect Strongman output publishing to the S-101 authorized ciphertext I/O adapter"
  - subtask_ref: strongman-offload-deny-tests
    title: "Add tests proving encrypted upload on allow and zero provider calls on deny/unavailable"
```
