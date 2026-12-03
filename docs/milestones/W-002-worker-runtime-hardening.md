---
id: W-002
title: "Worker Runtime Hardening: Workflow-Id Reuse, Poller Health, Tenant Schedule Reconciliation, and Tenant-Scoped Worker Sessions"
doc_type: contract
status: planned
services:
  - worker
release: "0.6"
owners:
  - services/worker/src/contextunity/worker/engines/temporal_engine.py
  - services/worker/src/contextunity/worker/server.py
  - services/worker/src/contextunity/worker/schedules.py
  - services/worker/src/contextunity/worker/core/brain_token.py
depends_on: []
invariants:
  - "INV-WORKER-RUN-ONCE: A workflow id completes at most once per idempotency key; restarting a completed workflow id is rejected unless the caller requests a new run explicitly."
  - "INV-WORKER-HONEST-HEALTH: Worker health reports unhealthy when the poller task has stopped or failed."
  - "INV-WORKER-SCHEDULE-RECONCILED: Tenant schedules enforce a minimum cron interval, skip or buffer overlapping runs per declared policy, honor the declared task queue, and reconcile removals; a failed registration releases its mutex."
  - "INV-WORKER-SESSION-TENANT-SCOPED: Every Worker-issued Shield session covers exactly the tenant of the job it serves."
---

# Worker Runtime Hardening

## Outcome and Purpose

Close the non-critical Worker findings from the 2026-12-03 audit (`W1`–`W3`,
`W5`, `W7`) in `0.6`, before [W-001](W-001-worker-actors-registry-and-dual-runtime-parity.md)
reworks the engines and registry in `0.7`. `W4` and `W6` (Huey engine and
hard-coded workflow types) are admitted into W-001, and `W8` (`ExecuteCode`)
into [W-102](W-102-worker-sandman-ephemeral-sandbox.md), which own those seams.

The 2026-12-03 Temporal hotfix (audit `C3`: `core/temporal_client.py` TLS and the
orchestrator workflows on the platform queue) touches the same runtime. Re-verify
`engines/temporal_engine.py` and `server.py` before the first claim; this
milestone does not re-admit that fix.

Authority: [ADR-0016](../adr/0016-bounded-graph-run-and-durable-goal-workflow.md),
[worker temporal](../architecture/worker-temporal.md).

---

## Tasks in this milestone

### task: temporal-id-reuse-and-poller-health

```yaml
task_ref: temporal-id-reuse-and-poller-health
target: "Set an explicit workflow id reuse policy on Temporal starts and tie Worker health to the poller task lifecycle"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/worker/src/contextunity/worker/engines/temporal_engine.py
  - services/worker/src/contextunity/worker/server.py
  - services/worker/tests/test_temporal_engine.py
status: planned
invariants:
  - "INV-WORKER-RUN-ONCE"
  - "INV-WORKER-HONEST-HEALTH"
acceptance_criteria:
  - "W1 (engines/temporal_engine.py:91-107 has no id_reuse_policy): GIVEN a completed workflow id WHEN the same start request is replayed THEN Temporal rejects the duplicate and the original result is returned."
  - "W2 (server.py:78-98 poller task fire-and-forget): GIVEN the poller task raises or exits WHEN health is queried THEN Worker reports NOT_SERVING and logs the failure."
```

### task: tenant-schedule-reconciliation

```yaml
task_ref: tenant-schedule-reconciliation
target: "Enforce a cron floor, declared overlap policy, declared task queue, and removal reconciliation for tenant schedules, and release the registration mutex on error"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/worker/src/contextunity/worker/schedules.py
  - services/worker/tests/test_schedules.py
status: planned
invariants:
  - "INV-WORKER-SCHEDULE-RECONCILED"
acceptance_criteria:
  - "W3 (tenant schedules: no cron floor, ALLOW_ALL overlap, removals never reconciled, task_queue ignored): GIVEN a schedule batch with a sub-minimum interval WHEN registered THEN it is rejected; overlap defaults to SKIP; the declared task_queue is used; a schedule absent from the new batch is deleted."
  - "W5 (schedule registration mutex sticky forever on error): GIVEN a registration that raises WHEN the next registration runs THEN the mutex is free and the registration proceeds."
```

### task: tenant-scoped-worker-sessions

```yaml
task_ref: tenant-scoped-worker-sessions
target: "Issue Worker Shield sessions per job tenant instead of one session covering all tenants"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/worker/src/contextunity/worker/core/brain_token.py
  - services/worker/tests/test_brain_token.py
status: planned
invariants:
  - "INV-WORKER-SESSION-TENANT-SCOPED"
acceptance_criteria:
  - "W7 (core/brain_token.py:124-162: Shield-mode Worker session covers all tenants, so Router rejects it with 'multiple allowed_tenants'): GIVEN Shield mode WHEN Worker calls Router or Brain for a job of tenant T THEN the session token allows exactly T and Router accepts it."
```
