# ContextUnity CLI

Generated from Python AST and docstrings with Griffe.

Component: `packages-cli`
Package: `contextunity.cli`
Code path: `packages/cli`
Role: Unified local platform CLI, config commands, local supervisor, operational entrypoints.

Modules: `61`
Public classes/functions/methods: `190`

## `contextunity.cli`

Path: `packages/cli/src/contextunity/cli/__init__.py`

ContextUnity CLI — unified local development interface.

## `contextunity.cli.auth`

Path: `packages/cli/src/contextunity/cli/auth.py`

Operator auth — local credentials (core) and Shield session (remote).

### Function `mint_shield_session_token`

```python
mint_shield_session_token(*, project_id: str, project_secret: str, shield_url: str) -> tuple[str, float]
```

Stage B — Shield IssueSessionToken with admin:read attenuation.

### Function `verify_stored_token`

```python
verify_stored_token(token_str: str) -> ContextToken
```

## `contextunity.cli.client`

Path: `packages/cli/src/contextunity/cli/client.py`

Thin CLI client — token resolution and SDK BrainClient factory.

### Class `CLIClient`

```python
class CLIClient
```

Operator-side client for umbrella CLI commands (remote-capable).

## `contextunity.cli.client.CLIClient`

Path: `packages/cli/src/contextunity/cli/client.py`

### Function `brain`

```python
brain() -> BrainClient
```

Return a BrainClient forwarding the resolved operator bearer.

### Function `forge`

```python
forge() -> None
```

### Function `resolve_brain_url`

```python
resolve_brain_url() -> str
```

### Function `resolve_router_url`

```python
resolve_router_url() -> str
```

### Function `resolve_token`

```python
resolve_token() -> ContextToken
```

Return the verified, decoded operator ``ContextToken``.

### Function `router`

```python
router() -> RouterClient
```

Return a RouterClient forwarding the resolved operator bearer.

### Function `shield`

```python
shield() -> None
```

### Function `worker`

