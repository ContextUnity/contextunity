---
title: "Worker operations"
doc_type: guide
---

# Worker operations

## Service modes

```bash
contextworker serve
contextworker temporal --modules <module> --temporal-host <host:port>
```

`serve` is the gRPC entrypoint. With `WORKER_ENGINE=temporal`, service startup
also starts the configured pollers. Use the explicit `temporal` command when a
dedicated poller process is required.

## One-shot jobs

```bash
contextworker memory-synthesis --tenant <tenant> --dry-run
contextworker memory-synthesis --tenant <tenant> --older-than-days 30 --batch-size 100
contextworker embedding-enrichment --tenant <tenant>
```

If `--tenant` is omitted, `WORKER_TENANTS` must contain exactly one entry.
Empty or multi-tenant configuration fails and asks for an explicit target;
list order is never an authorization decision. Reserved tenants are not valid
production job tenants.

## Temporal schedules

Schedule registration is an authenticated `RegisterSchedules` Worker RPC used
by the manifest/runtime path. The `contextunity.worker.schedules` module manages
schedules in the configured Temporal namespace:

```bash
python -m contextunity.worker.schedules list
python -m contextunity.worker.schedules pause <schedule_id>
python -m contextunity.worker.schedules unpause <schedule_id>
python -m contextunity.worker.schedules delete <schedule_id>
```

The module lists schedule IDs. Its mutation helpers log Temporal errors and
return `False` without making the command runner exit nonzero; verify the
result in Temporal after `pause`, `unpause`, or `delete`. Use the Temporal CLI/UI
to trigger a schedule.

## Checks

```bash
uv run pytest services/worker/tests
```

Before enabling Memory Synthesis, verify `WORKER_TENANTS`, embedding enrichment,
Brain reachability, Temporal namespace/task queues, DLQ permissions, and reject
tests for reserved tenants. Do not treat an enqueued job as a completed job.
