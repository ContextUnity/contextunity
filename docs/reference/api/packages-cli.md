# ContextUnity CLI

Generated from Python AST and docstrings with Griffe.

Component: `packages-cli`
Package: `contextunity.cli`
Code path: `packages/cli`
Role: Unified local platform CLI, config commands, local supervisor, operational entrypoints.

Modules: `22`  
Public classes/functions/methods: `70`

## `contextunity.cli`

Path: `packages/cli/src/contextunity/cli/__init__.py`

ContextUnity CLI — unified local development interface.

## `contextunity.cli.command_contracts`

Path: `packages/cli/src/contextunity/cli/command_contracts.py`

Reusable CLI command contract schema and registry.

### Class `CommandContract`

```python
class CommandContract
```

Typed contract for one CLI command behavior.

### Function `find_command_contract`

```python
find_command_contract(command: str) -> CommandContract | None
```

Find one command contract by exact command text.

### Function `list_command_contracts`

```python
list_command_contracts() -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'list_command_contracts', 'name': 'CommandContract'}, '...'], 'implicit': True}]
```

Return immutable list of known CLI command contracts.

### Function `render_contracts_markdown`

```python
render_contracts_markdown(contracts: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'render_contracts_markdown', 'name': 'CommandContract'}, '...'], 'implicit': True}]) -> str
```

Render command contracts as a markdown table.

## `contextunity.cli.commands`

Path: `packages/cli/src/contextunity/cli/commands/__init__.py`

CLI commands module.

## `contextunity.cli.commands.config`

Path: `packages/cli/src/contextunity/cli/commands/config.py`

Configuration management commands for ContextUnity CLI.

### Function `config_init`

```python
config_init(yes: bool = {'arguments': ['False', "'--yes'", "'-y'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-confirm overwrite prompts for existing config/env files.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}) -> None
```

Create local config skeleton in CU_CONFIG_DIR or ~/.contextunity.

### Function `config_show`

```python
config_show(json: bool = {'arguments': ['False', "'--json'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output in JSON format.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}, show_secrets: bool = {'arguments': ['False', "'--show-secrets'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Show full secret values (default: masked in output).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}) -> None
```

Show resolved profiles and configuration status.

## `contextunity.cli.config`

Path: `packages/cli/src/contextunity/cli/config.py`

CLI configuration for ContextUnity.

### Class `CliConfig`

```python
class CliConfig
```

CLI configuration loaded from ``contextunity.yml``.

### Class `CliSection`

```python
class CliSection
```

CLI-specific settings from ``contextunity.yml → cli:`` section.

### Class `ExternalServiceSection`

```python
class ExternalServiceSection
```

Optional external service connectivity for local CLI runtime.

### Class `TuiSection`

```python
class TuiSection
```

TUI-specific settings from ``contextunity.yml → cli.tui:`` section.

### Function `get_cli_config`

```python
get_cli_config() -> CliConfig
```

Get the cached CliConfig singleton, creating on first call.

### Function `get_project_root`

```python
get_project_root() -> Path
```

Get the project root directory (where workspace pyproject.toml lives).

### Function `reset_cli_config`

```python
reset_cli_config() -> None
```

Reset the cached singleton (for tests only).

## `contextunity.cli.local`

Path: `packages/cli/src/contextunity/cli/local/__init__.py`

Local platform package — supervisor, service commands, and network utilities.

## `contextunity.cli.local.env`

Path: `packages/cli/src/contextunity/cli/local/env.py`

Local platform utilities — service commands, env, and network probes.

### Function `build_service_command`

```python
build_service_command(name: str) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'build_service_command', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'build_service_command', 'name': 'str'}}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'build_service_command', 'name': 'str'}, 'operator': '|', 'right': 'None'}], 'implicit': True}]
```

Return (cmd, cwd) for launching a managed service as a subprocess.

### Function `build_service_env`

```python
build_service_env() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_service_env', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_service_env', 'name': 'str'}], 'implicit': True}]
```

