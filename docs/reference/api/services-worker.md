# ContextWorker

Generated from Python AST and docstrings with Griffe.

Component: `services-worker`
Package: `contextunity.worker`
Code path: `services/worker`
Role: Workflow/job execution, scheduling, Worker service API.

Modules: `31`  
Public classes/functions/methods: `67`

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

### Function `main`

```python
main(ctx, temporal: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'main', 'name': 'bool'}, {'arguments': ["'--temporal'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start Temporal worker instead of gRPC service'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = False, modules: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'main', 'name': 'Optional'}, 'slice': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'main', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'main', 'name': 'str'}}}, {'arguments': ["'--modules'", "'-m'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal modules to run (default: all discovered)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, temporal_host: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'main', 'name': 'Optional'}, 'slice': {'cls': 'ExprName', 'member': 'main', 'name': 'str'}}, {'arguments': ["'--temporal-host'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal server address (default: TEMPORAL_HOST env)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, log_level: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'main', 'name': 'str'}, {'arguments': ["'--log-level'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Log level'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = 'INFO')
```

CLI entry point. Backwards-compatible argument routing.

### Function `run_temporal`

```python
run_temporal(modules: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'run_temporal', 'name': 'Optional'}, 'slice': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'run_temporal', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'run_temporal', 'name': 'str'}}}, {'arguments': ["'--modules'", "'-m'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal modules to run'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, temporal_host: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'run_temporal', 'name': 'Optional'}, 'slice': {'cls': 'ExprName', 'member': 'run_temporal', 'name': 'str'}}, {'arguments': ["'--temporal-host'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Temporal server address'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, log_level: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'str'}, {'arguments': ["'--log-level'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Log level'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'run_temporal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = 'INFO')
```

Start Temporal worker mode.

### Function `serve`

```python
serve()
```

Start the gRPC service.

### Function `setup_logging`

```python
setup_logging(level: str = 'INFO')
```

Setup logging configuration.

## `contextunity.worker.config`

Path: `services/worker/src/contextunity/worker/config.py`

Configuration for contextunity.worker.

### Class `WorkerConfig`

```python
class WorkerConfig
```

Configuration for contextunity.worker.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> WorkerConfig
```

Load worker config through the unified config loader.

## `contextunity.worker.core`

Path: `services/worker/src/contextunity/worker/core/__init__.py`

contextunity.worker Core - Temporal worker infrastructure.

## `contextunity.worker.core.brain_token`

Path: `services/worker/src/contextunity/worker/core/brain_token.py`

Worker → Brain service token factory.

### Function `get_brain_service_token`

```python
get_brain_service_token()
```

Return a cached ContextToken for Worker → Brain calls.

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
get_module(name: str) -> Optional[ModuleConfig]
```

Get a registered module by name.

### Function `get_queues`

```python
get_queues() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_queues', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'get_queues', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'get_queues', 'name': 'ModuleConfig'}}], 'implicit': True}]
```

Get unique queues and their modules.

### Function `register`

```python
register(name: str, queue: str, workflows: list[type[Any]] | None = None, activities: list[Callable[{'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'register', 'name': 'Any'}], 'implicit': True}]] | None = None) -> None
```

Register a worker module.

## `contextunity.worker.core.worker`

Path: `services/worker/src/contextunity/worker/core/worker.py`

Temporal Worker Factory.

### Function `create_worker`

```python
create_worker(client: Client, queue: str, workflows: list[type[Any]] | None = None, activities: list[Any] | None = None) -> Worker
```

Create a Temporal worker for a specific queue.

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
get_task_status(workflow_id: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_task_status', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_task_status', 'name': 'Any'}], 'implicit': True}]
```

Get the status of a running task/workflow.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register_schedules', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register_schedules', 'name': 'Any'}], 'implicit': True}]]) -> int
```

Register recurring schedules.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[Any], kwargs: Any = {}) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_workflow', 'name': 'str'}, {'cls': 'ExprName', 'member': 'start_workflow', 'name': 'Any'}], 'implicit': True}]
```

Start a durable or background workflow.

## `contextunity.worker.engines.huey_engine`

Path: `services/worker/src/contextunity/worker/engines/huey_engine.py`

Huey task execution engine.

### Class `HueyEngine`

```python
class HueyEngine
```

Huey-backed local task execution engine.

### Function `get_huey`

```python
get_huey() -> RedisHuey
```

Resolve, configure, and return the singleton RedisHuey instance.

## `contextunity.worker.engines.huey_engine.HueyEngine`

Path: `services/worker/src/contextunity/worker/engines/huey_engine.py`

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_task_status', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_task_status', 'name': 'object'}], 'implicit': True}]
```

Fetch the execution status of a Huey-simulated workflow.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register_schedules', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register_schedules', 'name': 'object'}], 'implicit': True}]]) -> int
```

Register recurring schedules within the Huey engine.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[object], kwargs: object = {}) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_workflow', 'name': 'str'}, {'cls': 'ExprName', 'member': 'start_workflow', 'name': 'object'}], 'implicit': True}]
```

Simulate enqueuing a workflow task in Huey for local execution.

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
get_task_status(workflow_id: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_task_status', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_task_status', 'name': 'Any'}], 'implicit': True}]
```

Get workflow status from Temporal.

### Function `register_schedules`

```python
register_schedules(project_id: str, tenant_id: str, schedules: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register_schedules', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register_schedules', 'name': 'Any'}], 'implicit': True}]]) -> int
```

Register schedules in Temporal.

### Function `start_workflow`

```python
start_workflow(unit: ContextUnit, workflow_type: str, tenant_id: str, task_queue: str, workflow_args: list[Any], kwargs: Any = {}) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_workflow', 'name': 'str'}, {'cls': 'ExprName', 'member': 'start_workflow', 'name': 'Any'}], 'implicit': True}]
```

Start a durable workflow in Temporal.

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
register_all(registry)
```