```python
worker() -> None
```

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
list_command_contracts() -> tuple[CommandContract, ...]
```

Return immutable list of known CLI command contracts.

### Function `render_contracts_markdown`

```python
render_contracts_markdown(contracts: tuple[CommandContract, ...]) -> str
```

Render command contracts as a markdown table.

## `contextunity.cli.commands`

Path: `packages/cli/src/contextunity/cli/commands/__init__.py`

CLI commands module.

## `contextunity.cli.commands.agent`

Path: `packages/cli/src/contextunity/cli/commands/agent.py`

contextunity agent — run and inspect agent executions.

### Function `agent_run`

```python
agent_run(graph: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}, 'name': 'help', 'value': '"Registered graph/agent name, e.g. \'coder\'."'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}], tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, input_text: Annotated[str | None, {'arguments': ["'--input'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_run', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Execute a registered agent graph through ContextRouter.

### Function `agent_trace`

```python
agent_trace(trace_id: Annotated[UUID, {'arguments': [], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_trace', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_trace', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_trace', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_trace', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_trace', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_trace', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Read one terminal Execution Trace through Brain admin authority.

### Function `agent_traces`

```python
agent_traces(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, agent_id: Annotated[str | None, {'arguments': ["'--agent-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 50, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'agent_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Search agent execution traces through ContextBrain admin observability.

## `contextunity.cli.commands.auth`

Path: `packages/cli/src/contextunity/cli/commands/auth.py`

contextunity auth — remote Shield operator login.

### Function `auth_login`

```python
auth_login(profile: Annotated[str, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Credentials profile name (default: remote).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_REMOTE_PROFILE'}, url: Annotated[str | None, {'arguments': ["'--url'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Shield gRPC URL override.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Login via Shield IssueSessionToken and store credentials.

### Function `auth_logout`

```python
auth_logout(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_logout', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_REMOTE_PROFILE'}) -> None
```

Remove stored operator credentials.

### Function `auth_status`

```python
auth_status(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_REMOTE_PROFILE'}, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show stored operator credential status.

## `contextunity.cli.commands.cell_edges`

Path: `packages/cli/src/contextunity/cli/commands/cell_edges.py`

Read-only operator CLI over canonical Brain CellEdge traversal.

### Function `cell_edges_group`

```python
cell_edges_group() -> None
```

Keep `memory edges list` as an explicit stable command path.

### Function `list_cell_edges_command`

```python
list_cell_edges_command(tenant_id: Annotated[str, {'arguments': ["'--tenant'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], entrypoint_id: Annotated[list[str], {'arguments': ["'--entrypoint'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], scope_mode: Annotated[str, {'arguments': ["'--scope-mode'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'tenant', scope_path: Annotated[str | None, {'arguments': ["'--scope-path'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, scope_max_depth: Annotated[int | None, {'arguments': ["'--scope-max-depth'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, relation: Annotated[list[str], {'arguments': ["'--relation'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprList', 'elements': []}, max_hops: Annotated[int, {'arguments': ["'--max-hops'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 1, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 100, profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_cell_edges_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Traverse authorized topology only; Cell content is never projected.

## `contextunity.cli.commands.config`

Path: `packages/cli/src/contextunity/cli/commands/config.py`

Configuration management commands for ContextUnity CLI.

### Function `config_init`

```python
config_init(yes: Annotated[bool, {'arguments': ["'--yes'", "'-y'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_init', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-confirm overwrite prompts for existing config/env files.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_init', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Create local config skeleton in CU_CONFIG_DIR or ~/.contextunity.

### Function `config_show`

```python
config_show(json: Annotated[bool, {'arguments': ["'--json'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output in JSON format.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, show_secrets: Annotated[bool, {'arguments': ["'--show-secrets'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Show full secret values (default: masked in output).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'config_show', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show resolved profiles and configuration status.

## `contextunity.cli.commands.debug`

Path: `packages/cli/src/contextunity/cli/commands/debug.py`

Authorized, read-only operator views over Brain-owned UDB DebugCases.

### Function `debug_case`

```python
debug_case(case_id: Annotated[UUID, {'arguments': [], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}], tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, history_limit: Annotated[int, {'arguments': ["'--history-limit'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'min', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'max', 'value': '100'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 20, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_case', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show one DebugCase and bounded, raw-content-free history.

### Function `debug_cases`

```python
debug_cases(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, state: Annotated[DebugCaseState | None, {'arguments': ["'--state'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, minimum_fault_count: Annotated[int, {'arguments': ["'--minimum-fault-count'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'min', 'value': '1'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 1, trace_id: Annotated[UUID | None, {'arguments': ["'--trace-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, graph_run_id: Annotated[UUID | None, {'arguments': ["'--graph-run-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, recurring: Annotated[bool, {'arguments': ["'--recurring'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, limit: Annotated[int, {'arguments': ["'--limit'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'min', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'max', 'value': '100'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 20, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'debug_cases', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List bounded tenant-scoped DebugCases, optionally linked to a Trace/run.

## `contextunity.cli.commands.docs`

Path: `packages/cli/src/contextunity/cli/commands/docs.py`

Documentation-as-memory CLI commands backed by canonical BrainCells.

### Function `embed`

```python
embed(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embed', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embed', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embed', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embed', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, source_path: Annotated[str | None, {'arguments': ["'--source-path'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embed', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Only enqueue documentation from this source path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embed', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'embed', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Enqueue documentation cells for Brain-owned embedding generation.

### Function `generate`

```python
generate(from_proto: Annotated[Path | None, {'arguments': ["'--from-proto'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'dir_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, from_config: Annotated[Path | None, {'arguments': ["'--from-config'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'dir_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Generate documentation BrainCells from a proto or config file.

### Function `parse`

```python
parse(files: Annotated[list[Path] | None, {'arguments': ["'--files'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'dir_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, source_dir: Annotated[Path | None, {'arguments': ["'--source-dir'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'file_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'parse', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Parse [DOC:type] comments into documentation BrainCells.

### Function `search`

```python
search(query: Annotated[str, {'arguments': [], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}], tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, limit: Annotated[int, {'arguments': ["'--limit'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'min', 'value': '1'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'max', 'value': '100'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 20, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'search', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Search documentation BrainCells through Brain query_cells.

### Function `stats`

```python
stats(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show documentation and BrainCell counts from the admin RPC.

### Function `verify_embeddings`

```python
verify_embeddings(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Verify embedding metadata for documentation BrainCells.

## `contextunity.cli.commands.fault_spool`

Path: `packages/cli/src/contextunity/cli/commands/fault_spool.py`

Authorized operator commands for the Router-local FaultSpool.

### Function `discard`

```python
discard(record_id: Annotated[UUID, {'arguments': ["'--record-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'discard', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], disposition_id: Annotated[str, {'arguments': ["'--disposition-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'discard', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], reason_code: Annotated[str, {'arguments': ["'--reason-code'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'discard', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'discard', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local', router_url: Annotated[str | None, {'arguments': ["'--router-url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'discard', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'discard', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'discard', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Persist an explicit authorized policy disposition; it never deletes evidence.

### Function `list_records`

```python
list_records(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_records', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local', router_url: Annotated[str | None, {'arguments': ["'--router-url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_records', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_records', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_records', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 20, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_records', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List at most 100 sanitized records; tenant and delivery payload stay server-side.

### Function `purge_terminal`

```python
purge_terminal(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'purge_terminal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local', router_url: Annotated[str | None, {'arguments': ["'--router-url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'purge_terminal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'purge_terminal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'purge_terminal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Purge one C0-retained terminal batch; requires Router ``admin:write``.

### Function `replay`

```python
replay(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'replay', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local', router_url: Annotated[str | None, {'arguments': ["'--router-url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'replay', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'replay', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'replay', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Run one C0-bounded replay batch; requires Router ``admin:write``.

### Function `status`

```python
status(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local', router_url: Annotated[str | None, {'arguments': ["'--router-url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Read bounded tenant-free state; this command cannot trigger replay.

## `contextunity.cli.commands.forge`

Path: `packages/cli/src/contextunity/cli/commands/forge.py`

contextunity forge — umbrella admin commands via SDK BrainAdminMixin.

### Function `forge_conversations`

```python
forge_conversations(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_conversations', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], user: Annotated[str, {'arguments': ["'--user'", "'-u'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_conversations', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_conversations', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_conversations', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_conversations', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_conversations', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 50, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_conversations', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Read recent tenant/user-scoped Conversation History.

### Function `forge_memory`

```python
forge_memory(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_memory', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Memory layer statistics.

### Function `forge_status`

```python
forge_status(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List tenants and analytics summary.

### Function `forge_traces`

```python
forge_traces(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, session: Annotated[str | None, {'arguments': ["'--session'", "'-s'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 50, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_traces', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Search traces or list session traces.

## `contextunity.cli.commands.local_auth`

Path: `packages/cli/src/contextunity/cli/commands/local_auth.py`

contextunity local auth — operator login for the local stack.

### Function `local_auth_login`

```python
local_auth_login(tenant: Annotated[list[str], {'arguments': ["'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Project-dev scope: admin:read + allowed_tenants. Omit for local platform admin:all.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprList', 'elements': []}, profile: Annotated[str, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Credentials profile name (default: local).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_login', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}) -> None
```

Mint local HMAC operator token and store in credentials.json.

### Function `local_auth_logout`

```python
local_auth_logout(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_logout', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}) -> None
```

Remove stored local operator credentials.

### Function `local_auth_profiles`

```python
local_auth_profiles(as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_profiles', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List stored credential profile names.

### Function `local_auth_status`

```python
local_auth_status(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_auth_status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show stored local operator credential status.

### Function `run_local_auth_login`

```python
run_local_auth_login(*, tenants: tuple[str, ...] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}, profile: str = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_LOCAL_PROFILE'}) -> CredentialProfile
```

Mint and persist a local operator credential profile.

## `contextunity.cli.commands.local_data`

Path: `packages/cli/src/contextunity/cli/commands/local_data.py`

Local Brain data and diagnostic commands.

### Function `local_blackboard_smoke`

```python
local_blackboard_smoke(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant to write/read the smoke record under.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local-smoke', url: Annotated[str | None, {'arguments': ["'--url'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Brain gRPC endpoint (defaults to the configured local backend).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Prove a scoped Blackboard write/read round trip through SDK and gRPC.

### Function `local_create_forge_admin`

```python
local_create_forge_admin() -> None
```

Explain the token-auth replacement for the retired Django admin.

### Function `local_create_view_admin`

```python
local_create_view_admin() -> None
```

Deprecated View alias retained as a CLI migration message.

## `contextunity.cli.commands.memory`

Path: `packages/cli/src/contextunity/cli/commands/memory.py`

contextunity memory synapses — canonical BrainSynapse record/query/update-q commands.

### Function `outcomes_report`

```python
outcomes_report(trace_id: Annotated[str, {'arguments': ['...', "'--trace-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], graph_run_id: Annotated[str, {'arguments': ['...', "'--graph-run-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], verdict_digest: Annotated[str, {'arguments': ['...', "'--verdict-digest'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], observation_kind: Annotated[str, {'arguments': ['...', "'--kind'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], review_id: Annotated[str, {'arguments': ['...', "'--review-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], idempotency_key: Annotated[str, {'arguments': ['...', "'--idempotency-key'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', occurred_at: Annotated[str | None, {'arguments': ["'--occurred-at'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'outcomes_report', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Report one admin-authorized fact; Brain alone chooses learning updates.

### Function `synapses_query`

```python
synapses_query(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, action_type: Annotated[str | None, {'arguments': ["'--action-type'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, agent_id: Annotated[str | None, {'arguments': ["'--agent-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, node_role: Annotated[str | None, {'arguments': ["'--node-role'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, status: Annotated[str | None, {'arguments': ["'--status'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, scope_path: Annotated[str | None, {'arguments': ["'--scope-path'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, min_q: Annotated[float, {'arguments': ["'--min-q'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 0.6, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 5, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_query', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Query BrainSynapses ranked by q_composite.

### Function `synapses_record`

```python
synapses_record(agent_id: Annotated[str, {'arguments': ['...', "'--agent-id'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Agent/actor/node owner.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], action_type: Annotated[str, {'arguments': ['...', "'--action-type'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': '"e.g. \'plan\', \'tool_call\', \'route\'."'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, action_data: Annotated[str | None, {'arguments': ["'--action-data'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'JSON object string.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, node_role: Annotated[str, {'arguments': ["'--node-role'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'worker', status: Annotated[str, {'arguments': ["'--status'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'active', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_record', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Record one BrainSynapse learning trace.

### Function `synapses_update_q`

```python
synapses_update_q(synapse_id: Annotated[str, {'arguments': ['...', "'--synapse-id'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Target Synapse ID.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', q_action: Annotated[float | None, {'arguments': ["'--q-action'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, q_hypothesis: Annotated[float | None, {'arguments': ["'--q-hypothesis'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, q_relevance: Annotated[float | None, {'arguments': ["'--q-relevance'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, fault_class: Annotated[str | None, {'arguments': ["'--fault-class'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, review_id: Annotated[str | None, {'arguments': ["'--review-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, event_id: Annotated[str | None, {'arguments': ["'--event-id'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'synapses_update_q', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Update Q-values/fault/status on one tenant-owned BrainSynapse.

## `contextunity.cli.commands.router`

Path: `packages/cli/src/contextunity/cli/commands/router.py`

Router planning and manifest validation commands.

### Function `list_models`

```python
list_models(catalog: Annotated[Path, {'arguments': ["'--catalog'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_models', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_models', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'dir_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_models', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'list_models', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List the bounded, operator-approved model catalog.

### Function `validate`

```python
validate(manifest: Annotated[Path, {'arguments': ["'--manifest'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'dir_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Validate a project manifest against the current v1alpha8 contract.

## `contextunity.cli.commands.tenant`

Path: `packages/cli/src/contextunity/cli/commands/tenant.py`

contextunity tenant — read-only tenant admin commands via SDK BrainAdminMixin.

### Function `tenant_list`

```python
tenant_list(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_list', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

List tenants the caller may administer.

### Function `tenant_stats`

```python
tenant_stats(tenant: Annotated[str, {'arguments': ['...', "'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant to report stats for.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tenant_stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Analytics and memory-layer stats for one tenant.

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

### Class `ForgeSection`

```python
class ForgeSection
```

ContextForge local runtime options from ``contextunity.yml → forge:``.

### Class `TuiSection`

```python
class TuiSection
```

TUI-specific settings from ``contextunity.yml → cli.tui:`` section.

### Function `cli_fallback_dirs`

```python
cli_fallback_dirs() -> list[Path]
```

### Function `get_cli_config`

```python
get_cli_config() -> CliConfig
```

Get the cached CliConfig singleton, creating on first call.

### Function `get_project_root`

```python
get_project_root() -> Path
```

Monorepo root (``pyproject.toml`` + ``services/``), from cwd or package path.

### Function `reset_cli_config`

```python
reset_cli_config() -> None
```

Reset the cached singleton (for tests only).

## `contextunity.cli.introspection_client`

Path: `packages/cli/src/contextunity/cli/introspection_client.py`

CLI gRPC client for router ``IntrospectRegistrations``.

### Function `extract_introspection_projects`

```python
extract_introspection_projects(payload: Mapping[str, object]) -> list[IntrospectionProjectWire]
```

Extract projects from introspection response payload.

### Function `fetch_introspection_registrations`

```python
fetch_introspection_registrations(*, router_url: str, token: str | ContextToken, project_id: str | None = None, timeout_s: float = 3) -> list[IntrospectionProjectWire]
```

Call ``IntrospectRegistrations`` and return parsed project contracts.

### Function `parse_introspection_project`

```python
parse_introspection_project(raw: Mapping[str, object]) -> IntrospectionProjectWire
```

Narrow one project wire dict (L2 JSON) into typed view for CLI/TUI.

## `contextunity.cli.io_stdio`

Path: `packages/cli/src/contextunity/cli/io_stdio.py`

Binary stdio helpers for subprocess log streaming.

### Function `read_binary_line`

```python
read_binary_line(stream: IO[bytes]) -> bytes
```

Read a single line from a binary stdout stream.

## `contextunity.cli.local`

Path: `packages/cli/src/contextunity/cli/local/__init__.py`

Local platform package — supervisor, service commands, and network utilities.

## `contextunity.cli.local.activation`

Path: `packages/cli/src/contextunity/cli/local/activation.py`

CLI-owned activation of local service runtime configuration.

### Function `activate_all_local_service_configs`

```python
activate_all_local_service_configs() -> None
```

Activate the three embedded gRPC services owned by ``local up``.

### Function `activate_local_core_config`

```python
activate_local_core_config() -> None
```

Install the CLI-local posture in Core for operator credential handling.

### Function `activate_local_service_config`

```python
activate_local_service_config(service: LocalServiceName) -> None
```

Install an in-process local config for one CLI-managed service.

## `contextunity.cli.local.credentials_gate`

Path: `packages/cli/src/contextunity/cli/local/credentials_gate.py`

Idempotent local platform credential readiness.

### Function `ensure_local_auth_ready`

```python
ensure_local_auth_ready(*, profile: str | None = None) -> None
```

Reuse a valid platform profile or transparently mint its replacement.

## `contextunity.cli.local.dev_mode`

Path: `packages/cli/src/contextunity/cli/local/dev_mode.py`

DEV_MODE gate for CLI hot-reload and dev-only subprocess behavior.

### Function `dev_mode_enabled`

```python
dev_mode_enabled() -> bool
```

Return True when ``DEV_MODE`` env or loaded config enables developer mode.

## `contextunity.cli.local.doc_embeddings`

Path: `packages/cli/src/contextunity/cli/local/doc_embeddings.py`

Local `_doc` embedding consumer owned by the MCP launcher lifecycle.

### Class `DocEmbeddingThread`

```python
class DocEmbeddingThread
```

Thread handle for the blocking STDIO MCP launcher.

### Function `run_doc_embedding_loop`

```python
run_doc_embedding_loop(*, brain_url: str | None = None, stop_requested: Callable[{'cls': 'ExprList', 'elements': []}, bool] | None = None, on_ready: Callable[{'cls': 'ExprList', 'elements': []}, None] | None = None, write_contract_context: LocalMcpWriteContractContext | None = None) -> None
```

Drain Brain-owned `_doc` embedding jobs until the MCP lifecycle stops.

### Function `start_doc_embedding_thread`

```python
start_doc_embedding_thread(*, brain_url: str | None = None, write_contract_context: LocalMcpWriteContractContext | None = None) -> DocEmbeddingThread
```

Start the shared async consumer inside the current CLI process.

## `contextunity.cli.local.doc_embeddings.DocEmbeddingThread`

Path: `packages/cli/src/contextunity/cli/local/doc_embeddings.py`

### Function `stop`

```python
stop() -> None
```

## `contextunity.cli.local.env`

Path: `packages/cli/src/contextunity/cli/local/env.py`

Local platform utilities — service commands, env, and network probes.

### Function `build_service_command`

```python
build_service_command(name: str) -> tuple[list[str], str | None]
```

Return (cmd, cwd) for launching a managed service as a subprocess.

### Function `build_service_env`

```python
build_service_env() -> dict[str, str]
```

Build canonical subprocess environment for managed services.

### Function `check_endpoint_reachable`

```python
check_endpoint_reachable(endpoint: str, *, timeout_s: float = 0.8) -> tuple[bool, str]
```

Best-effort TCP reachability probe for external service endpoint.

### Function `is_forge_available`

```python
is_forge_available() -> bool
```

### Function `managed_services`

```python
managed_services() -> tuple[str, ...]
```

### Function `redact_endpoint_for_display`

```python
redact_endpoint_for_display(endpoint: str) -> str
```

Redact credentials from endpoint-like values while preserving host:port.

### Function `restart_targets_for_change`

```python
restart_targets_for_change(service: str, managed: tuple[str, ...]) -> tuple[str, ...]
```

Map file-watcher tokens to subprocess names that should restart.

### Function `setup_cli_logging`

```python
setup_cli_logging() -> None
```

Configure colored CLI logs once per process.

## `contextunity.cli.local.forge`

Path: `packages/cli/src/contextunity/cli/local/forge.py`

ContextForge dashboard + optional MCP subprocess lifecycle.

### Function `build_forge_subprocess_env`

```python
build_forge_subprocess_env(*, mode: str = 'subprocess', env_overrides: dict[str, str] | None = None) -> dict[str, str]
```

Public env builder for Forge HTTP + MCP subprocesses (incl. hot-reload restarts).

### Function `require_forge_operator_bearer`

```python
require_forge_operator_bearer(env: dict[str, str], *, purpose: str) -> None
```

Fail before spawning a Forge process that must authenticate to Brain.

### Function `start_forge_jobs_worker_service`

```python
start_forge_jobs_worker_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, [bytes]], reader_tasks: dict[str, [None]], stream_output_fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_forge_jobs_worker_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_forge_jobs_worker_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_forge_jobs_worker_service', 'name': 'bytes'}}]}, Awaitable[None]]) -> None
```

Spawn the queue consumer owned by this local MCP supervisor.

### Function `start_forge_mcp_service`

```python
start_forge_mcp_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, [bytes]], reader_tasks: dict[str, [None]], stream_output_fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'bytes'}}]}, Awaitable[None]], enabled_override: bool | None = None, start_worker: bool = True) -> None
```

Spawn Forge MCP on loopback when config or the CLI runtime override enables it.

### Function `start_forge_service`

```python
start_forge_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, [bytes]], reader_tasks: dict[str, [None]], stream_output_fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'bytes'}}]}, Awaitable[None]]) -> None
```

Spawn the ContextForge HTTP dashboard (uvicorn) as a subprocess.

## `contextunity.cli.local.forge_docs_worker`

Path: `packages/cli/src/contextunity/cli/local/forge_docs_worker.py`

Deprecated compatibility launcher for the canonical Forge jobs worker.

## `contextunity.cli.local.forge_jobs_worker`

Path: `packages/cli/src/contextunity/cli/local/forge_jobs_worker.py`

CLI-owned local launcher for the canonical Forge maintenance-job consumer.

### Class `LocalForgeJobsWorkerGuard`

```python
class LocalForgeJobsWorkerGuard
```

Forge-worker specialization of the shared background-writer guard.

### Function `main`

```python
main() -> None
```

Start the long-lived local Forge maintenance-job consumer.

### Function `run_local_forge_jobs_worker`

```python
run_local_forge_jobs_worker(*, once: bool = False, poll_seconds: float = 1.0) -> None
```

Run the Forge jobs worker with the local-only HMAC verification posture.

## `contextunity.cli.local.forge_process`

Path: `packages/cli/src/contextunity/cli/local/forge_process.py`

CLI-owned local ContextForge process assembly.

### Function `main`

```python
main() -> None
```

Activate Forge's local posture, then enter its normal process runner.

## `contextunity.cli.local.journal`

Path: `packages/cli/src/contextunity/cli/local/journal.py`

Bounded, read-only journal access for an exact local user unit.

### Function `read_unit_journal`

```python
read_unit_journal(unit: str) -> tuple[str, ...] | None
```

Read a bounded exact-unit journal snapshot, reaping every helper path.

### Function `sanitize_journal_line`

```python
sanitize_journal_line(value: str) -> str
```

Redact credential-like text and neutralize Rich markup before retention.

## `contextunity.cli.local.mcp`

Path: `packages/cli/src/contextunity/cli/local/mcp.py`

STDIO Forge MCP launcher with a cross-process leased local Brain.

### Function `run_local_mcp_stdio`

```python
run_local_mcp_stdio() -> int
```

Run Forge MCP over stdio, reusing Brain or owning one temporary Brain process.

## `contextunity.cli.local.mcp_brain_runtime`

Path: `packages/cli/src/contextunity/cli/local/mcp_brain_runtime.py`

Cross-process lease coordination for the dedicated local MCP Brain.

### Class `BrainLease`

```python
class BrainLease
```

One borrower reference to a shared, managed local MCP Brain.

### Function `acquire_brain_lease`

```python
acquire_brain_lease(endpoint: str, *, runtime_dir: Path) -> BrainLease
```

Attach one borrower to the managed Brain; compatibility gates writes, not reads.

### Function `runtime_state_path`

```python
runtime_state_path(endpoint: str, *, runtime_dir: Path) -> Path
```

Return the manifest path for one dedicated MCP Brain endpoint.

### Function `runtime_write_contract_fingerprint`

```python
runtime_write_contract_fingerprint() -> str
```

Return the current local write-contract fingerprint for supervised workers.

## `contextunity.cli.local.mcp_brain_runtime.BrainLease`

Path: `packages/cli/src/contextunity/cli/local/mcp_brain_runtime.py`

### Function `release`

```python
release() -> None
```

Release this borrower and stop Brain only after the final live lease.

## `contextunity.cli.local.mcp_brain_runtime_files`

Path: `packages/cli/src/contextunity/cli/local/mcp_brain_runtime_files.py`

Private filesystem guards for the local MCP Brain lease runtime.

### Class `RuntimeLock`

```python
class RuntimeLock
```

Exclusive cross-process lock backed by one private no-follow file.

### Function `ensure_secure_runtime_dir`

```python
ensure_secure_runtime_dir(runtime_dir: Path) -> None
```

Create and validate the private per-user runtime directory.

### Function `open_secure_fd`

```python
open_secure_fd(path: Path, flags: int) -> int
```

Open one private regular runtime file without following a final symlink.

### Function `require_supported_platform`

```python
require_supported_platform() -> None
```

Reject the lease runtime explicitly where Linux process identity is unavailable.

## `contextunity.cli.local.mcp_supervisor`

Path: `packages/cli/src/contextunity/cli/local/mcp_supervisor.py`

Lifecycle helpers for the dedicated local Forge MCP runtime.

### Class `McpRuntimeOwner`

```python
class McpRuntimeOwner
```

Supervisor surface required by the MCP-only lifecycle.

### Function `ensure_mcp_brain`

```python
ensure_mcp_brain(owner: McpRuntimeOwner) -> bool
```

Acquire one borrower lease for the shared local MCP Brain.

### Function `run_mcp_lifecycle`

```python
run_mcp_lifecycle(owner: McpRuntimeOwner) -> None
```

Run one lease-authorized local MCP reader/writer lifecycle.

### Function `start_forge_mcp`

```python
start_forge_mcp(owner: McpRuntimeOwner, mode: str, *, write_contract_context: LocalMcpWriteContractContext | None = None, write_enabled: bool = True) -> None
```

Start Forge MCP with the local lease authority inherited by its children.

## `contextunity.cli.local.mcp_supervisor.McpRuntimeOwner`

Path: `packages/cli/src/contextunity/cli/local/mcp_supervisor.py`

### Function `ensure_mcp_brain`

```python
ensure_mcp_brain() -> Awaitable[bool]
```

### Function `shutdown`

```python
shutdown() -> Awaitable[None]
```

### Function `start_forge_mcp`

```python
start_forge_mcp(mode: str, *, write_contract_context: LocalMcpWriteContractContext, write_enabled: bool) -> None
```

### Function `start_service_subprocess`

```python
start_service_subprocess(name: str, cmd: list[str], cwd: str | None = None) -> [bytes]
```

### Function `stream_output`

```python
stream_output(name: str, proc: [bytes]) -> Awaitable[None]
```

## `contextunity.cli.local.runtime_env`

Path: `packages/cli/src/contextunity/cli/local/runtime_env.py`

Runtime environment overrides for local CLI and subprocess launches.

### Function `apply_mcp_runtime_env_overrides`

```python
apply_mcp_runtime_env_overrides() -> None
```

Apply dedicated MCP gates before Brain and Worker config resolution.

### Function `apply_runtime_env_overrides`

```python
apply_runtime_env_overrides() -> None
```

Apply runtime overrides to the current process environment.

### Function `build_mcp_runtime_env_overrides`

```python
build_mcp_runtime_env_overrides() -> dict[str, str]
```

Resolve environment gates required by the dedicated local MCP slice.

### Function `build_runtime_env_overrides`

```python
build_runtime_env_overrides() -> dict[str, str]
```

Build canonical runtime env overrides from CliConfig.

### Function `local_mcp_brain_url`

```python
local_mcp_brain_url() -> str
```

Return the dedicated loopback Brain endpoint used by MCP launchers.

### Function `mcp_runtime_environment`

```python
mcp_runtime_environment() -> Generator[None, None, None]
```

Apply MCP subprocess overrides for one blocking launcher lifecycle.

## `contextunity.cli.local.service_process`

Path: `packages/cli/src/contextunity/cli/local/service_process.py`

CLI-owned subprocess runner for loopback local gRPC services.

### Function `main`

```python
main() -> None
```

Run one local service selected by the parent ContextUnity CLI.

## `contextunity.cli.local.supervisor`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

LocalSupervisor — manages lifecycle of gracefully degraded local services.

### Class `LocalSupervisor`

```python
class LocalSupervisor
```

Manages the lifecycle of gracefully degraded local services.

### Class `ManagedGrpcServer`

```python
class ManagedGrpcServer
```

Lifecycle subset used by LocalSupervisor.

## `contextunity.cli.local.supervisor.LocalSupervisor`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

### Function `ensure_mcp_brain`

```python
ensure_mcp_brain() -> bool
```

Acquire this supervisor's lease on the shared local MCP Brain.

### Function `get_external_services_status`

```python
get_external_services_status() -> list[tuple[str, str, bool, str]]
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

### Function `run_mcp_forever`

```python
run_mcp_forever() -> None
```

Run the minimal local MCP slice: one Brain owner plus Forge MCP.

### Function `shutdown`

```python
shutdown()
```

Gracefully stop all managed services.

### Function `start_forge_mcp`

```python
start_forge_mcp(mode: str, *, write_contract_context: LocalMcpWriteContractContext, write_enabled: bool) -> None
```

Start Forge MCP using the lease authority established by the MCP lifecycle.

### Function `start_grpc_servers`

```python
start_grpc_servers(mode: str = 'embedded')
```

Initialize and start the lightweight gRPC servers.

### Function `start_service_subprocess`

```python
start_service_subprocess(name: str, cmd: list[str], cwd: str | None = None) -> [bytes]
```

Start a service as a subprocess with colored output streaming.

### Function `stream_output`

```python
stream_output(name: str, proc: [bytes]) -> None
```

Read subprocess stdout line-by-line and print with colored prefix.

## `contextunity.cli.local.supervisor.ManagedGrpcServer`

Path: `packages/cli/src/contextunity/cli/local/supervisor.py`

### Function `start`

```python
start() -> Awaitable[object]
```

### Function `stop`

```python
stop(grace: float | None) -> Awaitable[object]
```

## `contextunity.cli.local.systemd`

Path: `packages/cli/src/contextunity/cli/local/systemd.py`

Validated user-systemd lifecycle for the local foreground supervisor.

### Class `CommandResult`

```python
class CommandResult
```

### Class `UserSystemdManager`

```python
class UserSystemdManager
```

Own one profile-scoped unit without PID or system-manager fallbacks.

### Function `validate_local_profile_name`

```python
validate_local_profile_name(profile: str) -> str
```

Reject profile names that cannot safely become a local unit instance.

## `contextunity.cli.local.systemd.UserSystemdManager`

Path: `packages/cli/src/contextunity/cli/local/systemd.py`

### Function `existing_unit`

```python
existing_unit(profile: str) -> str
```

Return one validated existing unit without mutating fragment or manager state.

### Function `start`

```python
start(profile: str) -> str
```

Install, reload, verify and start the one exact user unit.

### Function `status`

```python
status(profile: str) -> str
```

Observe an existing exact unit without changing unit files or manager state.

### Function `stop`

```python
stop(profile: str) -> None
```

Stop only an existing exact unit after verifying its fragment identity.

## `contextunity.cli.local.tui_target`

Path: `packages/cli/src/contextunity/cli/local/tui_target.py`

Strict local-only target resolution for the standalone TUI.

### Class `LocalTuiTarget`

```python
class LocalTuiTarget
```

One verified local operator credential coupled to one Router target.

### Class `LocalTuiTargetResolver`

```python
class LocalTuiTargetResolver
```

Resolve exactly one stored local platform profile before any TUI RPC.

## `contextunity.cli.local.tui_target.LocalTuiTargetResolver`

Path: `packages/cli/src/contextunity/cli/local/tui_target.py`

### Function `resolve`

```python
resolve(*, profile: str | None = None, endpoint: str | None = None) -> LocalTuiTarget
```

Return the one local target, or fail before any Router client exists.

## `contextunity.cli.local.write_contract_guard`

Path: `packages/cli/src/contextunity/cli/local/write_contract_guard.py`

Reusable lease and source-drift guard for local MCP background writers.

### Class `LocalMcpBackgroundWriterGuard`

```python
class LocalMcpBackgroundWriterGuard
```

Stop a background writer when its lease or loaded source contract changes.

## `contextunity.cli.main`

Path: `packages/cli/src/contextunity/cli/main.py`

ContextUnity CLI — unified entry point.

### Class `CliContext`

```python
class CliContext
```

Mutable state shared across Typer subcommands.

### Function `contracts`

```python
contracts(json: Annotated[bool, {'arguments': ["'--json'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output contracts in JSON format.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, out: Annotated[str | None, {'arguments': ["'--out'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Write contracts export to a manual file path.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, format: Annotated[str, {'arguments': ["'--format'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Export format for --out: markdown or json.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'contracts', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'markdown') -> None
```

Show typed command behavior contracts for implemented CLI commands.

### Function `local_init_command`

```python
local_init_command(yes: Annotated[bool, {'arguments': ["'--yes'", "'-y'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-confirm config overwrite prompts.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, skip_auth: Annotated[bool, {'arguments': ["'--skip-auth'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Skip operator login (not recommended).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Bootstrap local development: config skeleton and operator login.

### Function `local_mcp_command`

```python
local_mcp_command() -> None
```

Run Brain + Forge MCP over stdio for Codex and other local agent hosts.

### Function `local_start_command`

```python
local_start_command(profile: Annotated[str | None, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_start_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Local operator profile instance.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_start_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Install and start one validated current-user local unit.

### Function `local_status_command`

```python
local_status_command(profile: Annotated[str | None, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_status_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Local operator profile instance.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_status_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Show one validated current-user local unit's state.

### Function `local_stop_command`

```python
local_stop_command(profile: Annotated[str | None, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_stop_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Local operator profile instance.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_stop_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Stop one validated current-user local unit.

### Function `local_up_command`

```python
local_up_command(profile: Annotated[str | None, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Stored local operator profile used only for credential readiness.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, mcp: Annotated[bool | None, {'arguments': ["'--mcp/--no-mcp'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start or suppress the local Forge MCP server.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Start the fully local, foreground platform supervisor.

### Function `main_callback`

```python
main_callback(_ctx, config_dir: Annotated[str | None, {'arguments': ["'--config-dir'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main_callback', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to the directory containing configuration files.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main_callback', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Global callback — passes CLI-level options to subcommands via context.

### Function `status`

```python
status(json_output: Annotated[bool, {'arguments': ["'--json'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Emit the typed service-health view as JSON.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, watch: Annotated[bool, {'arguments': ["'--watch'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Continuously reconcile full service-health state.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'status', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Check transport liveness and optional degradation as separate states.

### Function `tui`

```python
tui(profile: Annotated[str | None, {'arguments': ["'--profile'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tui', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Stored local platform-admin operator profile.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tui', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, endpoint: Annotated[str | None, {'arguments': ["'--endpoint'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tui', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Explicit loopback Router host:port override.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'tui', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Attach a read-only TUI to one verified local platform target.

### Function `up`

```python
up(ctx, mcp: Annotated[bool | None, {'arguments': ["'--mcp/--no-mcp'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'up', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Start or suppress the local Forge MCP server.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'up', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Start local platform with config-driven Redis/Shield wiring.

### Function `version`

```python
version() -> None
```

Show ContextUnity version.

## `contextunity.cli.operator_policy`

Path: `packages/cli/src/contextunity/cli/operator_policy.py`

Shared operator credential validation for CLI token resolution.

### Function `validate_profile_for_use`

```python
validate_profile_for_use(profile: CredentialProfile, *, brain_url: str) -> None
```

Ensure a stored profile matches the Brain endpoint the CLI will call.

## `contextunity.cli.project_registry_schema`

Path: `packages/cli/src/contextunity/cli/project_registry_schema.py`

Backward-compatible re-exports — prefer ``contextunity.cli.introspection_client``.

## `contextunity.cli.tui`

Path: `packages/cli/src/contextunity/cli/tui/__init__.py`

Standalone read-only Textual operations client.

### Function `run_tui`

```python
run_tui(target: LocalTuiTarget) -> None
```

Run the TUI after the CLI has resolved its only allowed target.

## `contextunity.cli.tui.app`

Path: `packages/cli/src/contextunity/cli/tui/app.py`

Standalone, read-only local operations TUI.

### Class `LocalTuiApp`

```python
class LocalTuiApp
```

Present local observations without process, credential, or PID authority.

## `contextunity.cli.tui.app.LocalTuiApp`

Path: `packages/cli/src/contextunity/cli/tui/app.py`

### Function `action_cancel_log_filter`

```python
action_cancel_log_filter() -> None
```

### Function `action_clear_log_filter`

```python
action_clear_log_filter() -> None
```

### Function `action_filter_logs`

```python
action_filter_logs() -> None
```

### Function `action_refresh_health`

```python
action_refresh_health() -> None
```

### Function `action_show_projects`

```python
action_show_projects() -> None
```

### Function `action_switch_tab`

```python
action_switch_tab(tab_id: str) -> None
```

### Function `compose`

```python
compose() -> ComposeResult
```

### Function `on_input_submitted`

```python
on_input_submitted(event) -> None
```

### Function `on_mount`

```python
on_mount() -> None
```

### Function `on_tabbed_content_tab_activated`

```python
on_tabbed_content_tab_activated(event) -> None
```

### Function `on_unmount`

```python
on_unmount() -> None
```

## `contextunity.cli.tui.config`

Path: `packages/cli/src/contextunity/cli/tui/config.py`

TUI Config tab renderer — extracted from tui.py for modularity.

### Function `render_config_tab`

```python
render_config_tab(log: RichLog) -> None
```

Render bounded, escaped, presentation-only configuration details.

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
introspect_registrations(target: LocalTuiTarget) -> list[IntrospectionProjectWire]
```

Call IntrospectRegistrations with the CLI-resolved stored credential.

### Function `render_project_content`

```python
render_project_content(project_id: str, data: IntrospectionProjectWire) -> str
```

Render one project card body.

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

### Function `clear_source`

```python
clear_source() -> None
```

Clear retained journal data only when a new journal read replaces it.

### Function `filtered_source_lines`

```python
filtered_source_lines(query: str) -> tuple[str, ...]
```

Return literal matches without mutating the source ring or display.

### Function `iter_buffer_lines`

```python
iter_buffer_lines() -> tuple[str, ...]
```

Return a snapshot of the sanitized source ring (newest retained).

### Function `on_resize`

```python
on_resize(event: Resize) -> None
```

Reflow content when widget width changes.

### Function `render_source_lines`

```python
render_source_lines(lines: tuple[str, ...]) -> None
```

Replace only the display; never append, clear, or alter the source ring.

### Function `set_filter`

```python
set_filter(query: str) -> tuple[str, ...]
```

Set the active literal projection used by submission and resize.

### Function `write`

```python
write(content: object, width: int | None = None, expand: bool = False, shrink: bool = True, scroll_end: bool | None = None, animate: bool = False) -> Self
```

Write content and store raw text in ring buffer.

## `contextunity.cli.watcher`

Path: `packages/cli/src/contextunity/cli/watcher.py`

File watcher utility for contextunity CLI.

### Function `watch_and_reload`

```python
watch_and_reload(on_change: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'watch_and_reload', 'name': 'str'}]}, None], debounce_ms: int = 500, project_root: Path | None = None) -> None
```

Watch service paths and call on_change(service_name) when files change.
