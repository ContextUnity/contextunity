# Worker Service Operations Runbook

This guide covers operational commands and CLI parameters for managing background Temporal workers and workflows.

## Execution Modes

ContextWorker operates in one of two modes:
1. **gRPC Interface (Default)**: Handles request-response actions like starting workflows and querying task statuses.
2. **Temporal Executor**: Spawns actual worker processes listening on Temporal queues.

### Run gRPC Service
```bash
cd services/worker
uv run contextworker serve
```

### Run Temporal Worker (All Registered Modules)
```bash
cd services/worker
uv run contextworker temporal
```

### Run Temporal Worker (Selective Modules Only)
```bash
cd services/worker
uv run contextworker temporal --modules harvest gardener
```

### Run Worker Tests
```bash
cd services/worker
uv run --package contextunity-worker pytest
```

---

## Schedule Management CLI

Schedules can be registered, listed, paused, or triggered via the schedules sub-command:

### Provision Default Schedules for a Tenant
```bash
cd services/worker
uv run python -m contextunity.worker.schedules create --tenant-id <tenant_id>
```

### List All Active Schedules
```bash
cd services/worker
uv run python -m contextunity.worker.schedules list
```

### Toggle and Trigger Schedules
```bash
cd services/worker
# Pause a schedule
uv run python -m contextunity.worker.schedules pause <schedule_id>

# Run a schedule execution immediately
uv run python -m contextunity.worker.schedules trigger <schedule_id>

# Delete a schedule
uv run python -m contextunity.worker.schedules delete <schedule_id>
```