Register all job workflows and activities into the worker registry.

## `contextunity.worker.jobs.orchestrator`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

Durable orchestration workflows for contextunity.worker.

### Class `ExecuteGraphWorkflow`

```python
class ExecuteGraphWorkflow
```

Temporal workflow that durably executes one Router graph run.

### Class `ExecuteToolWorkflow`

```python
class ExecuteToolWorkflow
```

Temporal workflow that durably executes one registered tool call.

### Function `execute_federated_tool`

```python
execute_federated_tool(tool_name: str, args: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'execute_federated_tool', 'name': 'str'}, {'cls': 'ExprName', 'member': 'execute_federated_tool', 'name': 'Any'}], 'implicit': True}], tenant_id: str) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'execute_federated_tool', 'name': 'str'}, {'cls': 'ExprName', 'member': 'execute_federated_tool', 'name': 'Any'}], 'implicit': True}]
```

Execute a registered tool inside the Worker runtime for one tenant.

### Function `execute_router_graph`

```python
execute_router_graph(graph_name: str, payload: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'execute_router_graph', 'name': 'str'}, {'cls': 'ExprName', 'member': 'execute_router_graph', 'name': 'Any'}], 'implicit': True}], tenant_id: str) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'execute_router_graph', 'name': 'str'}, {'cls': 'ExprName', 'member': 'execute_router_graph', 'name': 'Any'}], 'implicit': True}]
```

Execute a compiled Router graph for one tenant.

### Function `register_all`

```python
register_all(registry: WorkerRegistry) -> None
```

Register module items into the Worker container.

## `contextunity.worker.jobs.orchestrator.ExecuteGraphWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

### Function `run`

```python
run(graph_name: str, tenant_id: str, payload: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'run', 'name': 'str'}, {'cls': 'ExprName', 'member': 'run', 'name': 'Any'}], 'implicit': True}] | None = None) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'run', 'name': 'str'}, {'cls': 'ExprName', 'member': 'run', 'name': 'Any'}], 'implicit': True}]
```

Execute the graph execution workflow loop.

## `contextunity.worker.jobs.orchestrator.ExecuteToolWorkflow`

Path: `services/worker/src/contextunity/worker/jobs/orchestrator.py`

### Function `run`

```python
run(tool_name: str, tenant_id: str, args: Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'run', 'name': 'str'}, {'cls': 'ExprName', 'member': 'run', 'name': 'Any'}], 'implicit': True}] | None = None) -> Dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'run', 'name': 'str'}, {'cls': 'ExprName', 'member': 'run', 'name': 'Any'}], 'implicit': True}]
```

Execute the tool execution workflow loop.

## `contextunity.worker.jobs.retention`

Path: `services/worker/src/contextunity/worker/jobs/retention.py`

Episodic memory retention and fact distillation job.

### Function `main`

```python
main()
```

Run the CLI retention job runner.

### Function `run_retention`

```python
run_retention(tenant_id: str = 'default', retention_days: int = 30, batch_size: int = 100, distill: bool = False, brain_endpoint: str = 'brain.contextunity.ts.net:50051', dry_run: bool = False) -> RetentionStats
```

Run episodic memory retention cleanup.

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
create_schedule(client: Client, schedule_id: str, workflow: Callable[{'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'create_schedule', 'name': 'Any'}], 'implicit': True}], task_queue: str, cron: str, args: Optional[List[Any]] = None, workflow_id: Optional[str] = None) -> str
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
list_schedules(client: Client | None = None, temporal_host: str | None = None) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'list_schedules', 'name': 'str'}, {'cls': 'ExprName', 'member': 'list_schedules', 'name': 'Any'}], 'implicit': True}]]
```

List all schedules.

### Function `main`

```python
main()
```

Run the CLI schedule command runner.

### Function `pause_schedule`

```python
pause_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Pause a schedule.

### Function `unpause_schedule`

```python
unpause_schedule(schedule_id: str, client: Client | None = None, temporal_host: str | None = None) -> bool
```

Unpause a schedule.

## `contextunity.worker.schemas`

Path: `services/worker/src/contextunity/worker/schemas.py`

Centralized schemas for contextunity.worker.

### Class `EpisodeDict`

```python
class EpisodeDict
```

A single episode from Brain memory.

### Class `RetentionStats`

```python
class RetentionStats
```

Result of an episodic memory retention cleanup job.

## `contextunity.worker.server`

Path: `services/worker/src/contextunity/worker/server.py`

gRPC server bootstrap for contextunity.worker.

### Function `serve`

```python
serve() -> None
```

Start the gRPC server for Worker Service.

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

### Function `ExecuteCode`

```python
ExecuteCode(request, context)
```

Execute a small segment of agent-generated code (sandboxed).

### Function `GetTaskStatus`

```python
GetTaskStatus(request, context)
```

Get status of a running workflow/task.

### Function `RegisterSchedules`

```python
RegisterSchedules(request, context)
```

Register project schedules into Temporal.

### Function `StartWorkflow`

```python
StartWorkflow(request, context)
```

Start a durable workflow via Temporal or Huey.
