---
id: W-202
title: Autonomous Candidate Execution (Sandman/TestMan) and Worker Public CLI/SDK Surface
doc_type: contract
status: planned
services:
- worker
- cli
- core
- sdk
release: '0.11'
depends_on:
- W-201
- S-202
- R-301
- P-004
- P-205
guidance:
  hitl: pro
owners:
- packages/core/protos/worker.proto
- packages/sdk/src/contextunity/sdk/clients/worker.py
- packages/cli/src/contextunity/cli/commands/worker.py
- services/worker/src/contextunity/worker/candidates/
- services/worker/src/contextunity/worker/cli.py
- services/worker/tests/test_candidate_pipeline.py
- packages/cli/tests/test_worker_cli.py
invariants:
- 'INV-CANDIDATE-CONSTITUTION-BEFORE-EXECUTION: Autonomous candidates (RouterArchitect/Lab) execute in Sandman/TestMan only when accompanied by a valid, non-expired Shield Constitution verdict (S-202) matching the candidate digest.'
- 'INV-WORKER-PUBLIC-SURFACE-TYPED: Worker gRPC, Core SDK, and CLI surfaces expose typed status, result, and evaluation projections with zero direct database shortcuts or unredacted output.'
---

# Autonomous Candidate Execution (`Sandman`/`TestMan`) and Worker Public CLI/SDK Surface

## Outcome and Purpose

Close the `0.11` Worker execution & operator surface:

1. **Autonomous candidate pipeline (`NeuroPath` checkpoint `testman_evaluated`, type owned by [P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md))**: verify Shield Constitution verdict (`S-202`), run candidate inside `WorkerSandman` (`W-102`), evaluate via `WorkerTestMan` (`W-201`), and return immutable evidence bundles for Review Queues. The pipeline ends with the evidence bundle; it does not wait for a human decision (`BKL-WORKER-002` stays deferred).
2. **Public Worker SDK & CLI surface**: typed `contextunity worker status|runs|evaluations|cancel` commands and Core SDK wrappers with full `PATH L`/`PATH T` parity.

---

## Tasks in this milestone

### task: lab-candidate-sandman-testman-pipeline

```yaml
task_ref: lab-candidate-sandman-testman-pipeline
target: "Wire end-to-end execution of Shield-classified autonomous candidates through WorkerSandman and WorkerTestMan producing review-ready evidence bundles"
contract_revision: 2
depends_on:
  - W-201
  - S-202
  - R-301
  - P-004:neuropath-and-orchestration-contract-models
tags: [default]
scope:
  - services/worker/src/contextunity/worker/candidates/
  - services/worker/tests/test_candidate_pipeline.py
status: planned
invariants:
  - "INV-CANDIDATE-CONSTITUTION-BEFORE-EXECUTION"
acceptance_criteria:
  - "GIVEN a candidate with a valid Shield allow_sandbox verdict WHEN dispatched to Worker THEN Sandman executes and TestMan evaluates it into an immutable evidence bundle."
  - "GIVEN a candidate with missing, expired, digest-mismatched, require_human_review (unapproved), or deny verdict WHEN dispatched THEN Worker rejects fail-closed with zero sandbox execution."
subtasks:
  - subtask_ref: candidate-verdict-verifier-and-pipeline
    title: "Verify S-202 signed verdict before chaining Sandman execution and TestMan evaluation"
  - subtask_ref: candidate-pipeline-tests
    title: "Add positive and fail-closed verdict rejection tests for candidate execution"
```

### task: worker-grpc-sdk-cli-surface

```yaml
task_ref: worker-grpc-sdk-cli-surface
target: "Deliver typed Worker gRPC/SDK queries and contextunity worker CLI subcommands for runs, actor health, and TestMan evaluation summaries"
contract_revision: 2
depends_on:
  - lab-candidate-sandman-testman-pipeline
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/core/protos/worker.proto
  - packages/sdk/src/contextunity/sdk/clients/worker.py
  - packages/cli/src/contextunity/cli/commands/worker.py
  - services/worker/src/contextunity/worker/cli.py
  - packages/cli/tests/test_worker_cli.py
status: planned
invariants:
  - "INV-WORKER-PUBLIC-SURFACE-TYPED"
acceptance_criteria:
  - "GIVEN completed and active Worker runs across PATH L or PATH T WHEN inspected via Core SDK or contextunity worker CLI THEN typed WorkflowRunRecord and EvaluationSummary projections render cleanly with tenant/project enforcement."
subtasks:
  - subtask_ref: worker-sdk-and-cli-commands
    title: "Add typed Worker SDK client queries and contextunity worker CLI commands"
  - subtask_ref: worker-surface-contract-tests
    title: "Add CLI and SDK contract tests covering allow, tenant denial, and PATH L/T parity"
```
