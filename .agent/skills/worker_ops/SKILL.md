---
name: Worker Operations
description: Manage ContextWorker Temporal workflows, schedules, and agent registry.
---

# Worker Operations Skill

Use this skill to manage Temporal workflows, schedules, and the agent registry.

## Architecture

```
services/contextworker/src/contextworker/
├── service/
│   ├── server.py          # gRPC WorkerService
│   └── worker_service.py  # RPC handlers
├── scheduler.py           # Schedule management
├── registry.py            # Agent registry (workflow/activity mapping)
├── workflows/
│   └── harvest.py         # HarvestWorkflow (Temporal)
├── activities/            # Temporal activities
├── config.py              # WorkerConfig
└── __main__.py            # CLI entry point
```

## Running Worker

```bash
# Start Temporal worker
cd services/contextworker
uv run python -m contextworker

# Run specific agent
uv run python -m contextworker --agent gardener

# Run tests
uv run --package contextworker pytest
```

## Agent Registry

Worker uses an agent registry that maps agent names to Temporal workflows and activities:

```python
from contextworker.registry import get_registry

registry = get_registry()
# Lists available agents: gardener, harvester, matcher, etc.
```

## Schedule Management

```python
# Create/update schedules via gRPC
from contextcore import WorkerClient
client = WorkerClient(host="localhost:50052")
await client.create_schedule(agent="gardener", cron="0 */6 * * *", tenant_id="tenant_123")
```

## Key Config

```bash
TEMPORAL_HOST=localhost:7233
WORKER_GRPC_PORT=50052
CONTEXT_BRAIN_URL=localhost:50051
```

## Proto Reference

All Worker RPCs defined in `services/contextcore/protos/worker.proto`.
Key methods: RegisterSchedule, ListSchedules, TriggerWorkflow.
