---
title: "ContextWorker"
doc_type: guide
---

# ContextWorker

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](../../LICENSE)
[![Temporal](https://img.shields.io/badge/workflows-Temporal-purple.svg)](https://temporal.io/)

ContextWorker is the **Background Processing Engine** of the [ContextUnity](https://github.com/ContextUnity) ecosystem. **Temporal** is the primary durable workflow backend; **Huey** (`engines/huey_engine.py`) supports lightweight local/Redis queues when Temporal is unavailable.

> **Canonical architecture & invariants:** [ContextWorker architecture](../../docs/architecture/worker-temporal.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`WorkerService`](src/contextunity/worker/service.py) | Worker gRPC servicer dispatching to the configured execution engine |
| [`WorkerConfig`](src/contextunity/worker/config.py) | Typed C0 Worker configuration with fail-closed memory gate validation |
| [`HueyEngine`](src/contextunity/worker/engines/huey_engine.py) | Local PATH L task engine invoking shared `run_*` business bodies |
| [`TemporalEngine`](src/contextunity/worker/engines/temporal_engine.py) | Production PATH T durable workflow & schedule engine |

---

## What is it for?

- **Durable Workflows** — Temporal processes that survive restarts and failures
- **Scheduled Jobs** — cron-based recurring tasks registered by project manifests or plugins
- **gRPC Service** — trigger workflows from other services via ContextUnit protocol
- **Orchestration** — durable execution of registered tools and Router graphs

---

## Quick Start

```bash
# Start gRPC service
export TEMPORAL_HOST="localhost:7233"
uv run python -m contextunity.worker

# Start Temporal worker
uv run python -m contextunity.worker --temporal

# Inspect schedules
uv run python -m contextunity.worker.schedules list

# Run tests
uv run --package contextunity-worker pytest
```

---

## Architecture

### Schedule registration

`RegisterSchedules` takes `project_id`, `schedules`, and an optional `mode`:
`upsert` (default) writes the batch and never deletes; `replace` also deletes
every `tenant:project:` schedule absent from the batch, so an empty `replace`
batch removes all of the project's schedules. Any other `mode` is a validation
error. Each schedule entry carries `schedule_id`, `workflow_name`, `cron`, and
optional `task_queue`, `timezone`, `overlap`, `args`, and `description`.
Worker validates the whole batch before touching Temporal:

- `cron` has five fields, parses with huey's strict crontab evaluator, and fires
  at most once every `CRON_FLOOR_MINUTES` (5) minutes, measured between real
  firings in its time zone across restricted days and DST transitions.
- `overlap` is `skip` (default) or `buffer_one`.
- `timezone` is an IANA zone name and becomes the Temporal schedule time zone.
- `task_queue`, when present, equals the registered workflow's queue; when
  absent, Worker uses that queue.

Worker then creates a paused Temporal schedule in a reserved namespace as a
tenant/project registration lock. A competing registration receives the typed
`WORKER_SCHEDULE_BUSY` error (gRPC `ABORTED`) before it changes a target
schedule. The lock covers target creation, reconciliation, `replace` deletion
(one list pass that never targets the lock namespace), and rollback. Tenant,
project, and schedule ID components cannot contain colons, so two different
registrations cannot address the same Temporal schedule under different locks.
The paused lock schedule never starts a workflow.

Worker releases the lock with one non-retried delete on every exit after
acquisition: success, validation or backend error, rollback failure, and
cancellation. A failed batch first deletes the schedules it created and notes
any rollback failure on the original error, which it re-raises. Only an
uncertain lock acquisition or lock release fails with `WORKER_SCHEDULE_BUSY`
and can leave a lock that needs operator recovery.

Temporal provides an individual RPC per target schedule; a multi-schedule
registration is not a server-side atomic transaction. A failed rollback, or a
create that times out after the server applied it, can leave partial target
schedules; the next registration of the same batch reconciles them.

```
src/contextunity/worker/
├── __main__.py              # Entrypoint
├── cli.py                   # CLI commands (Typer)
├── config.py                # WorkerConfig (Pydantic)
├── service.py               # gRPC WorkerService (4 RPCs)
├── server.py                # gRPC server bootstrap
├── schemas.py               # Shared payload schemas
├── interceptors.py          # Worker permission interceptor
├── schedules.py             # Temporal schedule management
├── core/
│   ├── registry.py          # WorkerRegistry, plugin discovery
│   ├── worker.py            # Temporal client setup
│   ├── brain_token.py       # Brain token helpers
│   └── tenant_gate.py       # Shared Worker tenant allowlist policy
├── engines/                 # Pluggable execution backends
│   ├── temporal_engine.py   # Temporal engine
│   └── huey_engine.py       # Huey engine
└── jobs/
    ├── orchestrator.py      # Generic local-tool / Router-graph orchestration
    ├── memory_synthesis.py  # Phase 3 MemorySynthesisWorkflow entrypoint
    ├── memory_synthesis_contracts.py
    ├── memory_synthesis_extract.py
    ├── memory_synthesis_observer.py
    ├── memory_synthesis_runtime.py
```

---

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `TEMPORAL_HOST` | `localhost:7233` | Temporal server address |
| `TEMPORAL_NAMESPACE` | `default` | Temporal namespace |
| `WORKER_PORT` | `50052` | gRPC server port |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | Brain gRPC endpoint |
| `WORKER_MODULES` | `` | Extra worker module import paths |
| `WORKER_ENGINE` | `temporal` | Execution backend (`temporal` or `huey`); the `contextunity local up` Huey queue persists in `<config dir>/db/worker.sqlite3` |
| `WORKER_TENANTS` | `` | Required comma-separated tenant allowlist for embedding jobs and Memory Synthesis writes |
| `WORKER_MEMORY_SYNTHESIS_ENABLED` | `false` | Enables fail-closed MemorySynthesisWorkflow batches; embedding enrichment must also be enabled |
| `WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE` | `admin` | Allowed synthesis trigger: `scheduled`, `threshold`, or `admin` |
| `WORKER_MEMORY_SYNTHESIS_BATCH_SIZE` | `100` | Maximum old conversation records per synthesis batch |
| `WORKER_MEMORY_SYNTHESIS_SCHEDULE_CRON` | `0 * * * *` | Temporal schedule used by `scheduled` and `threshold` modes |
| `WORKER_MEMORY_SYNTHESIS_THRESHOLD_CONVERSATION_RECORDS` | `1000` | Minimum Conversation History backlog before a threshold run proceeds |
| `WORKER_MEMORY_SYNTHESIS_DLQ_PATH` | `.contextunity/dlq/memory_synthesis.jsonl` | Local DLQ-0 envelope path; runtime requests cannot override it |
| `WORKER_MEMORY_SYNTHESIS_ENQUEUE_CONCURRENCY` | `4` | Maximum concurrent BrainCell upsert/enqueue operations in one synthesis batch |
| `WORKER_MEMORY_SYNTHESIS_OBSERVABILITY_ENABLED` | `false` | Enables one bounded Brain Execution Trace per admitted synthesis run |
| `WORKER_MEMORY_SYNTHESIS_UDB_ENABLED` | `false` | Reports only failed/degraded synthesis runs to UDB; requires observability |
| `WORKER_MEMORY_SYNTHESIS_OBSERVER_MAX_ATTEMPTS` | `2` | Idempotent Trace/UDB delivery attempts, bounded to 1–3 |
| `WORKER_MEMORY_SYNTHESIS_MAX_TRACE_STEPS` | `16` | Closed lifecycle-step ceiling, bounded to 9–16 |
| `WORKER_EMBEDDING_ENRICHMENT_ENABLED` | `false` | Enables durable Brain embedding job consumption and is required by Memory Synthesis |
| `LOG_LEVEL` | `INFO` | Log level |

---

## Further Reading

- **Full Documentation**: [ContextWorker Docs](../../docs/architecture/worker-temporal.md)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)
- **Temporal Documentation**: [docs.temporal.io](https://docs.temporal.io/)

## License

This project is licensed under the Apache License 2.0 — see [LICENSE](../../LICENSE).
## Shield authentication

Autonomous Worker jobs use the same bootstrap flow as Router registration.
Set `CU_MANIFEST_PATH`, `CU_PROJECT_SECRET`, `CU_SHIELD_GRPC_URL`, and an
explicit `WORKER_TENANTS` allowlist. Worker resolves project identity and
`services.shield.enabled` from the validated manifest, then exchanges the HMAC
bootstrap proof for a policy-bounded Shield Ed25519 session. Subsequent Brain
token attenuation and renewal use Shield. Missing manifest, configuration, or
policy fails closed.
