# Worker Service Architecture

ContextWorker is the Temporal orchestration daemon that manages background execution queues, cron schedules, and agent step isolation.

## Directory Layout

```
services/worker/src/contextunity/worker/
├── __main__.py          # CLI: gRPC service (default) or --temporal worker
├── cli.py               # Typer CLI commands
├── config.py            # WorkerConfig (Pydantic settings)
├── server.py            # gRPC server setup
├── service.py           # gRPC WorkerService
├── schedules.py         # Temporal schedule management
├── schemas.py           # Request/response schemas
├── interceptors.py      # gRPC interceptors
├── core/
│   ├── registry.py      # WorkerRegistry, ModuleConfig, plugin discovery
│   ├── worker.py        # Temporal client setup, worker runner
│   ├── brain_token.py   # Brain token retrieval utility
│   └── worker_sdk.py    # Worker SDK helpers
├── engines/
│   ├── base.py          # BaseEngine protocol
│   ├── huey_engine.py   # Huey task engine
│   └── temporal_engine.py # Temporal workflow engine
└── jobs/
    ├── orchestrator.py  # ExecuteToolWorkflow, ExecuteGraphWorkflow
    └── retention.py     # Data retention policies and cleanup
```

---

## CRITICAL Constraint: Worker is Infrastructure Only

**ContextWorker MUST NOT contain domain or business logic:**
* **Allowed**: Temporal worker setups, engines (Temporal/Huey), schedules, gRPC worker services, generic orchestrator workflows.
* **Forbidden**: Product mapping rules, harvester parsers, data cleaning, translation transformers, taxonomy configurations.

All domain logic must reside in dedicated projects (such as `/projects/`) or services, and be loaded dynamically as activities. The Worker only coordinates execution natively.

---

## Module Registry

Temporal workflows and activities register dynamically via `WorkerRegistry`:

```python
from contextunity.worker.core.registry import WorkerRegistry

registry = WorkerRegistry()
registry.register(
    name="harvest",
    queue="harvest-tasks",
    workflows=[HarvestWorkflow],
    activities=[download_feed, parse_products, store_products],
)
```

---
## Dual-Mode Operation

ContextWorker executes in one of two modes depending on the startup CLI arguments passed to `__main__.py`:

| Execution Mode | Startup Command | Purpose |
|----------------|-----------------|---------|
| **gRPC Server Mode** | `python -m contextunity.worker` | Default. Runs the gRPC listener (port 50052) for client calls (`StartWorkflow`, `GetTaskStatus`). Does NOT run the Temporal loop. |
| **Temporal Worker Mode**| `python -m contextunity.worker --temporal` | Starts the Temporal loop. Discovers registered workflows/activities in the environment and executes them. Does NOT open gRPC ports. |

---

## Deterministic Workflows & Idempotent Activities

Because Temporal workflows are replayed to reconstruct state, workflow logic must be completely deterministic.

### Strict Determinism Rules
* **No system time**: Never call `datetime.now()`, `time.time()`, or `uuid.uuid4()`. Use `workflow.now()`, `workflow.uuid4()`.
* **No network/file IO**: Never query databases, call REST APIs, or read files inside workflow logic. Move all IO into activities.
* **No standard threading or async task spawning**: Avoid native `asyncio.gather` or threads. Use `workflow.start_activity()` or `workflow.execute_activity()`.
* **No non-deterministic constructs**: Do not iterate over dicts (where ordering is arbitrary in some runtimes), or use random number generators. Use `workflow.random()`.
* **No standard sleep**: Do not use `time.sleep()` or `asyncio.sleep()`. Use `await workflow.sleep()`.

### Idempotency Guidelines for Activities
Activities can fail and be retried arbitrarily by the Temporal server. Therefore, every activity must be idempotent:
* **Unique Request Keys**: Generate a unique hash for each ingestion payload or product record. Check if the hash already exists in Postgres/Haystack before executing writes.
* **Transactions**: Wrap database writes in transactions so that partial failures are rolled back cleanly.

---

## Security & Service Interceptors

* **Authentication interceptors**: gRPC methods authenticate caller credentials using `ServicePermissionInterceptor`, ensuring authorization tokens are valid and have the correct scope.
* **Attenuated Execution**: Running federated tools inside `execute_federated_tool` wraps them inside a `FederatedToolCallContext` containing the target tenant ID, restricting database/context operations to the active tenant boundaries.

---

## Workflow Testing Pattern

To test Temporal workflow orchestrations without waiting for real-world time-based triggers, utilize Temporal's time-skipping capabilities in tests.

```python
import pytest
from temporalio.testing import WorkflowEnvironment
from contextunity.worker.workflows.harvest import HarvestWorkflow

@pytest.mark.asyncio
async def test_harvest_workflow():
    # Use start_time_skipping to automatically fast-forward sleep and schedule times
    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with env.get_worker(
            task_queue="harvest-tasks",
            workflows=[HarvestWorkflow],
            activities=[mock_download_activity, mock_parse_activity],
        ):
            handle = await env.client.start_workflow(
                HarvestWorkflow.run,
                "supplier_key",
                id="test-harvest-id",
                task_queue="harvest-tasks",
            )
            result = await handle.result()
            assert result.status == "success"
            assert result.processed_count == 100
```

---

## Configuration Settings

The Worker is configured using the following environment variables (mapped to the `WorkerConfig` Pydantic schema):

| Environment Variable | Default Value | Description |
|----------------------|---------------|-------------|
| `WORKER_PORT` | `50052` | Port for the gRPC service daemon. |
| `TEMPORAL_HOST` | `localhost:7233` | Address of the Temporal Server cluster. |
| `TEMPORAL_NAMESPACE`| `default` | Namespace context for workflow isolation. |
| `REDIS_URL` | `redis://localhost:6379/2` | Cache storage and job logging. |
| `SUBAGENT_SANDBOX_ENV`| `local` | Sandbox type: `local`, `docker`, or `modal`. |

---

## Golden Paths & Runbooks

### Adding a Temporal Workflow
1. Create your workflow code in `contextunity/worker/workflows/` (e.g. `my_workflow.py`). Decorate the class with `@workflow.defn`.
2. Define the workflow entry point decorated with `@workflow.run`.
3. Create corresponding activity functions in `contextunity/worker/activities/` decorated with `@activity.defn`.
4. Register the workflows and activities under a named queue using `WorkerRegistry` in `contextunity/worker/core/registry.py`.
5. Write an integration test using the `WorkflowEnvironment.start_time_skipping()` pattern.

### Adding Orchestrated Tool Execution
1. Wrap the target platform or federated tool inside a Temporal activity function.
2. Inject the caller's attenuated `ContextToken` into the activity payload to verify permission boundaries.
3. Call `activity.execute()` within your deterministic workflow loop, capturing any exceptions.
4. Log status ticks back to the Brain trace service periodically using the `BrainClient` gRPC interface.

### Adding a Temporal Schedule
1. Define a schedule config payload inside `schedules.py` or within the database schema.
2. Initialize the client connection and call `client.create_schedule()` specifying execution options (intervals, start times, actions).
3. Verify schedule registration in the Temporal Web UI (`localhost:8080`).
