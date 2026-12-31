---
id: W-002
title: 'Worker Runtime Hardening: Workflow-Id Reuse, Poller Health, Tenant Schedule Reconciliation, and Tenant-Scoped Worker Sessions'
doc_type: contract
status: completed
services:
- core
- router
- worker
release: '0.6'
owners:
- services/worker/src/contextunity/worker/engines/temporal_engine.py
- services/worker/src/contextunity/worker/server.py
- services/worker/src/contextunity/worker/schedules.py
- services/worker/src/contextunity/worker/core/brain_token.py
- packages/core/src/contextunity/core/sdk/bootstrap/client.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py
depends_on: []
invariants:
- 'INV-WORKER-RUN-ONCE: A workflow id completes at most once per idempotency key; restarting a completed workflow id is rejected unless the caller requests a new run explicitly.'
- 'INV-WORKER-HONEST-HEALTH: Worker health reports unhealthy when the poller task has stopped or failed.'
- 'INV-WORKER-SCHEDULE-RECONCILED: Tenant schedules enforce a minimum cron interval, skip or buffer overlapping runs per declared policy, accept an optional task queue only when it equals the registered workflow queue, delete schedules only under an explicit replace batch (upsert, the default, never deletes), and release the registration mutex on every exit path.'
- 'INV-WORKER-SCHEDULE-CALLERS: Manifest bootstrap sends the project''s full schedule set, including an empty set, as a replace batch using the Worker schedule wire keys; platform tools send upsert batches without a fabricated task queue.'
- 'INV-WORKER-SESSION-TENANT-SCOPED: Every Worker-issued Shield session covers exactly the tenant of the job it serves.'
closure:
  status: completed
  closed_at: 2026-12-03T17:16:51.659Z
  target_base: main
  target_base_commit: 860e87dac74e569a650f7007c998b9d85b819eb8
  task_receipts:
    schedule-registration-callers:
      run_id: W-002-20261203093350-1929352-1
      node_cursor: root:schedule-registration-callers.deliver
      gate_id: deliver
      worker_id: w002-codex-reviewer4-schedule-registration-callers
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 4c37b5aefd56cad808f834db35c91d4fc13d943d
      committed_oid: 3b4f73c2eff6a14b0069e3bf9693383b8aba7b1d
      accepted_at: 2026-12-03T16:31:40.985Z
      rollup:
        verified_invariants:
          applicable:
          - INV-WORKER-SCHEDULE-CALLERS
          verified: []
    temporal-id-reuse-and-poller-health:
      run_id: W-002-20261203093350-1929352-1
      node_cursor: root:temporal-id-reuse-and-poller-health.deliver
      gate_id: deliver
      worker_id: w002-codex-reviewer3-temporal-id-reuse-and-poller-health
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 658baa91c83780fc93403aad0dbf5136f44f4fbe
      committed_oid: ff591d1694c1cbcda92b7968847f14c75e752280
      accepted_at: 2026-12-03T15:59:04.104Z
      rollup:
        verified_invariants:
          applicable:
          - INV-WORKER-RUN-ONCE
          - INV-WORKER-HONEST-HEALTH
          verified: []
    tenant-schedule-reconciliation:
      run_id: W-002-20261203093350-1929352-1
      node_cursor: root:tenant-schedule-reconciliation.deliver
      gate_id: deliver
      worker_id: w002-codex-reviewer3-tenant-schedule-reconciliation
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 88ac1a6e1ec33665d647770b7d21d4d3122740b4
      committed_oid: 80dc4a45f694422022775ed2079619009fe4781d
      accepted_at: 2026-12-03T17:07:14.238Z
      rollup:
        verified_invariants:
          applicable:
          - INV-WORKER-SCHEDULE-RECONCILED
          verified: []
    tenant-scoped-worker-sessions:
      run_id: W-002-20261203093350-1929352-1
      node_cursor: root:tenant-scoped-worker-sessions.deliver
      gate_id: deliver
      worker_id: w002-codex-reviewer-tenant-scoped-worker-sessions
      claim_revision: 1
      contract_revision: 2
      candidate_tree: 2db7159c3cb0b3973f85219663fc2e8f6037b887
      committed_oid: d60ca396dd01c84f75ad9e4d00297c45bf67ed04
      accepted_at: 2026-12-03T15:48:09.833Z
      rollup:
        verified_invariants:
          applicable:
          - INV-WORKER-SESSION-TENANT-SCOPED
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-WORKER-RUN-ONCE
      - INV-WORKER-HONEST-HEALTH
      - INV-WORKER-SCHEDULE-RECONCILED
      - INV-WORKER-SESSION-TENANT-SCOPED
      - INV-WORKER-SCHEDULE-CALLERS
      verified: []
    decisions:
    - |-
      W-002 blueprint decisions (architect w002-architect):
      D1 Waves: wave1 = {temporal-id-reuse-and-poller-health, tenant-scoped-worker-sessions} (disjoint scopes); wave2 = tenant-schedule-reconciliation, sequenced after temporal-id-reuse-and-poller-health because the batch/lock orchestration it must change lives in TemporalEngine.register_schedules (engines/temporal_engine.py) and its lock tests live in tests/test_temporal_engine.py, both shared with task 1. Required scope extensions: task1 += services/worker/tests/test_server_lifecycle.py, docs/architecture/worker-temporal.md; task2 += engines/temporal_engine.py, tests/test_temporal_engine.py, tests/integration/worker/temporal/test_temporal_engine_live.py, services/worker/README.md, docs/architecture/worker-temporal.md, docs/runbooks/worker-operations.md; task3 += docs/architecture/security-model.md.
      D2 W1: TemporalEngine.start_workflow sets an explicit reject-duplicate workflow id reuse policy; the existing WorkflowAlreadyStartedError branch stays the single reattach path and reports the original run identity (never a fresh start). No 'new run' override is added (YAGNI; no caller).
      D3 W2: server.serve supervises the poller task; any poller exit other than shutdown cancellation logs the failure and flips the standard gRPC health (runtime_handle.health) to NOT_SERVING. No core grpc_utils/service_health changes.
      D4 W3: schedules.py stays the engine-neutral schedule validation owner (W-001 Huey cron depends on it): ScheduleConfig gains a closed overlap policy (skip default, buffer_one) and schedule_config_from_wire enforces a module-constant 5-minute cron floor, fail-closed on unparseable/sub-floor expressions, reusing the installed huey crontab evaluator rather than a new parser. Declared task_queue is honored by requiring it to equal the registered workflow's queue (mismatch = WorkerValidationError) instead of being silently overridden; Workers poll only registered queues, so an arbitrary queue would never run. A non-empty batch is the declarative desired set for (tenant, project): schedules under the tenant:project: prefix absent from the batch are deleted under the registration lock; the reserved lock namespace is never listed as a target. Empty batch stays a validation-only no-op (no wipe).
      D5 W5: the registration lock is released on every exit path (success, validation, backend error, rollback failure, cancellation) via one non-retried delete; the deliberate 'lock retained on uncertain state' contract is retired because declarative reconciliation converges partial state on the next registration. Best-effort rollback of newly created schedules is kept. README/runbook text describing lock retention is rewritten.
      D6 W7: brain_token caches one Worker signing backend per job tenant; create_brain_client/create_router_client require exactly one tenant within configured Worker scope (bound_worker_tenant) and fail closed otherwise; Shield sessions request allowed_tenants=(tenant,). Factory signatures unchanged so jobs/* callers (already single-tenant) are not edited.
      Deferred (non-blocking, owner outside W-002): (a) core manifest WorkerSchedule wire keys {id, workflow_type, cron, timezone} do not match Worker's {schedule_id, workflow_name, task_queue, cron} contract, and bootstrap skips empty schedule sets so the last manifest schedule is never reconciled away -> core/W-001; (b) Router platform tool worker_register_schedules sends task_queue '{tenant}-tasks' and project_id=tenant_id single-schedule batches, which D4 will reject (queue mismatch) and, if fixed, would replace sibling schedules -> Router follow-up.
    - 'USER DECISION on blocker #31: option A. (1) Add optional RegisterSchedules JSON payload key mode = upsert (default) | replace (closed set; no proto/manifest schema change). Manifest bootstrap sends replace; Router tool worker_register_schedules omits mode and can never delete. (2) Worker: task_queue optional (absent = registered workflow queue; present must equal it, else reject); Router tool stops sending {tenant}-tasks. (3) Fix in this run: core manifest bootstrap maps manifest schedule keys to exactly the keys the Worker reads, and must NOT skip empty schedule lists -> bootstrap sends replace with an empty set so removing the last manifest schedule removes it. With mode=replace an empty batch deletes everything under the tenant:project prefix (supersedes D4 ''empty batch deletes nothing'' for replace; upsert never deletes). (4) Amend W-002 spec: services += router, core; add a new task (within 1-5 task limit) for payload mode + core key mapping/empty-list fix + Router tool fix. Resolves #27/#31.'
    - |-
      W-002 blueprint revision (architect w002-architect) implementing user decision #37 (option A) for finding #27; supersedes #19 D1, D4 and the #21 deferrals; #19 D2, D3, D5, D6 stand.
      Spec amended in the run worktree (acdd validate green; acdd sync added task:schedule-registration-callers): services += core, router; new invariant INV-WORKER-SCHEDULE-CALLERS; INV-WORKER-SCHEDULE-RECONCILED reworded; W3 AC rewritten; task scopes now list every path formerly flagged as extend-scope.
      D1' Waves: wave 1 = temporal-id-reuse-and-poller-health, tenant-scoped-worker-sessions, schedule-registration-callers (three disjoint scopes: worker temporal/server; worker brain_token; core bootstrap/generators + Router tool). Wave 2 = tenant-schedule-reconciliation (depends_on temporal-id-reuse-and-poller-health; shares temporal_engine.py, test_temporal_engine.py and worker-temporal.md). schedule-registration-callers codes against the wire contract fixed in the spec, so it has no build-order dependency on the Worker task; end-to-end proof is the in-process RegisterSchedules test owned by tenant-schedule-reconciliation.
      D4' Wire contract (RegisterSchedules JSON payload only; no proto or manifest schema change): optional top-level 'mode', a closed choice of upsert (default when absent) or replace, unknown value rejected. The Worker service handler parses it and passes a typed mode through BaseTaskEngine.register_schedules to the engines (Huey only widens its signature and keeps its fail-closed non-empty behaviour, W-001 owns the rest). Schedule entry keys are schedule_id, workflow_name, cron, and optional task_queue, timezone, overlap, args, description. Absent task_queue resolves to the registered workflow queue; a present task_queue must equal it. timezone is applied as the Temporal schedule time zone and validated fail-closed against the stdlib zone database, so the manifest's required timezone is honoured instead of dropped. Cron floor (5 minutes, huey crontab evaluator) and overlap policy (skip default, buffer_one) are unchanged from D4.
      D4'' Reconciliation: replace deletes every tenant:project: schedule absent from the batch, including all of them for an empty batch, with one list pass under the registration lock, never touching the lock namespace. upsert never deletes. This supersedes the D4 rule 'empty batch deletes nothing'. The lock is still released on every exit path (D5).
      D7 Callers: core manifest generator (generate_worker_bindings) is the one place manifest schedule keys map to the Worker wire keys (id->schedule_id, workflow_type->workflow_name, cron, timezone; no task_queue). The bootstrap client sends mode=replace. Both bootstrap loops (sync and async) call RegisterSchedules whenever the worker section is enabled, including with zero schedules; a disabled worker section makes no call. The Router worker_register_schedules tool omits task_queue and mode, so it stays a non-destructive upsert. WorkerClient.register_schedules is unchanged: no caller needs replace through it.
    - 'W-002 blueprint revision 3 (architect w002-architect) for finding #52; amends #41, all other #41/#19 decisions stand. (1) create_schedule has three production callers: TemporalEngine.register_schedules and both run_workers startup schedules in services/worker/src/contextunity/worker/core/worker.py (embedding-enrichment and memory-synthesis, overlap_skip=True). tenant-schedule-reconciliation now admits core/worker.py and tests/test_temporal_runner.py and migrates both startup calls to the typed overlap policy, keeping SKIP. No compatibility shim for overlap_skip; the live-test fakes in test_temporal_engine_live.py are already in scope. (2) tenant-schedule-reconciliation depends_on = [temporal-id-reuse-and-poller-health, schedule-registration-callers], so the producer integrates before the consumer and its in-process proof. The spec is amended (contract_revision 3), acdd validate is green and acdd sync applied. Waves: W0 = schedule-registration-callers, temporal-id-reuse-and-poller-health, tenant-scoped-worker-sessions; W1 = tenant-schedule-reconciliation. Its max_net_loc goes 320 -> 340.'
    - 'Coordinator triage of findings #70/#72/#74 (schedule-registration-callers.review escalated 3/3): reproduced as a reviewer-sandbox artifact, not a code defect. A minimal script (asyncio.run + asyncio.to_thread) hangs at executor shutdown under ''codex sandbox'' with sandbox_mode=workspace-write (exit 124), passes on host and passes under the same sandbox with sandbox_workspace_write.network_access=true (seccomp network filter breaks asyncio cross-thread self-pipe wakeups). The async bootstrap tests pass in ~1s on host. Action: reopen the review gate and retry once with a fresh Codex reviewer running with network_access=true so async tests can be evaluated.'
    deferred_findings:
    - 'Deferred from W-002 blueprint (see decision #19): (a) owner core/W-001: manifest WorkerSchedule wire keys {id, workflow_type, cron, timezone} mismatch Worker schedule_config_from_wire {schedule_id, workflow_name, task_queue, cron}; bootstrap skips empty schedule sets so removing the last schedule never reconciles. (b) owner Router: platform tool worker_register_schedules sends task_queue ''{tenant}-tasks'' (rejected after W-002 queue validation) and single-schedule batches under project_id=tenant_id (declarative replace would delete siblings).'
  metrics_summary:
    decisions_count: 5
    deferred_findings_count: 1
    failed_traces: 3
    passed_traces: 26
    task_receipts_count: 4
    tasks_cancelled: 0
    tasks_completed: 4
    tasks_total: 4
    total_claims: 34
    total_review_cycles: 6
    total_traces: 31
---

# Worker Runtime Hardening

## Outcome and Purpose

Close the non-critical Worker findings from the 2026-12-03 audit (`W1`–`W3`,
`W5`, `W7`) in `0.6`, before [W-001](../W-001-worker-actors-registry-and-dual-runtime-parity.md)
reworks the engines and registry in `0.7`. `W4` and `W6` (Huey engine and
hard-coded workflow types) are admitted into W-001, and `W8` (`ExecuteCode`)
into [W-102](../W-102-worker-sandman-ephemeral-sandbox.md), which own those seams.

The 2026-12-03 Temporal hotfix (audit `C3`: `core/temporal_client.py` TLS and the
orchestrator workflows on the platform queue) touches the same runtime. Re-verify
`engines/temporal_engine.py` and `server.py` before the first claim; this
milestone does not re-admit that fix.

Schedule reconciliation needs working callers. Manifest bootstrap (core) and
the Router `worker_register_schedules` platform tool are admitted here so that
removal happens only under an explicit `replace` batch from bootstrap, and the
Router tool stays a non-destructive upsert.

Authority: [ADR-0016](../../../adr/0016-bounded-graph-run-and-durable-goal-workflow.md),
[worker temporal](../../../architecture/worker-temporal.md).

---

## Tasks in this milestone

### task: temporal-id-reuse-and-poller-health

```yaml
task_ref: temporal-id-reuse-and-poller-health
target: Set an explicit workflow id reuse policy on Temporal starts and tie Worker health to the poller task lifecycle
scope:
- services/worker/src/contextunity/worker/engines/temporal_engine.py
- services/worker/src/contextunity/worker/server.py
- services/worker/tests/test_temporal_engine.py
- services/worker/tests/test_server_lifecycle.py
- docs/architecture/worker-temporal.md
tags:
- default
invariants:
- INV-WORKER-RUN-ONCE
- INV-WORKER-HONEST-HEALTH
acceptance_criteria:
- 'W1 (engines/temporal_engine.py:91-107 has no id_reuse_policy): GIVEN a completed workflow id WHEN the same start request is replayed THEN Temporal rejects the duplicate and the original result is returned.'
- 'W2 (server.py:78-98 poller task fire-and-forget): GIVEN the poller task raises or exits WHEN health is queried THEN Worker reports NOT_SERVING and logs the failure.'
contract_revision: 2
status: completed
receipt:
  run_id: W-002-20261203093350-1929352-1
  node_cursor: root:temporal-id-reuse-and-poller-health.deliver
  gate_id: deliver
  worker_id: w002-codex-reviewer3-temporal-id-reuse-and-poller-health
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 658baa91c83780fc93403aad0dbf5136f44f4fbe
  committed_oid: ff591d1694c1cbcda92b7968847f14c75e752280
  accepted_at: 2026-12-03T15:59:04.104Z
  rollup:
    verified_invariants:
      applicable:
      - INV-WORKER-RUN-ONCE
      - INV-WORKER-HONEST-HEALTH
      verified: []
```

### task: tenant-schedule-reconciliation

```yaml
task_ref: tenant-schedule-reconciliation
target: Enforce a cron floor, declared overlap policy, optional matching task queue, and explicit replace-mode removal reconciliation for tenant schedules, and release the registration mutex on every exit path
scope:
- services/worker/src/contextunity/worker/schedules.py
- services/worker/src/contextunity/worker/service.py
- services/worker/src/contextunity/worker/core/worker.py
- services/worker/tests/test_temporal_runner.py
- services/worker/src/contextunity/worker/engines/temporal_engine.py
- services/worker/src/contextunity/worker/engines/base.py
- services/worker/src/contextunity/worker/engines/huey_engine.py
- services/worker/tests/test_schedules.py
- services/worker/tests/test_temporal_engine.py
- services/worker/tests/test_huey_dispatch.py
- tests/integration_inproc/worker/test_worker_service_inproc.py
- tests/integration/worker/temporal/test_temporal_engine_live.py
- services/worker/README.md
- docs/architecture/worker-temporal.md
- docs/runbooks/worker-operations.md
depends_on:
- temporal-id-reuse-and-poller-health
- schedule-registration-callers
tags:
- default
invariants:
- INV-WORKER-SCHEDULE-RECONCILED
acceptance_criteria:
- 'W3 (tenant schedules: no cron floor, ALLOW_ALL overlap, removals never reconciled, task_queue ignored): GIVEN a schedule batch with a sub-minimum or unparseable cron WHEN registered THEN it is rejected; overlap defaults to SKIP and an unknown overlap policy is rejected; an absent task_queue resolves to the registered workflow queue and a present task_queue that differs from it is rejected; a declared timezone applies to the schedule and an invalid timezone is rejected; an unknown RegisterSchedules mode is rejected; under mode=replace every tenant:project schedule absent from the batch is deleted (an empty replace batch deletes all of them) and the registration-lock namespace is never deleted; under mode=upsert (the default when mode is absent) no schedule is deleted.'
- 'W5 (schedule registration mutex sticky forever on error): GIVEN a registration that raises WHEN the next registration runs THEN the mutex is free and the registration proceeds.'
contract_revision: 3
status: completed
receipt:
  run_id: W-002-20261203093350-1929352-1
  node_cursor: root:tenant-schedule-reconciliation.deliver
  gate_id: deliver
  worker_id: w002-codex-reviewer3-tenant-schedule-reconciliation
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 88ac1a6e1ec33665d647770b7d21d4d3122740b4
  committed_oid: 80dc4a45f694422022775ed2079619009fe4781d
  accepted_at: 2026-12-03T17:07:14.238Z
  rollup:
    verified_invariants:
      applicable:
      - INV-WORKER-SCHEDULE-RECONCILED
      verified: []
```

### task: tenant-scoped-worker-sessions

```yaml
task_ref: tenant-scoped-worker-sessions
target: Issue Worker Shield sessions per job tenant instead of one session covering all tenants
scope:
- services/worker/src/contextunity/worker/core/brain_token.py
- services/worker/tests/test_brain_token.py
- docs/architecture/security-model.md
extended_scope:
- path: services/worker/tests/test_config.py
  reason: ensure_brain_signing_backend becomes tenant-keyed (pre_task_slice negative boundary permits test_config.py via extend-scope); test must pass a configured tenant
tags:
- default
invariants:
- INV-WORKER-SESSION-TENANT-SCOPED
acceptance_criteria:
- 'W7 (core/brain_token.py:124-162: Shield-mode Worker session covers all tenants, so Router rejects it with ''multiple allowed_tenants''): GIVEN Shield mode WHEN Worker calls Router or Brain for a job of tenant T THEN the session token allows exactly T and Router accepts it.'
contract_revision: 2
status: completed
receipt:
  run_id: W-002-20261203093350-1929352-1
  node_cursor: root:tenant-scoped-worker-sessions.deliver
  gate_id: deliver
  worker_id: w002-codex-reviewer-tenant-scoped-worker-sessions
  claim_revision: 1
  contract_revision: 2
  candidate_tree: 2db7159c3cb0b3973f85219663fc2e8f6037b887
  committed_oid: d60ca396dd01c84f75ad9e4d00297c45bf67ed04
  accepted_at: 2026-12-03T15:48:09.833Z
  rollup:
    verified_invariants:
      applicable:
      - INV-WORKER-SESSION-TENANT-SCOPED
      verified: []
```

### task: schedule-registration-callers

```yaml
task_ref: schedule-registration-callers
target: Make manifest bootstrap send the full schedule set as a replace batch with Worker wire keys (including an empty set), and make the Router worker_register_schedules tool a non-destructive upsert without a fabricated task queue
scope:
- packages/core/src/contextunity/core/manifest/generators.py
- packages/core/src/contextunity/core/sdk/bootstrap/client.py
- packages/core/src/contextunity/core/sdk/bootstrap/loop.py
- packages/core/tests/sdk/test_bootstrap_loop.py
- packages/core/tests/sdk/test_bootstrap_client_auth.py
- packages/core/tests/manifest/test_worker_schedule_bindings.py
- services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py
- services/router/tests/unit/cortex/test_platform_tools_service_runtime.py
tags:
- default
invariants:
- INV-WORKER-SCHEDULE-CALLERS
acceptance_criteria:
- 'W3-callers-bootstrap (manifest schedules are sent as {id, workflow_type, cron, timezone}, which the Worker rejects, and empty schedule sets are never sent): GIVEN a manifest with an enabled worker section WHEN SDK bootstrap syncs schedules THEN RegisterSchedules carries mode=replace and each schedule uses the Worker wire keys (schedule_id, workflow_name, cron, timezone) with no fabricated task_queue; GIVEN the same manifest with zero schedules THEN bootstrap still sends mode=replace with an empty list; GIVEN a disabled worker section THEN no RegisterSchedules call is made.'
- 'W3-callers-router (worker_register_schedules sends task_queue ''{tenant}-tasks'' in single-schedule batches): GIVEN the Router worker_register_schedules tool WHEN it registers a schedule THEN the payload omits task_queue and mode (upsert), so existing sibling schedules of the project remain registered.'
contract_revision: 1
status: completed
receipt:
  run_id: W-002-20261203093350-1929352-1
  node_cursor: root:schedule-registration-callers.deliver
  gate_id: deliver
  worker_id: w002-codex-reviewer4-schedule-registration-callers
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 4c37b5aefd56cad808f834db35c91d4fc13d943d
  committed_oid: 3b4f73c2eff6a14b0069e3bf9693383b8aba7b1d
  accepted_at: 2026-12-03T16:31:40.985Z
  rollup:
    verified_invariants:
      applicable:
      - INV-WORKER-SCHEDULE-CALLERS
      verified: []
```
