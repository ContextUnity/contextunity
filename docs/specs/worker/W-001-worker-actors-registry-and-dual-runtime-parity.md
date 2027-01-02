---
id: W-001
title: Worker Actors Registry, Durable WorkflowRunRecord, Huey Cron Schedules, and PATH L/T Parity
doc_type: contract
status: planned
services:
- worker
- core
release: '0.7'
depends_on:
- W-002
- B-001
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/worker_records.py
- services/worker/src/contextunity/worker/engines/
- services/worker/src/contextunity/worker/schedules.py
- services/worker/src/contextunity/worker/jobs/workflow_dispatch.py
- services/worker/src/contextunity/worker/config.py
- services/worker/src/contextunity/worker/core/registry.py
- services/worker/src/contextunity/worker/workflow_rpcs.py
- services/worker/src/contextunity/worker/local.py
- services/worker/src/contextunity/worker/service.py
- services/worker/src/contextunity/worker/trace_artifact_archive.py
- services/worker/src/contextunity/worker/server.py
- services/worker/src/contextunity/worker/core/worker.py
- services/worker/src/contextunity/worker/jobs/synapse_aging.py
- services/worker/tests/test_durable_run_record.py
- services/worker/tests/test_server_lifecycle.py
- services/worker/tests/test_worker_registry.py
- services/worker/tests/test_synapse_aging_job.py
- services/worker/tests/test_huey_schedules.py
invariants:
- 'INV-WORKER-DURABLE-RUN-RECORD: PATH L (Huey) and PATH T (Temporal) persist typed WorkflowRunRecord state durably with optimistic CAS version transitions across restarts, record explicit ADR-0008 recovery provenance (resumed_from_interruption, recovery_count, recovery_reason) whenever a run resumes after interruption, zero in-memory-only loss, and zero simulate-success.'
- 'INV-WORKER-INHERITED-KERNEL: All five Worker actor roles (Runner, Strongman, Sandman, TestMan, Auditor) resolve independent C0 worker.<role>.enabled flags over the single inherited Worker execution kernel and closed workflow registry.'
- 'INV-WORKER-HUEY-SCHEDULES: HueyEngine.register_schedules() accepts valid schedule batches and manages an active asyncio cron schedule runner dispatching start_workflow on cron ticks without requiring a Temporal Server.'
- 'INV-SCHEDULE-VALIDATION: Schedule ID validation, crontab parsing, timezone resolution (Europe/Kyiv default), and overlap lock semantics match the platform worker specification.'
---

# Worker Actors Registry, Durable `WorkflowRunRecord`, Huey Cron Schedules, and `PATH L`/`PATH T` Parity

## Outcome and Purpose

Refactor live Worker internals (`engines/huey_engine.py` volatile `self._tasks` dict and hardcoded 2-branch `workflow_dispatch.py`) into the durable, actor-aware foundation for all subsequent Worker workflows (`0.8+`) (including `R-201` durable `RouterGraphDagWorkflow`):

1. **Durable `WorkflowRunRecord` & `HueyEngine` rework**: replace volatile `HueyEngine._tasks` dict with durable SQLite/PostgreSQL run-record persistence, optimistic version transitions, and honest `PATH L`/`PATH T` status/idempotency/cancellation parity.
2. **Five-actor C0 role config (`worker.runner.enabled`, `worker.strongman.enabled`, `worker.sandman.enabled`, `worker.testman.enabled`, `worker.auditor.enabled`) & closed workflow registry**: bind existing trusted workflows (`memory_synthesis`, `embedding_enrichment`) and the scheduled `synapse_aging` workflow (which calls the Brain aging cycle delivered by [B-001](../brain/archive/B-001-brain-phase5-receipts-aging-curation-and-local-embeddings.md)) onto the typed registry.

Runtime correctness fixes for Temporal id reuse, poller health, tenant schedules,
and tenant-scoped sessions land first in [W-002](archive/W-002-worker-runtime-hardening.md) (`0.6`).
3. **Huey Engine periodic cron schedules for `PATH L`**: replace the unimplemented `HueyEngine.register_schedules()` stub with an in-process asyncio cron runner matching Temporal `PATH T` validation, timezone (`Europe/Kyiv` default), and overlap lock semantics.

---

## Tasks in this milestone

### task: durable-workflow-run-record-and-huey-parity

