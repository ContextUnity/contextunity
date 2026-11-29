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