Build canonical subprocess environment for managed services.

### Function `check_endpoint_reachable`

```python
check_endpoint_reachable(endpoint: str, timeout_s: float = 0.8) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'check_endpoint_reachable', 'name': 'bool'}, {'cls': 'ExprName', 'member': 'check_endpoint_reachable', 'name': 'str'}], 'implicit': True}]
```

Best-effort TCP reachability probe for external service endpoint.

### Function `redact_endpoint_for_display`

```python
redact_endpoint_for_display(endpoint: str) -> str
```

Redact credentials from endpoint-like values while preserving host:port.

### Function `setup_cli_logging`

```python
setup_cli_logging() -> None
```

Configure colored CLI logs once per process.

## `contextunity.cli.local.supervisor`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

LocalSupervisor — manages lifecycle of gracefully degraded local services.

### Class `LocalSupervisor`

```python
class LocalSupervisor
```

Manages the lifecycle of gracefully degraded local services.

## `contextunity.cli.local.supervisor.LocalSupervisor`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

### Function `get_external_services_status`

```python
get_external_services_status() -> list[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_external_services_status', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_external_services_status', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_external_services_status', 'name': 'bool'}, {'cls': 'ExprName', 'member': 'get_external_services_status', 'name': 'str'}], 'implicit': True}]]
```

Return probe status for configured external services.

### Function `print_external_services_status`

```python
print_external_services_status() -> None
```

Print external service reachability summary.

### Function `run_forever`

```python
run_forever()
```

Run all services until interrupted.

### Function `shutdown`

```python
shutdown()
```

Gracefully stop all managed services.

### Function `start_grpc_servers`

```python
start_grpc_servers(mode: str = 'embedded')
```

Initialize and start the lightweight gRPC servers.

## `contextunity.cli.local.view`

Path: `packages/cli/src/contextunity/cli/local/view.py`

View (Django) service lifecycle — migrations, startup, and subprocess management.

### Function `start_view_service`

```python
start_view_service(mode: str, env_overrides: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'str'}, {'cls': 'ExprName', 'member': 'start_view_service', 'name': 'str'}], 'implicit': True}], subprocesses: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_view_service', 'name': 'bytes'}}], 'implicit': True}], reader_tasks: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'asyncio'}, {'cls': 'ExprName', 'member': None, 'name': 'Task'}]}, 'slice': 'None'}], 'implicit': True}], stream_output_fn: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_view_service', 'name': 'bytes'}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'start_view_service', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_view_service', 'name': 'Any'}, {'cls': 'ExprName', 'member': 'start_view_service', 'name': 'Any'}, 'None'], 'implicit': True}}], 'implicit': True}]) -> None
```

Spawn the Django development server as a subprocess.

## `contextunity.cli.main`

Path: `packages/cli/src/contextunity/cli/main.py`

ContextUnity CLI — unified entry point.

### Function `contracts`

```python
contracts(json: bool = {'arguments': ['False', "'--json'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output contracts in JSON format.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}, out: str | None = {'arguments': ['None', "'--out'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Write contracts export to a manual file path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}, format: str = {'arguments': ["'markdown'", "'--format'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Export format for --out: markdown or json.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}) -> None
```

Show typed command behavior contracts for implemented CLI commands.

### Function `local_brain_export`

```python
local_brain_export(output: str = {'arguments': ["'./brain-export-v1'", "'--output'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output directory for the portable archive.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}, tenant: list[str] = {'arguments': [{'cls': 'ExprList', 'elements': ["'default'"]}, "'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant IDs to export (repeatable).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}, db_path: str = {'arguments': ["'~/.contextunity/brain_local.sqlite3'", "'--db-path'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to local SQLite brain database.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}) -> None
```

Export local Brain data to a portable archive (v1).

### Function `local_brain_validate`

```python
local_brain_validate(archive: str = {'arguments': ['...', {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}, 'name': 'help', 'value': "'Path to the portable archive directory.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}) -> None
```

