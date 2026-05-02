# ContextWorker — Agent Instructions

Action layer: Temporal workflow execution, gRPC service, schedule registration, local tool execution, Router graph orchestration, and module registry.

## Entry & Execution
- **Workspace**: `services/worker/`
- **Run gRPC**: `uv run python -m contextunity.worker`
- **Run Temporal**: `uv run python -m contextunity.worker --temporal`
- **Tests**: `uv run --package contextunity-worker pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/worker/
├── __main__.py              # Entrypoint
├── cli.py                   # CLI commands (Typer)
├── config.py                # WorkerConfig (Pydantic settings)
├── service.py               # gRPC WorkerService (StartWorkflow, GetTaskStatus, RegisterSchedules, ExecuteCode)
├── server.py                # gRPC server setup
├── schedules.py             # Temporal schedule CRUD + CLI
├── schemas.py               # Request/response schemas
├── interceptors.py          # gRPC interceptors
│
├── core/
│   ├── registry.py          # WorkerRegistry, ModuleConfig, plugin discovery
│   ├── worker.py            # Temporal client setup, worker creation
│   ├── worker_sdk.py        # Worker SDK helpers
│   └── brain_token.py       # Brain token utilities
│
├── engines/                 # Execution backends
│   ├── base.py              # BaseEngine protocol
│   ├── temporal_engine.py   # Temporal workflow engine
│   └── huey_engine.py       # Huey task queue engine
│
└── jobs/
    ├── orchestrator.py      # Generic local-tool / Router-graph orchestration
    └── retention.py         # Retention helpers (invoked explicitly)
```

## Strict Boundaries
- **Infrastructure ONLY**: Worker provides Temporal execution, schedule registration, workflow lifecycle management, and gRPC service. NO business logic.
- **Business logic belongs outside Worker**: domain packages register their own workflows and schedules via `WORKER_MODULES` or explicit RPC calls.
- **ContextUnit Protocol**: All gRPC communication uses `ContextUnit` envelope.
- **Config-First**: Use `WorkerConfig`. No direct `os.environ`.
- **Temporal Determinism**: No `datetime.now()`, no raw threading in workflows. Use `workflow.now()`.

## Execution Engines
Worker supports pluggable execution backends via `engines/`:
- **`TemporalEngine`** — Durable Temporal workflows (production)
- **`HueyEngine`** — Lightweight Huey task queue (simpler deployments)

Both implement `BaseEngine` protocol. Selected via configuration.

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `TEMPORAL_HOST` | `localhost:7233` | Temporal server address |
| `TEMPORAL_NAMESPACE` | `default` | Temporal namespace |
| `WORKER_PORT` | `50052` | gRPC server port |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | Brain gRPC endpoint |
| `WORKER_MODULES` | `` | Extra worker module import paths |
| `WORKER_ENGINE` | `temporal` | Execution backend (`temporal` or `huey`) |
| `LOG_LEVEL` | `INFO` | Log level |

## Dual-Mode Operation

| Mode | Command | Purpose |
|------|---------|---------|
| gRPC Service | `python -m contextunity.worker` | Receives workflow triggers from other services |
| Temporal Worker | `python -m contextunity.worker --temporal` | Executes registered workflows and activities |
| Specific Modules | `python -m contextunity.worker --temporal --modules orchestrator` | Run only selected modules |

## Module Registry

```python
from contextunity.worker.core.registry import WorkerRegistry

registry = WorkerRegistry()
registry.register(
    name="sync",
    queue="tenant-a-tasks",
    workflows=[SyncWorkflow],
    activities=[sync_records],
)
```

At startup with `--temporal`, the registry discovers modules from installed packages via `discover_plugins()`.


## Golden Paths

### Adding a Temporal Workflow
1. Create `workflows/myworkflow.py` with `@workflow.defn` class and `@activity.defn` functions
2. Use `@dataclass` for input/output (Temporal serialization)
3. Register the workflow class and its activities in `WorkerRegistry` with a module name and queue
4. Start or target that queue through `StartWorkflow`
5. Add tests using `WorkflowEnvironment.start_time_skipping()`

### Adding Orchestrated Tool Execution
1. Register the tool in the project process with `@federated_tool(...)` or a `FederatedToolkit`
2. Ensure the Worker runtime imports that module so the tool is present in `ToolRegistry`
3. Invoke `ExecuteToolWorkflow` through `StartWorkflow` with the target tool name and tenant
4. Add a test that exercises the tool through `contextunity.worker.execute_federated_tool`

### Adding a Schedule
1. Build a `ScheduleConfig` in the caller or project manifest
2. Send it through `RegisterSchedules` or call `create_schedule(...)`
3. Manage with `python -m contextunity.worker.schedules list|pause|unpause|delete`

### Testing Workflows
```python
from temporalio.testing import WorkflowEnvironment
async def test_my_workflow():
    async with WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="test", workflows=[MyWorkflow], activities=[...]):
            result = await env.client.execute_workflow(MyWorkflow.run, input, task_queue="test")
            assert result.processed > 0
```

## Further Reading
- [Astro Docs: ContextWorker](../../docs/website/src/content/docs/worker/)
- [Worker Operations Skill](../../.agents/skills/contextunity-worker-internals/SKILL.md)
