---
name: contextunity-worker-internals
description: Manage contextunity.worker Temporal workflows, schedules, and agent registry.
---

# Worker Operations Skill

Use this skill to manage Temporal workflows, schedules, and the agent registry.

## Architecture

```
services/worker/src/contextunity.worker/
├── __main__.py          # CLI: gRPC service (default) or --temporal worker
├── config.py            # WorkerConfig (Pydantic settings)

## ⚠️ CRITICAL Constraints: Worker Is Infrastructure Only
**ContextWorker MUST NOT contain business logic:**
- ✅ **Worker does**: Temporal execution, scheduling, agent lifecycle, gRPC service
- ❌ **Worker does NOT**: Product transformation, taxonomy rules, enrichment logic
Business logic belongs in domain projects (e.g. projects/traverse) or services. Worker only **orchestrates** these workflows natively using Temporal execution.
├── service.py           # gRPC WorkerService (StartWorkflow, GetTaskStatus, ExecuteCode)
├── schedules.py         # Temporal schedule management (create/list/pause/delete)
│
├── core/
│   ├── registry.py      # WorkerRegistry, ModuleConfig, plugin discovery
│   └── worker.py        # Temporal client setup, worker creation and runner
│
├── subagents/           # Sub-agent execution framework
│   ├── executor.py      # SubAgentExecutor (orchestrator with Brain recording)
│   ├── isolation.py     # IsolationManager, IsolationContext
│   ├── brain_integration.py  # Step recording to Brain
│   ├── local_compute.py # Sandboxed Python execution
│   ├── rlm_tool.py      # RLM tool integration
│   ├── monitor.py       # Execution monitoring
│   └── types.py         # SubAgentResult, SubAgentDataType
│
└── jobs/
    └── retention.py     # Data retention policies and cleanup
```

## Dual-Mode Operation

```bash
# gRPC service (default) — handles StartWorkflow, GetTaskStatus, ExecuteCode
python -m contextunity.worker

# Temporal worker — runs registered workflow/activity modules
python -m contextunity.worker --temporal

# Specific modules only
python -m contextunity.worker --temporal --modules harvest gardener
```

## gRPC RPCs

| RPC | Status | Description |
|-----|--------|-------------|
| `StartWorkflow` | ✅ Active | Routes to Temporal workflow by type (harvest, subagent, etc.) |
| `GetTaskStatus` | ✅ Active | Query workflow status by workflow_id |
| `ExecuteCode` | ⚠️ UNIMPLEMENTED | Sandboxed code execution (planned feature) |

## Module Registry

Temporal workflow modules register via `WorkerRegistry`:

```python
from contextunity.worker.core.registry import WorkerRegistry, ModuleConfig

registry = WorkerRegistry()
registry.register(
    name="harvest",
    queue="harvest-tasks",
    workflows=[HarvestWorkflow],
    activities=[download_feed, parse_products, store_products],
)
```

## Schedule Management

```bash
# Create default schedules for tenant
python -m contextunity.worker.schedules create --tenant-id myproject

# List all schedules
python -m contextunity.worker.schedules list

# Pause/trigger/delete
python -m contextunity.worker.schedules pause <schedule-id>
python -m contextunity.worker.schedules trigger <schedule-id>
python -m contextunity.worker.schedules delete <schedule-id>
```

## Running Worker

```bash
cd services/worker

# Run gRPC service
uv run python -m contextunity.worker

# Run Temporal worker
uv run python -m contextunity.worker --temporal

# Run tests
uv run --package contextunity.worker pytest
```

## Key Config

```bash
TEMPORAL_HOST=localhost:7233
TEMPORAL_NAMESPACE=default
BRAIN_ENDPOINT=localhost:50051
WORKER_PORT=50053
LOG_LEVEL=INFO
```

## Proto Reference

All Worker RPCs defined in `packages/core/protos/worker.proto`.
Key methods: StartWorkflow, GetTaskStatus, ExecuteCode.

## Security Notes

- `GetTaskStatus` validates token permissions but does NOT leak permission details in error messages
- Error messages use generic text; details are logged server-side
- SubAgentExecutor validates token expiration and `worker:execute` permission
