---
title: "ContextWorker and Temporal"
doc_type: architecture
---

# ContextWorker and Dual-Runtime Execution

ContextWorker owns durable background workflows, heavy compute jobs, isolated code execution, evaluation gates, and derived audit runs. Its gRPC service, execution engines, job implementations, and runtime registry live under `services/worker/src/contextunity/worker/`.

## Current runtime: registered jobs and PATH L / PATH T engines

ContextWorker registers its built-in jobs (`memory-synthesis` and `embedding-enrichment`) through `jobs/__init__.py`, plus any `WORKER_MODULES`, and resolves them through [`prepare_registered_workflow`](../../services/worker/src/contextunity/worker/jobs/workflow_dispatch.py). Two execution adapters run them: `PATH L` local `HueyEngine` (in-process execution, no durable queue) and `PATH T` production `TemporalEngine`. The `ExecuteCode` RPC exists but always fails with "ExecuteCode is not available in ContextWorker"; there is no sandbox. `jobs/orchestrator.py` defines `ExecuteToolWorkflow` and `ExecuteGraphWorkflow`, but no Worker module registers them: their inputs carry no `ContextToken`, so a Temporal start would bypass gRPC authorization.

### Planned (W-001, 0.7; W-101, 0.10; W-102 and W-201, 0.11): five actors

The actor model below is planned. None of these actor classes, `WorkflowRunRecord`, or the per-actor C0 flags exist in code today.

| Actor | Planned role | Planned C0 flag (`worker.yml`) | Milestone |
|---|---|---|---|
| **`WorkerRunner`** | Trusted platform workflows over durable `WorkflowRunRecord` state, including `ADR-0016` durable `RouterGraphDagWorkflow` orchestration | `worker.runner.enabled` | [W-001](../specs/worker/W-001-worker-actors-registry-and-dual-runtime-parity.md) (0.7) |
| **`WorkerStrongman`** | Resource-budgeted heavy batch jobs with cooperative cancellation and `ADR-0015` encrypted outputs | `worker.strongman.enabled` | [W-101](../specs/worker/W-101-worker-strongman-heavy-jobs.md) (0.10) |
| **`WorkerSandman`** | Isolated ephemeral Linux sandbox execution (`ExecuteCode`) gated by Shield `Constitution` (`S-202`) with no host-process fallback | `worker.sandman.enabled` | [W-102](../specs/worker/W-102-worker-sandman-ephemeral-sandbox.md) (0.11) |
| **`WorkerTestMan`** | Evaluation suites producing immutable `TestRunRecord` and `EvaluationSummary` bundles | `worker.testman.enabled` | [W-201](../specs/worker/W-201-worker-testman-and-auditor.md) (0.11) |
| **`WorkerAuditor`** | Scoped compliance and `Memory Linter` checks emitting Shield-signed derived findings to `_audit` | `worker.auditor.enabled` | [W-201](../specs/worker/W-201-worker-testman-and-auditor.md) (0.11) |

> [!IMPORTANT]
> - INV-WORKER-SERVICE-ISOLATION: [`WorkerService`](../../services/worker/src/contextunity/worker/service.py) owns mechanical durability, retries, budgets, and engine-neutral workflow dispatch ([`prepare_registered_workflow`](../../services/worker/src/contextunity/worker/jobs/workflow_dispatch.py), [`HueyEngine`](../../services/worker/src/contextunity/worker/engines/huey_engine.py), [`TemporalEngine`](../../services/worker/src/contextunity/worker/engines/temporal_engine.py)) without importing peer service implementations (enforced by `ARCH-WORKER-ISOLATION`), selecting LLM prompts/tools, holding long-lived Shield keys (`ADR-0015`), or mutating Brain domain pointers directly.

## Key symbols and inputs/outputs

```mermaid
flowchart LR
  Callers["CLI / Router Callers"] --> Service["WorkerService (gRPC)"]
  Service --> Huey["HueyEngine (PATH L local)"]
  Service --> Temporal["TemporalEngine (PATH T durable)"]
  Huey --> Prepare["prepare_registered_workflow (validate & resolve)"]
  Temporal --> Prepare
  Huey --> Jobs["jobs/* (run_prepared_workflow / activities)"]
  Temporal --> Jobs
  Service -. "RegisterSchedules" .-> Temporal
  Jobs --> Peers["Brain / Router / Shield gRPC Clients"]
```

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`WorkerService`](../../services/worker/src/contextunity/worker/service.py) | Worker gRPC servicer | Authenticated workflow/schedule RPCs -> dispatched engine status & results |
| [`WorkerConfig`](../../services/worker/src/contextunity/worker/config.py) | Typed C0 Worker configuration | YAML + env vars -> validated `WorkerConfig` (`validate_memory_runtime_gates` fails closed) |
| [`prepare_registered_workflow`](../../services/worker/src/contextunity/worker/jobs/workflow_dispatch.py) | Engine-neutral workflow resolver | `(workflow_type, workflow_args, tenant_id)` -> `RegisteredWorkflowInvocation` shared by Huey and Temporal |
| [`HueyEngine`](../../services/worker/src/contextunity/worker/engines/huey_engine.py) | Local PATH L task engine | `start_workflow(...)` -> executes shared `run_*` business bodies locally |
| [`TemporalEngine`](../../services/worker/src/contextunity/worker/engines/temporal_engine.py) | Production PATH T durable engine | `start_workflow(...)` / `register_schedules(...)` -> Temporal workflows and schedules |