```yaml
task_ref: durable-workflow-run-record-and-huey-parity
target: "Replace in-memory HueyEngine._tasks with durable CAS-versioned WorkflowRunRecord persistence and prove PATH L / PATH T status, cancellation, and idempotency parity"
contract_revision: 3
depends_on:
  - W-002:temporal-id-reuse-and-poller-health
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/worker_records.py
  - services/worker/src/contextunity/worker/engines/
  - services/worker/src/contextunity/worker/local.py
  - services/worker/src/contextunity/worker/service.py
  - services/worker/src/contextunity/worker/trace_artifact_archive.py
  - services/worker/src/contextunity/worker/server.py
  - services/worker/src/contextunity/worker/core/worker.py
  - services/worker/src/contextunity/worker/workflow_rpcs.py
  - services/worker/tests/test_durable_run_record.py
  - services/worker/tests/test_server_lifecycle.py
status: planned
invariants:
  - "INV-WORKER-DURABLE-RUN-RECORD"
acceptance_criteria:
  - "GIVEN a workflow executed on PATH L (HueyEngine) WHEN the Worker process restarts and GetTaskStatus is queried or execution resumes THEN durable WorkflowRunRecord returns the true terminal or active status with optimistic CAS transition safety, sets resumed_from_interruption=true and increments recovery_count with recovery_reason per ADR-0008, and never falls back to 'unknown' or presents recovery as uninterrupted execution."
  - "W4 + AUD-002 U2-054 (huey_engine.py is not Huey: inline execution, non-idempotent, dead get_huey; local/prod parity gap): GIVEN PATH L WHEN a workflow is started twice with one idempotency key THEN it runs once through a real queued executor with durable state, and get_huey is removed or used."
  - "AUD-002 U2-042, U2-045, and Worker side of cross-package U2-012: GIVEN Worker S3 archive key construction, Temporal client initialization under cancellation, or a single Temporal queue poller raising/exiting WHEN exercised THEN path traversal and insecure rediss fallback fail closed, cancelled Temporal init releases its lock cleanly, and sibling pollers are cancelled and awaited before run_workers returns."
subtasks:
  - subtask_ref: workflow-run-record-store
    title: "Add typed CAS-versioned WorkflowRunRecord schema (including ADR-0008 resumed_from_interruption/recovery_count/recovery_reason) and durable SQLite/PostgreSQL status store for PATH L"
  - subtask_ref: path-l-path-t-parity-tests
    title: "Add contract parity tests covering restart durability, ADR-0008 recovery markers, idempotent reattach, and cancellation"
```

### task: worker-actor-config-and-dispatch-registry

> Note: B-001 ships `run_synapse_aging_cycle` as an in-process Brain method with no RPC or SDK call, and Worker cannot import Brain. Plan a Brain RPC and SDK method (or a Brain-side trigger) and admit its Core and Brain paths before building the `synapse_aging` workflow. Production activation also waits for the candidate-selection item in [B-002](../brain/B-002-brain-storage-and-handler-hardening.md).

```yaml
task_ref: worker-actor-config-and-dispatch-registry
target: "Replace hardcoded workflow_dispatch branches with typed 5-actor C0 role config (worker.<role>.enabled) and closed workflow registry"
contract_revision: 3
depends_on:
  - durable-workflow-run-record-and-huey-parity
  - B-001:synapse-q-value-aging
tags: [default]
scope:
  - services/worker/src/contextunity/worker/config.py
  - services/worker/src/contextunity/worker/core/registry.py
  - services/worker/src/contextunity/worker/jobs/workflow_dispatch.py
  - services/worker/src/contextunity/worker/jobs/synapse_aging.py
  - services/worker/tests/test_worker_registry.py
  - services/worker/tests/test_synapse_aging_job.py
status: planned
invariants:
  - "INV-WORKER-INHERITED-KERNEL"
acceptance_criteria:
  - "GIVEN Worker C0 role configuration (worker.runner.enabled, strongman, sandman, testman, auditor) WHEN resolving actor enablement and dispatching registered workflows THEN disabled actors and unknown workflow types fail closed without creating a second job ledger."
  - "GIVEN brain.yml synapses.aging_enabled=true and a registered synapse_aging schedule WHEN it fires THEN the workflow calls the B-001 Brain aging cycle idempotently; with aging disabled it dispatches nothing."
  - "W6 (hard-coded workflow types contradict the Worker AGENTS.md registry invariant): GIVEN workflow_dispatch WHEN inspected THEN every workflow type resolves through the closed registry and no hard-coded type branch remains."
subtasks:
  - subtask_ref: actor-role-config-and-registry
    title: "Define typed C0 actor configuration and closed workflow registration table for all 5 actors"
  - subtask_ref: runner-trusted-workflows-migration
    title: "Bind memory_synthesis and embedding_enrichment onto WorkerRunner registry with parity tests"
```

### task: worker-huey-cron-engine

```yaml
task_ref: worker-huey-cron-engine
target: "Implement in-process asyncio cron schedule registry and ticker in HueyEngine parsing crontabs, enforcing overlap/timezone boundaries, and dispatching registered workflows on schedule"
contract_revision: 3
depends_on:
  - worker-actor-config-and-dispatch-registry
  - W-002:tenant-schedule-reconciliation
tags: [default]
scope:
  - services/worker/src/contextunity/worker/engines/huey_engine.py
  - services/worker/src/contextunity/worker/schedules.py
  - services/worker/tests/test_huey_schedules.py
status: planned
invariants:
  - "INV-WORKER-HUEY-SCHEDULES"
  - "INV-SCHEDULE-VALIDATION"
acceptance_criteria:
  - "GIVEN valid schedule batches registered via HueyEngine.register_schedules() WHEN cron ticks fire in PATH L THEN registered workflows dispatch through run_prepared_workflow respecting Europe/Kyiv default timezone and overlap lock semantics."
  - "GIVEN invalid schedule IDs, malformed crontab expressions, or unknown workflow types WHEN registered THEN HueyEngine rejects fail-closed matching Temporal PATH T validation."
subtasks:
  - subtask_ref: huey-asyncio-cron-runner
    title: "Implement in-process asyncio crontab schedule registry, timezone resolver, overlap locking, and clean shutdown in HueyEngine"
  - subtask_ref: huey-cron-schedule-tests
    title: "Add unit and lifecycle tests proving cron dispatch, overlap protection, invalid schedule rejection, and PATH L/T validation parity"
```
