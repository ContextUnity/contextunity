# ContextUnity CLI

Generated from Python AST and docstrings with Griffe.

Component: `packages-cli`
Package: `contextunity.cli`
Code path: `packages/cli`
Role: Unified local platform CLI, config commands, local supervisor, operational entrypoints.

Modules: `40`
Public classes/functions/methods: `123`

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
stats(tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stats', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Show documentation and BrainCell counts from the admin RPC.

### Function `verify_embeddings`

```python
verify_embeddings(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '_doc', profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'verify_embeddings', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Verify embedding metadata for documentation BrainCells.

## `contextunity.cli.commands.forge`

Path: `packages/cli/src/contextunity/cli/commands/forge.py`

contextunity forge — umbrella admin commands via SDK BrainAdminMixin.

### Function `forge_events`

```python
forge_events(profile: Annotated[str, {'arguments': ["'--profile'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'default', tenant: Annotated[str | None, {'arguments': ["'--tenant'", "'-t'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, url: Annotated[str | None, {'arguments': ["'--url'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, token: Annotated[str | None, {'arguments': ["'--token'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, session: Annotated[str | None, {'arguments': ["'--session'", "'-s'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, hours: Annotated[int, {'arguments': ["'--hours'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 24, limit: Annotated[int, {'arguments': ["'--limit'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 50, as_json: Annotated[bool, {'arguments': ["'--json'"], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'forge_events', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Search episodic events.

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

## `contextunity.cli.commands.memory`

Path: `packages/cli/src/contextunity/cli/commands/memory.py`

contextunity memory synapses — canonical BrainSynapse record/query/update-q commands.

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

## `contextunity.cli.local.credentials_gate`

Path: `packages/cli/src/contextunity/cli/local/credentials_gate.py`

Fail-closed gate for local platform startup when operator credentials are missing.

### Function `ensure_local_operator_credentials`

```python
ensure_local_operator_credentials(*, profile: str | None = None) -> None
```

Exit non-zero when no active local operator profile is available.

## `contextunity.cli.local.dev_mode`

Path: `packages/cli/src/contextunity/cli/local/dev_mode.py`

DEV_MODE gate for CLI hot-reload and dev-only subprocess behavior.

### Function `dev_mode_enabled`

```python
dev_mode_enabled() -> bool
```

Return True when ``DEV_MODE`` env or loaded config enables developer mode.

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

### Function `start_forge_mcp_service`

```python
start_forge_mcp_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, [bytes]], reader_tasks: dict[str, [None]], stream_output_fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_forge_mcp_service', 'name': 'bytes'}}]}, Awaitable[None]]) -> None
```

Spawn Forge MCP (HTTP on loopback) when ``forge.mcp_enabled`` is true.

### Function `start_forge_service`

```python
start_forge_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, [bytes]], reader_tasks: dict[str, [None]], stream_output_fn: Callable[{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'subprocess'}, {'cls': 'ExprName', 'member': None, 'name': 'Popen'}]}, 'slice': {'cls': 'ExprName', 'member': 'start_forge_service', 'name': 'bytes'}}]}, Awaitable[None]]) -> None
```

Spawn the ContextForge HTTP dashboard (uvicorn) as a subprocess.

## `contextunity.cli.local.runtime_env`

Path: `packages/cli/src/contextunity/cli/local/runtime_env.py`

Runtime environment overrides for local CLI and subprocess launches.

### Function `apply_runtime_env_overrides`

```python
apply_runtime_env_overrides() -> None
```

Apply runtime overrides to the current process environment.

### Function `build_runtime_env_overrides`

```python
build_runtime_env_overrides() -> dict[str, str]
```

Build canonical runtime env overrides from CliConfig.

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

### Function `local_blackboard_smoke`

```python
local_blackboard_smoke(tenant: Annotated[str, {'arguments': ["'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant to write/read the smoke record under.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = 'local-smoke', url: Annotated[str | None, {'arguments': ["'--url'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Brain gRPC endpoint (defaults to the configured local backend).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_blackboard_smoke', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Blackboard write/read smoke test.

### Function `local_brain_export`

```python
local_brain_export(output: Annotated[str, {'arguments': ["'--output'", "'-o'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Output directory for the portable archive.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = './brain-export', tenant: Annotated[list[str] | None, {'arguments': ["'--tenant'", "'-t'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Tenant IDs to export (repeatable).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None, db_path: Annotated[str, {'arguments': ["'--db-path'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to local SQLite brain database.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_export', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = '~/.contextunity/brain_local.sqlite3') -> None
```

Export local Brain data to the current portable archive format.

### Function `local_brain_validate`

```python
local_brain_validate(archive: Annotated[str, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}, 'name': 'help', 'value': "'Path to the portable archive directory.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_brain_validate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Argument'}]}}]) -> None
```

Validate a portable Brain archive before import.

### Function `local_create_forge_admin`

```python
local_create_forge_admin() -> None
```

Deprecated alias — ContextForge uses token auth, not Django superusers.

### Function `local_create_view_admin`

```python
local_create_view_admin() -> None
```

Deprecated: View was replaced by ContextForge.

### Function `local_init_command`

```python
local_init_command(yes: Annotated[bool, {'arguments': ["'--yes'", "'-y'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Auto-confirm config overwrite prompts.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False, skip_auth: Annotated[bool, {'arguments': ["'--skip-auth'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Skip operator login (not recommended).'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_init_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Bootstrap local development: config skeleton and operator login.

### Function `local_up_command`

```python
local_up_command(tui: Annotated[bool, {'arguments': ["'--tui'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Launch TUI with per-service log tabs.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'local_up_command', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
```

Start the fully local, gracefully degraded platform.

### Function `main_callback`

```python
main_callback(_ctx, config_dir: Annotated[str | None, {'arguments': ["'--config-dir'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main_callback', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to the directory containing configuration files.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'main_callback', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = None) -> None
```

Global callback — passes CLI-level options to subcommands via context.

### Function `status`

```python
status() -> None
```

Check running services and external integrations.

### Function `up`

```python
up(ctx, tui: Annotated[bool, {'arguments': ["'--tui'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'up', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Launch TUI with per-service log tabs.'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'up', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}] = False) -> None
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

TUI package — Textual-based supervisor dashboard.

### Function `run_tui`

```python
run_tui(*, dev_mode: bool = False) -> None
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

### Function `on_tabbed_content_tab_activated`

```python
on_tabbed_content_tab_activated(event) -> None
```

Refresh projects whenever the Projects tab is activated.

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
introspect_registrations() -> list[IntrospectionProjectWire]
```

Call IntrospectRegistrations on the local Router via gRPC.

### Function `render_project_content`

```python
render_project_content(project_id: str, data: IntrospectionProjectWire) -> str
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
start_all(services: tuple[str, ...]) -> dict[str, [bytes]]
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

### Function `iter_buffer_lines`

```python
iter_buffer_lines() -> tuple[str, ...]
```

Return a snapshot of buffered raw log lines (newest retained).

### Function `on_resize`

```python
on_resize(event: Resize) -> None
```

Reflow content when widget width changes.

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
