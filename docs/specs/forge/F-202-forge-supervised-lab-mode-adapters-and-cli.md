---
id: F-202
title: Forge Supervised Lab Mode, Procedure-to-Workflow Candidate Loop, HITL Policy Sync, and Forge CLI
doc_type: contract
status: planned
services:
- forge
- cli
- worker
- sdk
release: '0.13'
depends_on:
- F-201
- W-202
- S-201
- B-202
- P-004
- P-205
guidance:
  hitl: pro
owners:
- services/forge/src/contextunity/forge/lab/
- services/forge/src/contextunity/forge/cli/
- services/forge/src/contextunity/forge/sync/
- services/forge/src/contextunity/forge/dashboard/
- services/worker/src/contextunity/worker/jobs/policy_sync.py
- packages/cli/src/contextunity/cli/commands/forge.py
- services/forge/tests/test_forge_lab_mode.py
- packages/cli/tests/test_forge_cli.py
- services/forge/tests/test_forge_cli.py
- packages/sdk/src/contextunity/sdk/clients/forge.py
- services/forge/tests/test_hitl_policy_sync.py
- services/worker/tests/test_policy_sync_job.py
invariants:
- 'INV-FORGE-SYNC-STATELESS: Forge sync and Lab modules hold no durable state; manifest-diff submissions and approvals are Brain review items (F-201), and activation runs as a Worker policy_sync workflow whose state is its WorkflowRunRecord.'
- 'INV-FORGE-LAB-COMPOSES-ONLY: Forge Lab Mode composes B-101 Headless Lab reads, R-301 RouterArchitect candidates (including manifest/template diffs synthesized from governed Procedure BrainEngrams or UDB cases), W-202 Sandman/TestMan execution, and F-201 Review Queues without becoming a loop runtime or autonomous merger.'
- 'INV-LAB-ADAPTER-SCOPED: External coding-agent adapters (such as pi-coding-agent) execute strictly within attenuated ContextToken scopes and confined worktree boundaries with zero direct DB or secret access.'
- 'INV-HITL-POLICY-AND-CANDIDATE-SYNC: Project-manifest, graph-template, and security-policy deltas submitted from CI/CD or Lab Mode enter F-201 Review Queues (verifying NeuroPath S-202 Constitution + W-202 TestMan receipts when agent-generated) for explicit human approval before invoking Shield SyncProjectPolicy and Router RegisterManifest; CI runners and Lab agents never hold raw Shield admin keys.'
- 'INV-FORGE-SYNC-AUDITED: Every manifest diff submission, human approval/rejection, and downstream Shield/Router activation emits immutable review receipts, ActivationReceipts, and Shield SecurityAuditRecords.'
---

# Forge Supervised Lab Mode, Procedure-to-Workflow Candidate Loop, HITL Policy Sync, and Forge CLI

## Outcome and Purpose

This milestone ships in `0.13`, after [B-202](../brain/B-202-contextrank-procedures-eval-governance-and-cli.md)
delivers governed durable `Procedure BrainEngrams`, because Lab Mode turns those
procedures into candidates. `ActivationReceipt` and the `NeuroPath` receipts
are the Core types owned by [P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md).
Human approval is a Brain review decision; approval starts the Worker
`policy_sync` workflow, so no workflow parks waiting for input
(`BKL-WORKER-002` stays deferred).

Close `CP-8B` and the governed workflow-evolution / CI registration pipeline: compose Headless Lab (`B-101`), `RouterArchitect` (`R-301`), `Constitution` + `Sandman`/`TestMan` (`W-202`), and Review Queues (`F-201`) inside Forge Lab Mode so supervised agents can turn repeated procedures (`Procedure BrainEngrams`) or recurring `UDB` faults into tested manifest/graph/adapter candidate diffs, deliver the canonical `contextunity forge status|docs|review|lab` CLI, and gate CI/CD and Lab candidate diffs behind `F-201` explicit human approval before Worker-orchestrated atomic sync into Shield and Router with signed `ActivationReceipt` and `SecurityAuditRecord` trails.

---

## Tasks in this milestone

### task: forge-lab-mode-workspace-and-agent-adapters

