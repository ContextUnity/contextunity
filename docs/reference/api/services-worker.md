# ContextWorker

Generated from Python AST and docstrings with Griffe.

Component: `services-worker`
Package: `contextunity.worker`
Code path: `services/worker`
Role: Workflow/job execution, scheduling, Worker service API.

Modules: `58`
Public classes/functions/methods: `165`

## `contextunity.worker`

Path: `services/worker/src/contextunity/worker/__init__.py`

contextunity.worker - Temporal Worker Infrastructure for ContextUnity.

## `contextunity.worker.__main__`

Path: `services/worker/src/contextunity/worker/__main__.py`

contextunity.worker — unified entry point.

### Function `main`

```python
main()
```

Run the Worker CLI application.

## `contextunity.worker.cli`

Path: `services/worker/src/contextunity/worker/cli.py`

contextunity.worker CLI entry point.

### Function `embedding_enrichment`

```python
embedding_enrichment(tenant: Annotated[str | None, {'arguments': ["'--tenant'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embedding_enrichment', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant ID (required unless WORKER_TENANTS has exactly one entry)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embedding_enrichment', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Run one on-demand embedding enrichment sweep (PATH L; no Temporal).

### Function `main`

```python
main(ctx, temporal: Annotated[bool, {'arguments': ["'--temporal'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start Temporal worker instead of gRPC service'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, modules: Annotated[list[str] | None, {'arguments': ["'--modules'", "'-m'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal modules to run (default: all discovered)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, temporal_host: Annotated[str | None, {'arguments': ["'--temporal-host'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal server address (default: TEMPORAL_HOST env)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, log_level: Annotated[str, {'arguments': ["'--log-level'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Log level'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'INFO') -> None
```

CLI entry point. Backwards-compatible argument routing.

### Function `memory_synthesis`

```python
memory_synthesis(tenant: Annotated[str | None, {'arguments': ["'--tenant'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant ID (required unless WORKER_TENANTS has exactly one entry)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, older_than_days: Annotated[int, {'arguments': ["'--older-than-days'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'min', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'max', 'value': '3650'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 30, batch_size: Annotated[int, {'arguments': ["'--batch-size'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'min', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'max', 'value': '1000'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 100, dry_run: Annotated[bool, {'arguments': ["'--dry-run'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Report only, no writes'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'memory_synthesis', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Run one on-demand Memory Synthesis batch.

### Function `run_temporal`

```python
run_temporal(modules: Annotated[list[str] | None, {'arguments': ["'--modules'", "'-m'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal modules to run'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, temporal_host: Annotated[str | None, {'arguments': ["'--temporal-host'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal server address'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, log_level: Annotated[str, {'arguments': ["'--log-level'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Log level'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'INFO') -> None
```

Start Temporal worker mode.

### Function `serve`

```python
serve() -> None
```

Start the gRPC service.

### Function `setup_logging`

```python
setup_logging(level: str = 'INFO') -> None
```

Setup logging configuration.

## `contextunity.worker.config`

Path: `services/worker/src/contextunity/worker/config.py`

Configuration for contextunity.worker.

### Class `EmbeddingEnrichmentConfig`

```python
class EmbeddingEnrichmentConfig
```

Bounded Worker sweep and terminal-failure settings.

### Class `TraceArtifactOffloadProfile`

```python
class TraceArtifactOffloadProfile
```

C0-only S3/R2/MinIO destination for opaque Shield ciphertext.

### Class `WorkerConfig`

```python
class WorkerConfig
```

Configuration for contextunity.worker.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> WorkerConfig
```

Load worker config through the unified config loader (no mesh I/O).

### Function `reset_config`

```python
reset_config() -> None
```

Reset Worker config and every config-derived authentication resource.

### Function `resolve_runtime_endpoints`

```python
resolve_runtime_endpoints(config: WorkerConfig) -> WorkerConfig
```

Resolve mesh endpoints via Redis discovery (service process only).

### Function `set_config`

```python
set_config(config: WorkerConfig) -> None
```

Install a WorkerConfig singleton (used after runtime endpoint resolution).

## `contextunity.worker.config.TraceArtifactOffloadProfile`

Path: `services/worker/src/contextunity/worker/config.py`

### Function `validate_endpoint`

```python
validate_endpoint() -> TraceArtifactOffloadProfile
```

## `contextunity.worker.config.WorkerConfig`

Path: `services/worker/src/contextunity/worker/config.py`

### Function `validate_memory_runtime_gates`

```python
validate_memory_runtime_gates() -> WorkerConfig
```

Fail before scheduling when memory jobs cannot satisfy their contracts.

## `contextunity.worker.core`

Path: `services/worker/src/contextunity/worker/core/__init__.py`

contextunity.worker Core - Temporal worker infrastructure.

## `contextunity.worker.core.brain_token`

Path: `services/worker/src/contextunity/worker/core/brain_token.py`

Worker-owned Brain client factory for maintenance jobs.

### Function `create_brain_client`

```python
create_brain_client(*, host: str, allowed_tenants: Iterable[str]) -> BrainClient
```

Create a maintenance client with Worker identity and explicit tenant scope.

### Function `ensure_brain_signing_backend`

```python
ensure_brain_signing_backend() -> AuthBackend
```

Return the Worker-owned backend without consulting process-global auth.

### Function `reset_brain_signing_backend`

```python
reset_brain_signing_backend() -> None
```

Clear the Worker-owned backend cache for config reloads and tests.

### Function `resolve_brain_project_id`

```python
resolve_brain_project_id() -> str
```

Return the project identity used by the Worker Brain credential.

## `contextunity.worker.core.exceptions`

Path: `services/worker/src/contextunity/worker/core/exceptions.py`

Exception hierarchy for contextunity.worker.

### Class `ContextworkerError`

```python
class ContextworkerError
```

Base exception for contextunity.worker.

### Class `WorkerValidationError`

```python
class WorkerValidationError
```

Input or data validation failed.

## `contextunity.worker.core.registry`

Path: `services/worker/src/contextunity/worker/core/registry.py`

Worker Module Registry.

### Class `ModuleConfig`

```python
class ModuleConfig
```

Configuration for a registered worker module.

### Class `WorkerRegistry`

```python
class WorkerRegistry
```

Registry for worker modules.

### Function `get_registry`

```python
get_registry() -> WorkerRegistry
```

Get or create the global worker registry.

## `contextunity.worker.core.registry.WorkerRegistry`

Path: `services/worker/src/contextunity/worker/core/registry.py`

### Function `disable_module`

```python
disable_module(name: str) -> None
```

Disable a module.

### Function `discover_plugins`

```python
discover_plugins() -> None
```

Discover and register modules from installed packages.

### Function `enable_module`

```python
enable_module(name: str) -> None
```

Enable a module.

### Function `get_all_modules`

```python
get_all_modules() -> list[ModuleConfig]
```

Get all registered modules.

### Function `get_enabled_modules`

```python
get_enabled_modules() -> list[ModuleConfig]
```

Get all enabled modules.

### Function `get_module`

```python
get_module(name: str) -> ModuleConfig | None
```

Get a registered module by name.

### Function `get_queues`

```python
get_queues() -> dict[str, list[ModuleConfig]]
```

Get unique queues and their modules.

### Function `register`

```python
register(name: str, queue: str, workflows: list[WorkflowClass] | None = None, activities: list[ActivityCallable] | None = None) -> None
```

Register a worker module.

## `contextunity.worker.core.temporal_client`

Path: `services/worker/src/contextunity/worker/core/temporal_client.py`

Shared Temporal client construction for Worker runtimes.

### Function `connect_temporal_client`

```python
connect_temporal_client(host: str) -> Client
```

Connect with the converter required by typed workflow/activity contracts.

## `contextunity.worker.core.tenant_gate`

Path: `services/worker/src/contextunity/worker/core/tenant_gate.py`

Shared tenant allowlist policy for Worker-owned background jobs.

### Function `is_reserved_worker_tenant`

```python
is_reserved_worker_tenant(tenant_id: str, *, allow_documentation: bool) -> bool
```

Return whether a job must reject a reserved tenant.

### Function `ordered_worker_tenants`

```python
ordered_worker_tenants(raw: str) -> list[str]
```

Preserve config order while dropping blank and duplicate tenant IDs.

### Function `worker_tenants`

```python
worker_tenants(raw: str) -> set[str]
```

Return the explicit Worker tenant allowlist.

## `contextunity.worker.core.worker`

Path: `services/worker/src/contextunity/worker/core/worker.py`

Temporal Worker Factory.

### Function `create_worker`

```python
create_worker(client: Client, queue: str, workflows: list[WorkflowClass] | None = None, activities: list[ActivityCallable] | None = None) -> Worker
```

Create a Temporal worker for one task queue.

### Function `get_temporal_client`

```python
get_temporal_client(host: str | None = None) -> Client
```

Get Temporal client connection (host from config if not provided).

### Function `run_workers`

```python
run_workers(modules: list[str] | None = None, temporal_host: str | None = None) -> None
```

Run Temporal workers for specified modules.

## `contextunity.worker.core.worker_sdk`

Path: `services/worker/src/contextunity/worker/core/worker_sdk.py`

Agentic Workflow SDK — base class for AI agent workflows.

### Class `AgenticWorkflow`

```python
class AgenticWorkflow
```

Base class for Temporal workflows that orchestrate contextunity.router.agents.

## `contextunity.worker.core.worker_sdk.AgenticWorkflow`

Path: `services/worker/src/contextunity/worker/core/worker_sdk.py`

### Function `execute_agent_loop`

```python
execute_agent_loop(agent_id: str, instructions: str, input_unit)
```

Execute an agent loop via contextunity.router.

## `contextunity.worker.decorators`

Path: `services/worker/src/contextunity/worker/decorators.py`

gRPC error handling decorators for contextunity.worker.

### Function `grpc_error_handler`

```python
grpc_error_handler(method: Callable[P, Coroutine[object, object, ContextUnit]]) -> Callable[P, Coroutine[object, object, ContextUnit]]
```

Wrap a unary gRPC method with the worker's error response factory.

## `contextunity.worker.engines`

Path: `services/worker/src/contextunity/worker/engines/__init__.py`

Task engines for contextunity.worker.

## `contextunity.worker.engines.base`

Path: `services/worker/src/contextunity/worker/engines/base.py`

Base interface for worker execution engines.

### Class `BaseTaskEngine`

```python
class BaseTaskEngine
```

Abstract interface for task execution engines (Temporal, Huey, etc.).

## `contextunity.worker.engines.base.BaseTaskEngine`

Path: `services/worker/src/contextunity/worker/engines/base.py`

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Get the status of a running task/workflow.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[ContextUnitPayload]) -> int
```

Register recurring schedules.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[object], kwargs: object = {}) -> ContextUnitPayload
```

Start a durable or background workflow.

## `contextunity.worker.engines.huey_engine`

Path: `services/worker/src/contextunity/worker/engines/huey_engine.py`

Huey PATH L engine: ``StartWorkflow`` → shared ``run_*``.

### Class `HueyEngine`

```python
class HueyEngine
```

Local Huey engine with real ``run_*`` dispatch.

### Function `get_huey`

```python
get_huey() -> RedisHuey
```

Return singleton RedisHuey (requires REDIS_URL).

## `contextunity.worker.engines.huey_engine.HueyEngine`

Path: `services/worker/src/contextunity/worker/engines/huey_engine.py`

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Return stored status for ``workflow_id``.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[ContextUnitPayload]) -> int
```

Fail-closed unless ``schedules`` is empty.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[object], kwargs: object = {}) -> ContextUnitPayload
```

Dispatch to shared ``run_*``; return honest status.

## `contextunity.worker.engines.temporal_engine`

Path: `services/worker/src/contextunity/worker/engines/temporal_engine.py`

Temporal task execution engine.

### Class `TemporalEngine`

```python
class TemporalEngine
```

Task engine backed by Temporal.io (Production standard).

## `contextunity.worker.engines.temporal_engine.TemporalEngine`

Path: `services/worker/src/contextunity/worker/engines/temporal_engine.py`

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Get workflow status from Temporal.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[ContextUnitPayload]) -> int
```

Register schedules in Temporal.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[object], kwargs: object = {}) -> ContextUnitPayload
```

Start a durable workflow in Temporal.

## `contextunity.worker.helpers`

Path: `services/worker/src/contextunity/worker/helpers.py`

Worker gRPC helpers — re-exports from core SDK.

## `contextunity.worker.interceptors`

Path: `services/worker/src/contextunity/worker/interceptors.py`

gRPC interceptor for contextunity.worker permission enforcement.

### Class `WorkerPermissionInterceptor`

```python
class WorkerPermissionInterceptor
```

Worker-specific permission interceptor.

## `contextunity.worker.jobs`

Path: `services/worker/src/contextunity/worker/jobs/__init__.py`

Worker background job definitions and orchestrators.

### Function `register_all`

```python
register_all(registry: WorkerRegistry) -> None
```

Register all job workflows and activities into the worker registry.

## `contextunity.worker.jobs.embedding_enrichment`

Path: `services/worker/src/contextunity/worker/jobs/embedding_enrichment.py`

Temporal adapter for embedding enrichment.

### Class `EmbeddingEnrichmentSweepWorkflow`

```python
class EmbeddingEnrichmentSweepWorkflow
```

Run deterministic retry timing around Brain-owned attempt activities.

### Function `attempt_embedding_job_activity`

```python
attempt_embedding_job_activity(request: EmbeddingAttemptRequest) -> EmbeddingAttemptResult
```

Run one Brain-owned provider attempt without retry waiting.

### Function `claim_embedding_jobs_activity`

```python
claim_embedding_jobs_activity(request: EmbeddingEnrichmentRequest) -> EmbeddingClaimResult
```

Claim one bounded reference-only batch through Brain.

### Function `fail_embedding_job_activity`

```python
fail_embedding_job_activity(request: EmbeddingFailureRequest) -> EmbeddingFailureResult
```

Record terminal failure and one redacted DLQ event.

### Function `register_all`

```python
register_all(registry: WorkerRegistry) -> None
```

Register the embedding enrichment queue (workflow + shared-core activity).

## `contextunity.worker.jobs.embedding_enrichment.EmbeddingEnrichmentSweepWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/embedding_enrichment.py`

### Function `run`

```python
run(request: EmbeddingEnrichmentWorkflowRequest) -> EmbeddingEnrichmentResult
```

Run one tenant sweep with Temporal-owned bounded retry timing.

## `contextunity.worker.jobs.embedding_enrichment_contracts`

Path: `services/worker/src/contextunity/worker/jobs/embedding_enrichment_contracts.py`

Typed Worker contracts for embedding enrichment activities and workflow state.

### Class `EmbeddingAttemptRequest`

```python
class EmbeddingAttemptRequest
```

One provider attempt for a previously leased job.

### Class `EmbeddingAttemptResult`

```python
class EmbeddingAttemptResult
```

Redacted result of one Brain-owned provider attempt.

### Class `EmbeddingBrainClient`

```python
class EmbeddingBrainClient
```

Minimal Brain SDK seam used by Worker activities.

### Class `EmbeddingClaimResult`

```python
class EmbeddingClaimResult
```

Activity response containing only a sweep summary and job references.

### Class `EmbeddingEnrichmentRequest`

```python
class EmbeddingEnrichmentRequest
```

Tenant-scoped request consumed by a Brain-calling activity.

### Class `EmbeddingEnrichmentResult`

```python
class EmbeddingEnrichmentResult
```

Redacted sweep result containing only counts and statuses.

### Class `EmbeddingEnrichmentWorkflowRequest`

```python
class EmbeddingEnrichmentWorkflowRequest
```

Operator-resolved deterministic retry policy for one Temporal run.

### Class `EmbeddingFailureRequest`

```python
class EmbeddingFailureRequest
```

Terminal failure request with a typed, content-free error code.

### Class `EmbeddingFailureResult`

```python
class EmbeddingFailureResult
```

Redacted terminal-write result returned to the workflow.

### Class `EmbeddingJobReference`

```python
class EmbeddingJobReference
```

Reference-only lease payload returned by Brain.

## `contextunity.worker.jobs.embedding_enrichment_contracts.EmbeddingBrainClient`

Path: `services/worker/src/contextunity/worker/jobs/embedding_enrichment_contracts.py`

### Function `claim_cell_embedding_jobs`

```python
claim_cell_embedding_jobs(*, tenant_id: str, limit: int) -> list[ContextUnitPayload]
```

### Function `embed_claimed_cell`

```python
embed_claimed_cell(*, tenant_id: str, job_id: str, lease_id: str) -> ContextUnitPayload
```

### Function `fail_cell_embedding_job`

```python
fail_cell_embedding_job(*, tenant_id: str, job_id: str, lease_id: str, error_code: str) -> ContextUnitPayload
```

## `contextunity.worker.jobs.embedding_enrichment_runtime`

Path: `services/worker/src/contextunity/worker/jobs/embedding_enrichment_runtime.py`

Embedding enrichment runtime (``run_embedding_enrichment``).

### Class `EmbeddingAttemptDecision`

```python
class EmbeddingAttemptDecision
```

Engine-neutral action after one provider attempt.

### Function `attempt_embedding_job`

```python
attempt_embedding_job(request: EmbeddingAttemptRequest, *, brain: EmbeddingBrainClient | None = None) -> EmbeddingAttemptResult
```

Execute exactly one provider attempt; this activity never sleeps or retries.

### Function `claim_embedding_jobs`

```python
claim_embedding_jobs(request: EmbeddingEnrichmentRequest, *, brain: EmbeddingBrainClient | None = None) -> tuple[EmbeddingEnrichmentResult, list[EmbeddingJobReference]]
```

Claim one bounded batch without provider work or retry waiting.

### Function `decide_embedding_attempt`

```python
decide_embedding_attempt(outcome: EmbeddingAttemptResult, *, previous_error: str, attempt_index: int, max_attempts: int) -> EmbeddingAttemptDecision
```

Apply the shared retry/terminal policy used by both Worker engines.

### Function `fail_embedding_job`

```python
fail_embedding_job(request: EmbeddingAttemptRequest, *, error_code: str, brain: EmbeddingBrainClient | None = None) -> bool
```

Record one terminal failure and emit its redacted DLQ event.

### Function `is_terminal_error`

```python
is_terminal_error(error_code: str | None) -> bool
```

Identify fail-closed provider/configuration errors that must not spin.

### Function `run_embedding_enrichment`

```python
run_embedding_enrichment(request: EmbeddingEnrichmentWorkflowRequest, *, brain: EmbeddingBrainClient | None = None, sleep: SleepFn | None = None, active_guard: ActiveGuard | None = None) -> EmbeddingEnrichmentResult
```

Claim, attempt, and fail one tenant embedding batch.

### Function `workflow_request_for_tenant`

```python
workflow_request_for_tenant(tenant_id: str) -> EmbeddingEnrichmentWorkflowRequest
```

Snapshot operator retry policy before entering deterministic workflow code.

## `contextunity.worker.jobs.memory_synthesis`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis.py`

Memory Synthesis Workflow foundation for Phase 3 M06.

### Class `MemorySynthesisWorkflow`

```python
class MemorySynthesisWorkflow
```

Temporal workflow that executes bounded memory synthesis as one activity.

### Function `register_all`

```python
register_all(registry: WorkerRegistry) -> None
```

Register Memory Synthesis workflow and activity.

### Function `run_memory_synthesis_activity`

```python
run_memory_synthesis_activity(request: MemorySynthesisRequest) -> ContextUnitPayload
```

Temporal activity wrapper for one Memory Synthesis run.

## `contextunity.worker.jobs.memory_synthesis.MemorySynthesisWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis.py`

### Function `run`

```python
run(request: MemorySynthesisRequest) -> ContextUnitPayload
```

Run one Memory Synthesis workflow instance.

## `contextunity.worker.jobs.memory_synthesis_contracts`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_contracts.py`

Contracts for the Phase 3 Memory Synthesis workflow.

### Class `BrainSynthesisClient`

```python
class BrainSynthesisClient
```

Brain SDK methods used by the synthesis activity.

### Class `MemorySynthesisCandidate`

```python
class MemorySynthesisCandidate
```

Candidate BrainCell produced from old conversation_records before policy filtering.

### Class `MemorySynthesisEvidenceRefs`

```python
class MemorySynthesisEvidenceRefs
```

Bounded terminal evidence returned identically by PATH L and PATH T.

### Class `MemorySynthesisRequest`

```python
class MemorySynthesisRequest
```

Runtime request for one bounded Memory Synthesis batch.

### Class `MemorySynthesisResult`

```python
class MemorySynthesisResult
```

Result summary for one Memory Synthesis run.

### Class `MemorySynthesisRunRef`

```python
class MemorySynthesisRunRef
```

Immutable tenant/run/trace correlation for one synthesis invocation.

### Class `MemorySynthesisStepRef`

```python
class MemorySynthesisStepRef
```

Raw-content-free reference to one bounded synthesis lifecycle step.

## `contextunity.worker.jobs.memory_synthesis_contracts.BrainSynthesisClient`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_contracts.py`

### Function `apply_conversation_retention`

```python
apply_conversation_retention(*, tenant_id: str, record_ids: list[UUID], cutoff: datetime, hold_evidence_hash: str) -> ConversationRetentionReceipt
```

### Function `enqueue_cell_embedding`

```python
enqueue_cell_embedding(*, tenant_id: str, cell_id: str, content_hash: str) -> ContextUnitPayload
```

### Function `finalize_execution_trace`

```python
finalize_execution_trace(*, terminal_trace: TerminalTraceWire) -> TraceFinalizationReceipt
```

### Function `get_conversation_history_stats`

```python
get_conversation_history_stats(*, tenant_id: str) -> ConversationHistoryStats
```

### Function `get_embedding_capability`

```python
get_embedding_capability(*, tenant_id: str) -> ContextUnitPayload
```

### Function `prune_expired_blackboard`

```python
prune_expired_blackboard(*, tenant_id: str) -> int
```

### Function `query_conversation_history`

```python
query_conversation_history(*, tenant_id: str, projection: Literal['older_than'], older_than_days: int, limit: int) -> Sequence[SynthesisConversationRecord]
```

### Function `report_fault_occurrence`

```python
report_fault_occurrence(occurrence: FaultOccurrence) -> DebugCase
```

### Function `update_synapse_q`

```python
update_synapse_q(*, synapse_id: str, q_action: float | None = None, q_hypothesis: float | None = None, q_relevance: float | None = None, fault_class: str | None = None, status: str | None = None, metadata: JsonDict | None = None, review_id: str | None = None, event_id: str | None = None) -> ContextUnitPayload
```

### Function `upsert_cell`

```python
upsert_cell(*, cell_kind: CellKind, content: str, tenant_id: str | None = None, cell_id: str | None = None, user_id: str | None = None, metadata: JsonDict | None = None, scope_path: str | None = None, content_hash: str | None = None, source_type: str = 'manual', source_ref: str | None = None, confidence: float = 0.5, visibility: CellVisibility = 'tenant') -> ContextUnitPayload
```

## `contextunity.worker.jobs.memory_synthesis_extract`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_extract.py`

Candidate extraction for Memory Synthesis.

### Function `candidate_hash`

```python
candidate_hash(*, tenant_id: str, user_id: str, fact_key: str, content: str) -> str
```

Build the synthesis-owned identity for one logical fact slot.

### Function `dedupe_candidates`

```python
dedupe_candidates(candidates: list[MemorySynthesisCandidate]) -> tuple[list[MemorySynthesisCandidate], int]
```

Merge duplicates by content hash, then by normalized content identity.

### Function `extract_candidate_cells`

```python
extract_candidate_cells(conversation_records: Sequence[SynthesisConversationRecord], *, tenant_id: str) -> list[MemorySynthesisCandidate]
```

Extract deterministic candidate BrainCells from old conversation_records.

## `contextunity.worker.jobs.memory_synthesis_observer`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_observer.py`

Typed terminal Trace and UDB observer for Memory Synthesis.

### Class `MemorySynthesisObserver`

```python
class MemorySynthesisObserver
```

One backend-neutral observer shared by PATH L and PATH T adapters.

## `contextunity.worker.jobs.memory_synthesis_observer.MemorySynthesisObserver`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_observer.py`

### Function `finalize`

```python
finalize(result: MemorySynthesisResult, *, writer: DlqWriter) -> MemorySynthesisResult
```

Persist linked negative evidence then one immutable terminal Trace.

### Function `record_step`

```python
record_step(name: str, *, status: SynthesisStepStatus = 'succeeded', error_code: str | None = None) -> MemorySynthesisStepRef
```

Append one closed raw-content-free lifecycle step.

## `contextunity.worker.jobs.memory_synthesis_persistence`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_persistence.py`

Bounded BrainCell persistence and embedding enqueue for synthesis.

### Class `SynthesisPersistenceOutcome`

```python
class SynthesisPersistenceOutcome
```

Exact bounded persistence counts and successfully durable candidates.

### Function `persist_synthesis_candidates`

```python
persist_synthesis_candidates(*, client: BrainSynthesisClient, writer: DlqWriter, candidates: list[MemorySynthesisCandidate], tenant_id: str, run_id: str, concurrency: int) -> SynthesisPersistenceOutcome
```

Upsert and enqueue every candidate with one bounded concurrency limit.

## `contextunity.worker.jobs.memory_synthesis_preflight`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_preflight.py`

Fail-closed Brain embedding readiness preflight for synthesis.

### Function `embedding_capability_degradation_transition`

```python
embedding_capability_degradation_transition(capability: Mapping[str, object]) -> ServiceDegradationTransition | None
```

Map only the closed successful Brain capability states.

### Function `embedding_preflight_result`

```python
embedding_preflight_result(*, client: BrainSynthesisClient, writer: DlqWriter, tenant_id: str, run_id: str) -> MemorySynthesisResult | None
```

Return a terminal result when Brain cannot durably enrich new cells.

## `contextunity.worker.jobs.memory_synthesis_runtime`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_runtime.py`

Runtime implementation for Memory Synthesis.

### Function `run_memory_synthesis`

```python
run_memory_synthesis(request: MemorySynthesisRequest | None = None, *, brain: BrainSynthesisClient | None = None, dlq_writer: DlqWriter | None = None) -> MemorySynthesisResult
```

Run one gated Memory Synthesis batch.

### Function `run_to_wire`

```python
run_to_wire(result: MemorySynthesisResult) -> ContextUnitPayload
```

Return a JSON-serializable wire dict for Temporal and CLI callers.

## `contextunity.worker.jobs.memory_synthesis_support`

Path: `services/worker/src/contextunity/worker/jobs/memory_synthesis_support.py`

Operator policy and event helpers for Memory Synthesis.

### Function `default_cli_tenant`

```python
default_cli_tenant() -> str | None
```

Return the sole allowlisted Worker tenant, if configured.

### Function `rejected_result`

```python
rejected_result(request: MemorySynthesisRequest, run_id: str, reason: str) -> MemorySynthesisResult
```

Build a policy-rejected synthesis result.

### Function `reset_tenant_round_robin`

```python
reset_tenant_round_robin() -> None
```

Reset process-local tenant rotation for tests.

### Function `runtime_request`

```python
runtime_request(request: MemorySynthesisRequest | None) -> MemorySynthesisRequest
```

Resolve an explicit request or the next operator-owned scheduled request.

### Function `update_synthesis_synapses`

```python
update_synthesis_synapses(brain: BrainSynthesisClient, accepted: list[MemorySynthesisCandidate], run_id: str) -> int
```

Apply one idempotent Q update per referenced Synapse.

### Function `workflow_request_for_tenant`

```python
workflow_request_for_tenant(tenant_id: str) -> JsonDict
```

Build the operator-owned Temporal request for one tenant schedule.

### Function `write_synthesis_dlq`

```python
write_synthesis_dlq(dlq_writer: DlqWriter, *, exc: BaseException, event_type: str, error_code: str, tenant_id: str, run_id: str, retryable: bool, fault_class: FaultClass, metadata: JsonDict, content_hash: str | None = None) -> None
```

Write a redacted typed synthesis failure envelope.

## `contextunity.worker.jobs.orchestrator`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

Temporal workflows for tool/graph orchestration.

### Class `ExecuteGraphWorkflow`

```python
class ExecuteGraphWorkflow
```

Run one Router graph as a Temporal activity.

### Class `ExecuteToolWorkflow`

```python
class ExecuteToolWorkflow
```

Run one federated tool call as a Temporal activity.

### Function `register_all`

```python
register_all(registry: WorkerRegistry) -> None
```

Register orchestrator workflows/activities.

## `contextunity.worker.jobs.orchestrator.ExecuteGraphWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

### Function `run`

```python
run(graph_name: str, tenant_id: str, payload: ContextUnitPayload | None = None) -> ContextUnitPayload
```

## `contextunity.worker.jobs.orchestrator.ExecuteToolWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

### Function `run`

```python
run(tool_name: str, tenant_id: str, args: ToolPayload | None = None) -> ToolResult
```

## `contextunity.worker.jobs.orchestrator_activities`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator_activities.py`

Tool/graph Temporal activities.

### Function `execute_federated_tool`

```python
execute_federated_tool(tool_name: str, args: ToolPayload, tenant_id: str) -> ToolResult
```

Execute a registered tool inside the Worker runtime for one tenant.

### Function `execute_router_graph`

```python
execute_router_graph(graph_name: str, payload: ContextUnitPayload, tenant_id: str) -> ContextUnitPayload
```

Execute a compiled Router graph for one tenant.

## `contextunity.worker.jobs.retention`

Path: `services/worker/src/contextunity/worker/jobs/retention.py`

Removed legacy retention entrypoint.

### Function `main`

```python
main() -> None
```

Reject direct execution of the removed retention module.

### Function `run_retention`

```python
run_retention() -> None
```

Reject the removed ungated retention workflow.

## `contextunity.worker.jobs.workflow_dispatch`

Path: `services/worker/src/contextunity/worker/jobs/workflow_dispatch.py`

Shared Phase 3 workflow preparation and PATH L execution.

### Class `RegisteredWorkflowInvocation`

```python
class RegisteredWorkflowInvocation
```

Operator-resolved invocation shared by Huey and Temporal adapters.

### Function `prepare_registered_workflow`

```python
prepare_registered_workflow(workflow_type: str, workflow_args: list[object], *, tenant_id: str) -> RegisteredWorkflowInvocation
```

Resolve one Phase 3 workflow request identically for Huey and Temporal.

### Function `registered_workflow_types`

```python
registered_workflow_types() -> frozenset[str]
```

Return Phase 3 workflow types supported by both execution engines.

### Function `run_prepared_workflow`

```python
run_prepared_workflow(invocation: RegisteredWorkflowInvocation) -> ContextUnitPayload
```

Execute a prepared invocation through the engine-neutral runtime.

### Function `run_registered_workflow`

```python
run_registered_workflow(workflow_type: str, workflow_args: list[object], *, tenant_id: str) -> ContextUnitPayload
```

Prepare and execute one registered workflow through shared business logic.

## `contextunity.worker.local`

Path: `services/worker/src/contextunity/worker/local.py`

Local factory for ContextWorker gracefully degraded execution.

### Function `create_local_worker`

```python
create_local_worker()
```

Create a gracefully degraded local Worker service.

## `contextunity.worker.schedules`

Path: `services/worker/src/contextunity/worker/schedules.py`

Temporal Schedules utilities for contextunity.worker.

### Class `ScheduleConfig`

```python
class ScheduleConfig
```

Configuration for a scheduled Temporal workflow.

### Function `create_schedule`

```python
create_schedule(client: Client, schedule_id: str, workflow: str, task_queue: str, cron: str, args: list[JsonValue] | None = None, workflow_id: str | None = None, overlap_skip: bool = False) -> str
```

Create a Temporal schedule for a workflow.

### Function `delete_schedule`

```python
delete_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Delete a schedule by ID.

### Function `get_temporal_client`

```python
get_temporal_client(host: str | None = None) -> Client
```

Get Temporal client (host from config if not provided).

### Function `list_schedules`

```python
list_schedules(client: Client | None = None, temporal_host: str | None = None) -> list[dict[str, str | None]]
```

List all schedules.

### Function `main`

```python
main() -> None
```

Run the CLI schedule command runner.

### Function `pause_schedule`

```python
pause_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Pause a schedule.

### Function `schedule_config_from_wire`

```python
schedule_config_from_wire(data: ContextUnitPayload) -> ScheduleConfig
```

Build ``ScheduleConfig`` from a manifest/RPC schedule dictionary.

### Function `unpause_schedule`

```python
unpause_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Unpause a schedule.

## `contextunity.worker.schemas`

Path: `services/worker/src/contextunity/worker/schemas.py`

Centralized schemas for contextunity.worker.

### Class `ConversationRecordDict`

```python
class ConversationRecordDict
```

A single conversation_record from Brain memory.

### Class `RetentionStats`

```python
class RetentionStats
```

Result of an conversation history memory retention cleanup job.

## `contextunity.worker.server`

Path: `services/worker/src/contextunity/worker/server.py`

gRPC Worker server bootstrap.

### Function `serve`

```python
serve() -> None
```

Start gRPC serve; co-start Temporal pollers if ``WORKER_ENGINE=temporal``.

## `contextunity.worker.service`

Path: `services/worker/src/contextunity/worker/service.py`

WorkerService - gRPC service for contextunity.worker.

### Class `WorkerService`

```python
class WorkerService
```

gRPC service for contextunity.worker.

## `contextunity.worker.service.WorkerService`

Path: `services/worker/src/contextunity/worker/service.py`

### Function `ArchiveExecutionTraceArtifact`

```python
ArchiveExecutionTraceArtifact(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Persist opaque Shield ciphertext to one C0-selected offload profile.

### Function `ExecuteCode`

```python
ExecuteCode(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Execute a small segment of agent-generated code (sandboxed).

### Function `GetTaskStatus`

```python
GetTaskStatus(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Get status of a running workflow/task.

### Function `PurgeExecutionTraceArtifactArchive`

```python
PurgeExecutionTraceArtifactArchive(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Delete one exact archived ciphertext object after Brain authorization.

### Function `RegisterSchedules`

```python
RegisterSchedules(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Register project schedules into Temporal.

### Function `RestoreExecutionTraceArtifact`

```python
RestoreExecutionTraceArtifact(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Read and identity-verify one opaque archived envelope.

### Function `StartWorkflow`

```python
StartWorkflow(request: ContextUnitProto, context: ServicerContext[ContextUnitProto, ContextUnitProto]) -> ContextUnitProto
```

Start a durable workflow via Temporal or Huey.

## `contextunity.worker.trace_artifact_archive`

Path: `services/worker/src/contextunity/worker/trace_artifact_archive.py`

C0-selected S3-compatible cold storage for opaque Shield artifact envelopes.

### Class `S3TraceArtifactArchive`

```python
class S3TraceArtifactArchive
```

Store and restore ciphertext under exact attempt identity without deduplication.

### Class `TraceArtifactArchiveError`

```python
class TraceArtifactArchiveError
```

Bounded archive failure that never includes provider/object-store detail.

## `contextunity.worker.trace_artifact_archive.S3TraceArtifactArchive`

Path: `services/worker/src/contextunity/worker/trace_artifact_archive.py`

### Function `archive`

```python
archive(envelope: ProtectedExecutionTraceArtifactEnvelope, *, source_revision: int) -> ExecutionTraceArtifactArchiveReceipt
```

### Function `purge`

```python
purge(receipt: ExecutionTraceArtifactArchiveReceipt) -> None
```

### Function `restore`

```python
restore(receipt: ExecutionTraceArtifactArchiveReceipt) -> ProtectedExecutionTraceArtifactEnvelope
```

## `contextunity.worker.types`

Path: `services/worker/src/contextunity/worker/types.py`

Worker-local type aliases (Temporal engines, schedules, registry).
