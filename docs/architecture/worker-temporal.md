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
    ├── workflow_dispatch.py # PATH L type-name → run_* map
    ├── memory_synthesis.py # Temporal thin adapter
    ├── memory_synthesis_contracts.py
    ├── memory_synthesis_extract.py
    ├── memory_synthesis_runtime.py # shared run_memory_synthesis
    ├── embedding_enrichment.py # Temporal thin adapter
    ├── embedding_enrichment_contracts.py
    ├── embedding_enrichment_runtime.py # shared claim/attempt/fail + PATH L composition
    └── retention.py     # Fail-closed tombstone for the removed legacy job
```

---

## CRITICAL Constraint: Worker is Infrastructure Only

**ContextWorker MUST NOT contain domain or business logic:**
* **Allowed**: Temporal worker setups, engines (Temporal/Huey), schedules, gRPC worker services, generic orchestrator workflows.
* **Forbidden**: Product mapping rules, harvester parsers, data cleaning, translation transformers, taxonomy configurations.

All domain logic must reside in dedicated projects (such as `/projects/`) or services, and be loaded dynamically as activities. The Worker only coordinates execution natively.

`MemorySynthesisWorkflow` is the Phase 3 exception for platform memory maintenance: it batches old episodes, applies bounded PII policy, writes BrainCells through Brain RPCs, updates BrainSynapse Q evidence, prunes expired Blackboard records through Brain, and writes DLQ-0 failure envelopes. It must not create BrainEngrams or decide Consolidation Cycle consolidation. Runtime requests cannot override the Brain endpoint, DLQ file path, or feature gate; Worker config owns those values.

Its production triggers use the existing authorized Worker paths. Admin callers use
`contextworker memory-synthesis`; scheduled and threshold callers invoke
`StartWorkflow` (or `RegisterSchedules`) with workflow type
`MemorySynthesisWorkflow`, task queue `memory-synthesis`, and exactly one request
payload argument. The payload's `trigger_mode` must equal the configured
`WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE`; mismatches are rejected before any Brain call.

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

ContextWorker is **one service**. gRPC is the public API; Temporal (or Huey) is the execution backend — not a second Worker container in compose.

| Startup | Command | Behavior |
|---------|---------|----------|
| **Default serve** | `python -m contextunity.worker` / `contextworker serve` | gRPC on port 50052. If `WORKER_ENGINE=temporal`, also co-starts Temporal queue pollers **in the same process**. If `WORKER_ENGINE=huey`, gRPC only (PATH L). |
| **Poller-only (optional scale-out)** | `python -m contextunity.worker --temporal` | Temporal loop only — no gRPC. Use only when deliberately scaling pollers (e.g. systemd extra unit); **docker compose uses a single `worker` service**. |

Placement matrix: [local-prod-parity.md](local-prod-parity.md).

### PATH L (local / no Temporal server) vs PATH T (Temporal)

| | PATH L | PATH T |
|--|--------|--------|
| When | `WORKER_ENGINE=huey`, `contextunity local up`, gRPC Worker without Temporal | `… --temporal` + Temporal server |
| Shared core | `run_<job>(…)` in `*_runtime.py` — **no** `temporalio` / Huey imports | Same `run_<job>` |
| Triggers | CLI one-shot (`contextworker memory-synthesis`, …); Huey `start_workflow` **must call** `run_*` | Temporal `@workflow` / `@activity` thin adapters; schedules |
| Schedules | Huey periodic **or** fail-closed `schedules_require_temporal` | Temporal `Schedule` |
| Forbidden | Simulate-success (“completed” without side effects) | Business logic inside workflow (non-deterministic) |

```text
CLI / Huey / Temporal activity
        │
        ▼
   run_<job>(request)     ← single business implementation
        │
        ▼
   Brain SDK / DLQ / events
```

Platform jobs today:

| Job | Shared core | PATH L | PATH T |
|-----|-------------|--------|--------|
| Memory Synthesis | `run_memory_synthesis` | CLI `contextworker memory-synthesis`; Huey `MemorySynthesisWorkflow` → same `run_*` | `MemorySynthesisWorkflow` activity |
| Embedding enrichment | `claim_embedding_jobs` / `attempt_embedding_job` / `fail_embedding_job`; PATH L `run_embedding_enrichment` composes them | CLI `contextworker embedding-enrichment`; Huey `EmbeddingEnrichmentSweepWorkflow` | workflow owns deterministic retry/backoff; three thin Brain activities call the same primitives |

Huey `RegisterSchedules` is **fail-closed** (use Temporal or CLI). Product vector E2E for embedding lives on Phase 3 M09 tasks; engine parity is tracked in the planner dual-runtime plan.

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
| `WORKER_TENANTS` | `` | Required comma-separated allowlist for Memory Synthesis tenant writes. |
| `WORKER_MEMORY_SYNTHESIS_ENABLED` | `false` | Enables the gated Phase 3 MemorySynthesisWorkflow path. |
| `WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE` | `admin` | Allowed trigger mode: `scheduled`, `threshold`, or `admin`. |
| `WORKER_MEMORY_SYNTHESIS_BATCH_SIZE` | `100` | Maximum old episodes per synthesis batch. |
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