```yaml
task_ref: forge-lab-mode-workspace-and-agent-adapters
target: "Compose supervised Forge Lab Mode workspace, procedure-to-workflow candidate packaging, and bounded external coding-agent adapter contract (including pi-coding-agent)"
contract_revision: 3
depends_on:
  - F-201
  - W-202
  - B-202:procedure-promotion-immune-recall-and-eval-governance
tags: [default]
scope:
  - services/forge/src/contextunity/forge/lab/
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_forge_lab_mode.py
status: planned
invariants:
  - "INV-FORGE-LAB-COMPOSES-ONLY"
  - "INV-LAB-ADAPTER-SCOPED"
acceptance_criteria:
  - "GIVEN a supervised Lab Mode session grounded in a blueprint, UDB DebugCase, or Procedure BrainEngram WHEN generating and verifying a workflow/adapter candidate THEN reads go through B-101, proposals through R-301, execution/eval through S-202 + W-202 Sandman/TestMan, and human review through F-201 with Execution Trace and UDB linkage."
  - "GIVEN an adapter attempting unscoped writes, direct DB access, or self-approval WHEN invoked THEN it fails closed."
subtasks:
  - subtask_ref: lab-mode-workspace-and-procedure-candidate-bridge
    title: "Compose Headless Lab, RouterArchitect, Sandman/TestMan, and Review Queue into Forge Lab workspace supporting Procedure/UDB-grounded manifest/adapter candidates"
  - subtask_ref: bounded-coding-agent-adapter-contract
    title: "Implement scoped coding-agent adapter contract (including pi-coding-agent) with worktree/token confinement tests"
```

### task: forge-cli-surface

```yaml
task_ref: forge-cli-surface
target: "Deliver canonical contextunity forge status|docs|review|lab CLI commands mapped strictly to typed Forge APIs"
contract_revision: 2
depends_on:
  - forge-lab-mode-workspace-and-agent-adapters
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/commands/forge.py
  - services/forge/src/contextunity/forge/cli/
  - packages/cli/tests/test_forge_cli.py
  - services/forge/tests/test_forge_cli.py
status: planned
invariants:
  - "INV-FORGE-LAB-COMPOSES-ONLY"
acceptance_criteria:
  - "GIVEN operator CLI invocations of contextunity forge status, docs, review, and lab WHEN executed locally or remotely THEN commands validate capabilities via CommandContract and call typed Forge APIs with zero direct DB access."
subtasks:
  - subtask_ref: forge-cli-commands
    title: "Add contextunity forge status|docs|review|lab CLI subcommands with CommandContract capability declarations"
  - subtask_ref: forge-cli-parity-tests
    title: "Add local/remote CLI tests covering auth, fail-closed denials, and end-to-end Forge -> TestMan -> _doc trace path"
```

### task: manifest-diff-ingestion-and-hitl-approval-sync

```yaml
task_ref: manifest-diff-ingestion-and-hitl-approval-sync
target: "Build Forge CI + Lab candidate manifest diff API, NeuroPath receipt check, F-201 Review Queue HITL gate, and Worker-orchestrated Shield/Router activation sync"
contract_revision: 3
depends_on:
  - forge-cli-surface
  - S-201
  - P-004:neuropath-and-orchestration-contract-models
tags: [default]
scope:
  - packages/sdk/src/contextunity/sdk/clients/forge.py
  - services/forge/src/contextunity/forge/sync/
  - services/worker/src/contextunity/worker/jobs/policy_sync.py
  - services/forge/tests/test_hitl_policy_sync.py
  - services/worker/tests/test_policy_sync_job.py
status: planned
invariants:
  - "INV-HITL-POLICY-AND-CANDIDATE-SYNC"
  - "INV-FORGE-SYNC-AUDITED"
  - "INV-FORGE-SYNC-STATELESS"
acceptance_criteria:
  - "GIVEN a pending manifest-diff submission WHEN Forge restarts THEN the submission is read back as a Brain review item and no Forge-local file or table holds it."
  - "GIVEN a CI manifest submission or Lab-generated workflow diff (with verified S-202 Constitution and W-202 TestMan NeuroPath receipts) WHEN ingested by Forge THEN Forge computes a deterministic security/graph diff, gates behind an F-201 human review item, and upon explicit human approval syncs Shield/Router via Worker and records an ActivationReceipt + SecurityAuditRecord."
  - "GIVEN a rejected, unapproved, tampered, or missing-NeuroPath candidate submission WHEN evaluated THEN zero Shield or Router mutations occur."
subtasks:
  - subtask_ref: forge-manifest-and-neuropath-diff-api
    title: "Add authenticated Forge CI/Lab manifest ingestion, NeuroPath receipt verifier, and deterministic security/graph diff generator"
  - subtask_ref: hitl-review-to-shield-router-sync
    title: "Wire F-201 human approval to audited Worker sync into Shield and Router emitting ActivationReceipt with fail-closed negative tests"
```