Validate a portable Brain archive before import.

### Function `local_create_view_admin`

```python
local_create_view_admin() -> None
```

Create a Django superuser for the local View admin panel.

### Function `local_up_command`

```python
local_up_command(reload: bool = {'arguments': ['False', "'--reload'", "'-r'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-reload services on code changes (dev mode).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}, tui: bool = {'arguments': ['False', "'--tui'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Launch TUI with per-service log tabs.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}) -> None
```

Start the fully local, gracefully degraded platform.

### Function `main_callback`

```python
main_callback(ctx, config_dir: str | None = {'arguments': ['None', "'--config-dir'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to the directory containing configuration files.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}) -> None
```

Global callback — passes CLI-level options to subcommands via context.

### Function `status`

```python
status() -> None
```

Check running services and external integrations.

### Function `up`

```python
up(ctx, reload: bool = {'arguments': ['False', "'--reload'", "'-r'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-reload services on code changes (dev mode).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}, tui: bool = {'arguments': ['False', "'--tui'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Launch TUI with per-service log tabs.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}) -> None
```

Start local platform with config-driven Redis/Shield wiring.

### Function `version`

```python
version() -> None
```

Show ContextUnity version.

## `contextunity.cli.project_registry_schema`

Path: `packages/cli/src/contextunity/cli/project_registry_schema.py`

Reusable contracts for Router project registration introspection payloads.

### Class `GraphEdgeRegistration`

```python
class GraphEdgeRegistration
```

Graph edge entry exposed by Router introspection.

### Class `GraphNodeRegistration`

```python
class GraphNodeRegistration
```

Graph node entry exposed by Router introspection.

### Class `GraphRegistration`

```python
class GraphRegistration
```

Graph registration entry exposed by Router introspection.

### Class `PolicyRegistration`

```python
class PolicyRegistration
```

Policy section exposed by Router introspection.

### Class `ProjectRegistration`

```python
class ProjectRegistration
```

Top-level project registration payload for CLI/TUI consumers.

### Class `ServiceRegistration`

```python
class ServiceRegistration
```

Service toggles exposed by Router introspection.

### Class `ToolRegistration`

```python
class ToolRegistration
```

Tool entry exposed by Router introspection.

### Function `extract_project_registrations`

```python
extract_project_registrations(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'extract_project_registrations', 'name': 'str'}, {'cls': 'ExprName', 'member': 'extract_project_registrations', 'name': 'object'}], 'implicit': True}]) -> list[ProjectRegistration]
```

Extract and normalize project registrations from introspection payload.

### Function `normalize_project_registration`

```python
normalize_project_registration(raw: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'normalize_project_registration', 'name': 'str'}, {'cls': 'ExprName', 'member': 'normalize_project_registration', 'name': 'object'}], 'implicit': True}]) -> ProjectRegistration
```

Normalize one raw project payload into a typed reusable contract.

## `contextunity.cli.tui`

Path: `packages/cli/src/contextunity/cli/tui/__init__.py`

TUI package — Textual-based supervisor dashboard.

### Function `run_tui`

```python
run_tui(reload: bool = False) -> None
```

## `contextunity.cli.tui.app`

Path: `packages/cli/src/contextunity/cli/tui/app.py`

TUI mode for LocalSupervisor — Textual app with per-service log tabs.

### Class `SupervisorTUI`

```python
class SupervisorTUI
```

ContextUnity Local Platform — TUI.

## `contextunity.cli.tui.app.SupervisorTUI`

Path: `packages/cli/src/contextunity/cli/tui/app.py`

### Function `action_restart_all`

```python
action_restart_all() -> None
```

### Function `action_show_projects`

```python
action_show_projects() -> None
```

Switch to Projects tab and refresh.

### Function `action_switch_tab`

```python
action_switch_tab(tab_id: str) -> None
```

### Function `compose`

```python
compose() -> ComposeResult
```

### Function `on_mount`

```python
on_mount() -> None
```

### Function `on_shutdown`

