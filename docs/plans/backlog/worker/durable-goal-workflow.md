---
id: BKL-WORKER-002
title: "Durable GoalWorkflow and resumable multi-GraphRun control state"
doc_type: backlog
status: planned
services:
  - worker
  - router
  - core
kind: deferred
priority: high
problem: "Bounded Router GraphRuns (ADR-0016) cannot park indefinitely across external callbacks, human approvals, or multi-hour candidate -> repair -> verify loops; long-lived resumable goals require a Worker-owned GoalWorkflow control authority launching continuation GraphRuns."
trigger: "Promote after Router Dynamic Task DAG (R-201) and Worker durable WorkflowRunRecord (W-001) prove continuation GraphRun orchestration."
depends_on:
  - W-001
  - R-201
owners:
  - services/worker/
  - services/router/
---

# Durable `GoalWorkflow` and resumable multi-`GraphRun` control state

## Distilled architecture (`ADR-0016`)

- **Strict separation of authority**: Router owns bounded single `GraphRun` execution; Worker owns long-lived resumable `GoalWorkflow` state, parking/timers, external callback correlation, and launching continuation `GraphRun N+1` (never parking a live LangGraph instance in Router RAM).
- **Resumable control loop**: supports explicit `candidate -> repair -> verify -> human approval` loops over `WorkflowRunRecord` with full `PATH L`/`PATH T` parity and idempotent resume after restarts.
- **Activation prerequisite**: requires real caller, durable store, and parity proof on top of `W-001` and Router Dynamic Task DAG (`R-201`).

## Why it stays deferred

The human gates in S-202 (`request_human_review`), F-201 (review queues), and
F-202 (HITL activation sync) do not park a workflow: the producing run ends with
a Brain review item, and an approval decision starts a new Worker workflow
(`policy_sync`, candidate pipeline). No planned milestone needs a workflow that
waits for external input, so this item has no first caller yet. Promote it when
a milestone needs one run to resume across a human or external callback.
