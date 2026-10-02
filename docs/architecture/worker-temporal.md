---
title: "ContextWorker and Temporal"
doc_type: architecture
---

# ContextWorker and Temporal

ContextWorker owns durable/background execution. Its gRPC service, execution
engines, job implementations, and runtime registry live under
`services/worker/src/contextunity/worker/`.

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

## Configuration and gates

`WorkerConfig` is parsed without mesh I/O; `resolve_runtime_endpoints` resolves
Brain once at service startup. Key environment inputs are `WORKER_ENGINE`,
`WORKER_TENANTS`, `WORKER_MODULES`, `TEMPORAL_HOST`, `TEMPORAL_NAMESPACE`, the
`WORKER_MEMORY_SYNTHESIS_*` family, and the `WORKER_EMBEDDING_*` family.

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
engine. Run `python -m contextunity.worker.schedules list` to list schedule IDs;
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