```python
on_shutdown() -> None
```

### Function `on_tabbed_content_tab_activated`

```python
on_tabbed_content_tab_activated(event) -> None
```

Refresh projects whenever the Projects tab is activated.

## `contextunity.cli.tui.config`

Path: `packages/cli/src/contextunity/cli/tui/config.py`

TUI Config tab renderer — extracted from tui.py for modularity.

### Function `render_config_tab`

```python
render_config_tab(log: RichLog) -> None
```

Render configuration details into the Config tab RichLog widget.

## `contextunity.cli.tui.projects`

Path: `packages/cli/src/contextunity/cli/tui/projects.py`

Project-card UI helpers for CLI TUI.

### Class `ProjectCard`

```python
class ProjectCard
```

Single project column in the Projects tab.

### Function `introspect_registrations`

```python
introspect_registrations() -> list[ProjectRegistration]
```

Call IntrospectRegistrations on the local Router via gRPC.

### Function `render_project_content`

```python
render_project_content(project_id: str, data: ProjectRegistration) -> str
```

Render one project card body.

## `contextunity.cli.tui.services`

Path: `packages/cli/src/contextunity/cli/tui/services.py`

TUI subprocess lifecycle — start, stop, restart managed services.

### Class `ServiceProcessManager`

```python
class ServiceProcessManager
```

Owns subprocess lifecycle for TUI-managed services.

## `contextunity.cli.tui.services.ServiceProcessManager`

Path: `packages/cli/src/contextunity/cli/tui/services.py`

### Function `clear_killed`

```python
clear_killed() -> None
```

### Function `close_pipes`

```python
close_pipes() -> None
```

Close stdout pipes to unblock any threads blocked on readline().

### Function `is_intentionally_killed`

```python
is_intentionally_killed(pid: int) -> bool
```

Check if a PID was killed by us (suppress crash log).

### Function `kill_all`

```python
kill_all() -> None
```

Send SIGTERM to all process groups without blocking waits.

### Function `restart_one`

```python
restart_one(name: str) -> [bytes]
```

Stop then start a single service.  Returns the new Popen.

### Function `start_all`

```python
start_all(services: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_all', 'name': 'str'}, '...'], 'implicit': True}]) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'start_all', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_all', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_all', 'name': 'bytes'}}], 'implicit': True}]
```

Start every service.  Returns {name: proc} map for reader setup.

### Function `start_one`

```python
start_one(name: str) -> [bytes]
```

Start a single service and return the Popen handle.

### Function `stop_all`

```python
stop_all() -> None
```

Two-phase bulk shutdown: SIGTERM all, then wait with SIGKILL fallback.

### Function `stop_one`

```python
stop_one(name: str) -> None
```

Stop a single service subprocess.

## `contextunity.cli.tui.widgets`

Path: `packages/cli/src/contextunity/cli/tui/widgets.py`

BufferedRichLog — RichLog with ring buffer and automatic reflow on resize.

### Class `BufferedRichLog`

```python
class BufferedRichLog
```

RichLog that stores raw lines and re-renders on terminal resize.

## `contextunity.cli.tui.widgets.BufferedRichLog`

Path: `packages/cli/src/contextunity/cli/tui/widgets.py`

### Function `on_resize`

```python
on_resize(event: Resize) -> None
```

Reflow content when widget width changes.

### Function `write`

```python
write(content: object, width: int | None = None, expand: bool = False, shrink: bool = True, scroll_end: bool | None = None, animate: bool = False) -> BufferedRichLog
```

Write content and store raw text in ring buffer.

## `contextunity.cli.watcher`

Path: `packages/cli/src/contextunity/cli/watcher.py`

File watcher utility for contextunity CLI.

### Function `watch_and_reload`

```python
watch_and_reload(on_change: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'watch_and_reload', 'name': 'str'}]}, 'None'], 'implicit': True}], debounce_ms: int = 500, project_root: Path | None = None) -> None
```

Watch service paths and call on_change(service_name) when files change.