## Execution paths

| Path | Entry | Purpose |
|---|---|---|
| Worker gRPC | `contextworker serve` | RPC service; starts configured Temporal pollers when `WORKER_ENGINE=temporal` |
| Temporal worker | `contextworker temporal` | Run discovered workflow modules directly |
| local Huey | `WORKER_ENGINE=huey` | Lightweight local jobs; not a durable Temporal substitute |
| one-shot synthesis | `contextworker memory-synthesis` | Admin-triggered bounded synthesis batch |
| one-shot enrichment | `contextworker embedding-enrichment` | PATH-L embedding sweep without Temporal |

Workflow and activity implementations are under `jobs/`, with registration and
dispatch in `jobs/workflow_dispatch.py` and the Worker registry. There are no
`workflows/` or `activities/` top-level packages. The
`contextunity.worker.schedules` module provides a separate Temporal schedule CLI.

> [!IMPORTANT]
> - INV-WORKER-RUN-ONCE: [`TemporalEngine.start_workflow`](../../services/worker/src/contextunity/worker/engines/temporal_engine.py) uses `REJECT_DUPLICATE`; a replayed start of a running or completed id reattaches to the original run.
> - INV-WORKER-HONEST-HEALTH: [`serve`](../../services/worker/src/contextunity/worker/server.py) logs any Temporal poller exit not caused by its own shutdown (error, return, import failure, cancellation) and sets gRPC health `NOT_SERVING`; the server keeps running.
> - INV-WORKER-SCHEDULE-RECONCILED: [`schedule_config_from_wire`](../../services/worker/src/contextunity/worker/schedules.py) rejects crons firing more often than every 5 minutes, overlap policies other than `skip`/`buffer_one`, and unknown time zones; [`TemporalEngine.register_schedules`](../../services/worker/src/contextunity/worker/engines/temporal_engine.py) rejects a `task_queue` that differs from the registered workflow queue, deletes absent `tenant:project:` schedules only under `replace`, and releases the registration lock on every exit after acquisition.

## Configuration and gates

`WorkerConfig` is parsed without mesh I/O; `resolve_runtime_endpoints` resolves
Brain once at service startup. Key environment inputs are `WORKER_ENGINE`,
`WORKER_TENANTS`, `WORKER_MODULES`, `TEMPORAL_HOST`, `TEMPORAL_NAMESPACE`, the
`TEMPORAL_TLS_*` family, the `WORKER_MEMORY_SYNTHESIS_*` family, and the
`WORKER_EMBEDDING_*` family.

[`connect_temporal_client`](../../services/worker/src/contextunity/worker/core/temporal_client.py)
connects over TLS when `TEMPORAL_TLS_ENABLED=true`, using the optional CA bundle,
mTLS client certificate and key, and server-name override (see
[Environment](../environment.md)). Without TLS outside local mode it logs a
warning: any host that reaches the Temporal frontend can start or signal
workflows, so network reachability is the only boundary.

Memory Synthesis is fail-closed:

- embedding enrichment must be enabled;
- `WORKER_TENANTS` must be non-empty;
- at least one project tenant is required;
- reserved tenants are rejected;
- batch, age, backoff, retry, concurrency, and DLQ paths are bounded by config.

The local DLQ paths must remain below `.contextunity/dlq/`. A DLQ envelope is
failure evidence, not a successful workflow result.

## Scheduling

Temporal schedules are registered through the authenticated Worker RPC and
manifest/runtime integration. `RegisterSchedules` deliberately rejects the Huey
engine. Its optional payload `mode` is `upsert` (default, never deletes) or
`replace` (also deletes every `tenant:project:` schedule absent from the batch,
including all of them for an empty batch); manifest bootstrap sends `replace`.
Each entry is validated before any Temporal call: a 5-minute floor between real
cron firings (calendar and DST aware) evaluated with huey's strict crontab
parser, `overlap` of `skip` (default) or
`buffer_one`, an IANA `timezone` applied as the schedule time zone, and an
optional `task_queue` that must equal the registered workflow queue. A paused
lock schedule serializes registrations per tenant/project and is released on
every exit after acquisition, including errors and cancellation. The two
Worker startup schedules (embedding enrichment, memory synthesis) use the
same typed `skip` overlap policy. Run `python -m contextunity.worker.schedules list` to list schedule IDs;
the same module provides `pause`, `unpause`, and `delete` subcommands with a
schedule ID. Use Temporal's operator tooling to trigger schedules.

> [!IMPORTANT]
> Invariant: PATH L does not report durable Temporal schedule registration as
> successful; schedule registration fails closed unless the Temporal engine
> owns the request.

## Development

```bash
contextworker serve
contextworker temporal --modules <module>
uv run pytest services/worker/tests
```

Changes require workflow/activity registration tests, tenant reject paths,
retry/idempotency behavior, and tests for both enabled and disabled gates.
