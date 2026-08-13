# ContextUnity CLI

Generated from Python AST and docstrings with Griffe.

Component: `packages-cli`
Package: `contextunity.cli`
Code path: `packages/cli`
Role: Unified local platform CLI, config commands, local supervisor, operational entrypoints.

Modules: `61`
Public classes/functions/methods: `202`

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
agent_run(graph: Annotated[str, typer.Argument(help="Registered graph/agent name, e.g. 'coder'.")], tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, input_text: Annotated[str | None, typer.Option('--input')] = None, profile: Annotated[str, typer.Option('--profile')] = 'default', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Execute a registered agent graph through ContextRouter.

### Function `agent_trace`

```python
agent_trace(trace_id: Annotated[UUID, typer.Argument()], profile: Annotated[str, typer.Option('--profile')] = 'default', tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Read one terminal Execution Trace through Brain admin authority.

### Function `agent_traces`

```python
agent_traces(profile: Annotated[str, typer.Option('--profile')] = 'default', tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, agent_id: Annotated[str | None, typer.Option('--agent-id')] = None, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, hours: Annotated[int, typer.Option('--hours')] = 24, limit: Annotated[int, typer.Option('--limit')] = 50, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Search agent execution traces through ContextBrain admin observability.

## `contextunity.cli.commands.auth`

Path: `packages/cli/src/contextunity/cli/commands/auth.py`

contextunity auth — remote Shield operator login.

### Function `auth_login`

```python
auth_login(profile: Annotated[str, typer.Option('--profile', help='Credentials profile name (default: remote).')] = DEFAULT_REMOTE_PROFILE, url: Annotated[str | None, typer.Option('--url', help='Shield gRPC URL override.')] = None) -> None
```

Login via Shield IssueSessionToken and store credentials.

### Function `auth_logout`

```python
auth_logout(profile: Annotated[str, typer.Option('--profile')] = DEFAULT_REMOTE_PROFILE) -> None
```

Remove stored operator credentials.

### Function `auth_status`

```python
auth_status(profile: Annotated[str, typer.Option('--profile')] = DEFAULT_REMOTE_PROFILE, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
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
list_cell_edges_command(tenant_id: Annotated[str, typer.Option('--tenant')], entrypoint_id: Annotated[list[str], typer.Option('--entrypoint')], scope_mode: Annotated[str, typer.Option('--scope-mode')] = 'tenant', scope_path: Annotated[str | None, typer.Option('--scope-path')] = None, scope_max_depth: Annotated[int | None, typer.Option('--scope-max-depth')] = None, relation: Annotated[list[str], typer.Option('--relation')] = [], max_hops: Annotated[int, typer.Option('--max-hops')] = 1, limit: Annotated[int, typer.Option('--limit')] = 100, profile: Annotated[str, typer.Option('--profile')] = 'local', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Traverse authorized topology only; Cell content is never projected.

## `contextunity.cli.commands.config`

Path: `packages/cli/src/contextunity/cli/commands/config.py`

Configuration management commands for ContextUnity CLI.

### Function `config_init`

```python
config_init(yes: Annotated[bool, typer.Option('--yes', '-y', help='Auto-confirm overwrite prompts for existing config/env files.')] = False) -> None
```

Create local config skeleton in CU_CONFIG_DIR or ~/.contextunity.

### Function `config_show`

```python
config_show(json: Annotated[bool, typer.Option('--json', help='Output in JSON format.')] = False, show_secrets: Annotated[bool, typer.Option('--show-secrets', help='Show full secret values (default: masked in output).')] = False) -> None
```

Show resolved profiles and configuration status.

## `contextunity.cli.commands.debug`

Path: `packages/cli/src/contextunity/cli/commands/debug.py`

Authorized, read-only operator views over Brain-owned UDB DebugCases.

### Function `debug_case`

```python
debug_case(case_id: Annotated[UUID, typer.Argument()], tenant: Annotated[str, typer.Option('--tenant', '-t')], profile: Annotated[str, typer.Option('--profile')] = 'default', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, history_limit: Annotated[int, typer.Option('--history-limit', min=1, max=100)] = 20, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Show one DebugCase and bounded, raw-content-free history.

### Function `debug_cases`

```python
debug_cases(tenant: Annotated[str, typer.Option('--tenant', '-t')], profile: Annotated[str, typer.Option('--profile')] = 'default', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, state: Annotated[DebugCaseState | None, typer.Option('--state')] = None, minimum_fault_count: Annotated[int, typer.Option('--minimum-fault-count', min=1)] = 1, trace_id: Annotated[UUID | None, typer.Option('--trace-id')] = None, graph_run_id: Annotated[UUID | None, typer.Option('--graph-run-id')] = None, recurring: Annotated[bool, typer.Option('--recurring')] = False, limit: Annotated[int, typer.Option('--limit', min=1, max=100)] = 20, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

List bounded tenant-scoped DebugCases, optionally linked to a Trace/run.

## `contextunity.cli.commands.docs`

Path: `packages/cli/src/contextunity/cli/commands/docs.py`

Thin package-CLI adapter for durable Forge document jobs.

### Function `delete`

```python
delete(source_paths: Annotated[list[str], typer.Option('--source-path', help='Deleted source path; repeatable.')]) -> None
```

Enqueue exact deletion for one or more absent sources.

### Function `refresh`

```python
refresh(paths: Annotated[list[str] | None, typer.Option('--path', help='Admissible workspace-relative file or directory; repeatable.')] = None, deleted_source_paths: Annotated[list[str] | None, typer.Option('--deleted-source-path', help='Deleted source path; repeatable.')] = None, service: Annotated[str | None, typer.Option('--service')] = None, force: Annotated[bool, typer.Option('--force')] = False) -> None
```

Enqueue a bounded full, service-scoped, or path-scoped refresh.

### Function `rename`

```python
rename(from_source_path: Annotated[str, typer.Option('--from-source-path')], replacement_path: Annotated[str, typer.Option('--path')]) -> None
```

Enqueue fenced source deletion followed by replacement publication.

### Function `status`

```python
status(job_id: str) -> None
```

Return bounded status for one durable Forge document job.

## `contextunity.cli.commands.fault_spool`

Path: `packages/cli/src/contextunity/cli/commands/fault_spool.py`

Authorized operator commands for the Router-local FaultSpool.

### Function `discard`

```python
discard(record_id: Annotated[UUID, typer.Option('--record-id')], disposition_id: Annotated[str, typer.Option('--disposition-id')], reason_code: Annotated[str, typer.Option('--reason-code')], profile: Annotated[str, typer.Option('--profile')] = 'local', router_url: Annotated[str | None, typer.Option('--router-url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Persist an explicit authorized policy disposition; it never deletes evidence.

### Function `list_records`

```python
list_records(profile: Annotated[str, typer.Option('--profile')] = 'local', router_url: Annotated[str | None, typer.Option('--router-url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, limit: Annotated[int, typer.Option('--limit')] = 20, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

List at most 100 sanitized records; tenant and delivery payload stay server-side.

### Function `purge_terminal`

```python
purge_terminal(profile: Annotated[str, typer.Option('--profile')] = 'local', router_url: Annotated[str | None, typer.Option('--router-url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Purge one C0-retained terminal batch; requires Router ``admin:write``.

### Function `replay`

```python
replay(profile: Annotated[str, typer.Option('--profile')] = 'local', router_url: Annotated[str | None, typer.Option('--router-url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Run one C0-bounded replay batch; requires Router ``admin:write``.

### Function `status`

```python
status(profile: Annotated[str, typer.Option('--profile')] = 'local', router_url: Annotated[str | None, typer.Option('--router-url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Read bounded tenant-free state; this command cannot trigger replay.

## `contextunity.cli.commands.forge`

Path: `packages/cli/src/contextunity/cli/commands/forge.py`

contextunity forge — umbrella admin commands via SDK BrainAdminMixin.

### Function `forge_conversations`

```python
forge_conversations(tenant: Annotated[str, typer.Option('--tenant', '-t')], user: Annotated[str, typer.Option('--user', '-u')], profile: Annotated[str, typer.Option('--profile')] = 'default', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, limit: Annotated[int, typer.Option('--limit')] = 50, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Read recent tenant/user-scoped Conversation History.

### Function `forge_memory`

```python
forge_memory(profile: Annotated[str, typer.Option('--profile')] = 'default', tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Memory layer statistics.

### Function `forge_status`

```python
forge_status(profile: Annotated[str, typer.Option('--profile')] = 'default', tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, hours: Annotated[int, typer.Option('--hours')] = 24, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

List tenants and analytics summary.

### Function `forge_traces`

```python
forge_traces(profile: Annotated[str, typer.Option('--profile')] = 'default', tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, session: Annotated[str | None, typer.Option('--session', '-s')] = None, hours: Annotated[int, typer.Option('--hours')] = 24, limit: Annotated[int, typer.Option('--limit')] = 50, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Search traces or list session traces.

## `contextunity.cli.commands.local_auth`

Path: `packages/cli/src/contextunity/cli/commands/local_auth.py`

contextunity local auth — operator login for the local stack.

### Function `local_auth_login`

```python
local_auth_login(tenant: Annotated[list[str], typer.Option('--tenant', '-t', help='Project-dev scope: admin:read + allowed_tenants. Omit for local platform admin:all.')] = [], profile: Annotated[str, typer.Option('--profile', help='Credentials profile name (default: local).')] = DEFAULT_LOCAL_PROFILE) -> None
```

Mint local HMAC operator token and store in credentials.json.

### Function `local_auth_logout`

```python
local_auth_logout(profile: Annotated[str, typer.Option('--profile')] = DEFAULT_LOCAL_PROFILE) -> None
```

Remove stored local operator credentials.

### Function `local_auth_profiles`

```python
local_auth_profiles(as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

List stored credential profile names.

### Function `local_auth_status`

```python
local_auth_status(profile: Annotated[str, typer.Option('--profile')] = DEFAULT_LOCAL_PROFILE, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Show stored local operator credential status.

### Function `run_local_auth_login`

```python
run_local_auth_login(*, tenants: tuple[str, ...] = (), profile: str = DEFAULT_LOCAL_PROFILE) -> CredentialProfile
```

Mint and persist a local operator credential profile.

## `contextunity.cli.commands.local_data`

Path: `packages/cli/src/contextunity/cli/commands/local_data.py`

Local Brain data and diagnostic commands.

### Function `local_blackboard_smoke`

```python
local_blackboard_smoke(tenant: Annotated[str, typer.Option('--tenant', '-t', help='Tenant to write/read the smoke record under.')] = 'local-smoke', url: Annotated[str | None, typer.Option('--url', help='Brain gRPC endpoint (defaults to the configured local backend).')] = None) -> None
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
outcomes_report(trace_id: Annotated[str, typer.Option(..., '--trace-id')], graph_run_id: Annotated[str, typer.Option(..., '--graph-run-id')], verdict_digest: Annotated[str, typer.Option(..., '--verdict-digest')], observation_kind: Annotated[str, typer.Option(..., '--kind')], review_id: Annotated[str, typer.Option(..., '--review-id')], idempotency_key: Annotated[str, typer.Option(..., '--idempotency-key')], profile: Annotated[str, typer.Option('--profile')] = 'default', occurred_at: Annotated[str | None, typer.Option('--occurred-at')] = None, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Report one admin-authorized fact; Brain alone chooses learning updates.

### Function `synapses_query`

```python
synapses_query(profile: Annotated[str, typer.Option('--profile')] = 'default', tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, action_type: Annotated[str | None, typer.Option('--action-type')] = None, agent_id: Annotated[str | None, typer.Option('--agent-id')] = None, node_role: Annotated[str | None, typer.Option('--node-role')] = None, status: Annotated[str | None, typer.Option('--status')] = None, scope_path: Annotated[str | None, typer.Option('--scope-path')] = None, min_q: Annotated[float, typer.Option('--min-q')] = 0.6, limit: Annotated[int, typer.Option('--limit')] = 5, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Query BrainSynapses ranked by q_composite.

### Function `synapses_record`

```python
synapses_record(agent_id: Annotated[str, typer.Option(..., '--agent-id', help='Agent/actor/node owner.')], action_type: Annotated[str, typer.Option(..., '--action-type', help="e.g. 'plan', 'tool_call', 'route'.")], profile: Annotated[str, typer.Option('--profile')] = 'default', tenant: Annotated[str | None, typer.Option('--tenant', '-t')] = None, action_data: Annotated[str | None, typer.Option('--action-data', help='JSON object string.')] = None, node_role: Annotated[str, typer.Option('--node-role')] = 'worker', status: Annotated[str, typer.Option('--status')] = 'active', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Record one BrainSynapse learning trace.

### Function `synapses_update_q`

```python
synapses_update_q(synapse_id: Annotated[str, typer.Option(..., '--synapse-id', help='Target Synapse ID.')], profile: Annotated[str, typer.Option('--profile')] = 'default', q_action: Annotated[float | None, typer.Option('--q-action')] = None, q_hypothesis: Annotated[float | None, typer.Option('--q-hypothesis')] = None, q_relevance: Annotated[float | None, typer.Option('--q-relevance')] = None, fault_class: Annotated[str | None, typer.Option('--fault-class')] = None, review_id: Annotated[str | None, typer.Option('--review-id')] = None, event_id: Annotated[str | None, typer.Option('--event-id')] = None, url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Update Q-values/fault/status on one tenant-owned BrainSynapse.

## `contextunity.cli.commands.router`

Path: `packages/cli/src/contextunity/cli/commands/router.py`

Router planning and manifest validation commands.

### Function `list_models`

```python
list_models(catalog: Annotated[Path, typer.Option('--catalog', exists=True, dir_okay=False)], as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

List the bounded, operator-approved model catalog.

### Function `validate`

```python
validate(manifest: Annotated[Path, typer.Option('--manifest', exists=True, dir_okay=False)], as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

Validate a project manifest against the current v1alpha8 contract.

## `contextunity.cli.commands.tenant`

Path: `packages/cli/src/contextunity/cli/commands/tenant.py`

contextunity tenant — read-only tenant admin commands via SDK BrainAdminMixin.

### Function `tenant_list`

```python
tenant_list(profile: Annotated[str, typer.Option('--profile')] = 'default', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
```

List tenants the caller may administer.

### Function `tenant_stats`

```python
tenant_stats(tenant: Annotated[str, typer.Option(..., '--tenant', '-t', help='Tenant to report stats for.')], profile: Annotated[str, typer.Option('--profile')] = 'default', url: Annotated[str | None, typer.Option('--url')] = None, token: Annotated[str | None, typer.Option('--token')] = None, hours: Annotated[int, typer.Option('--hours')] = 24, as_json: Annotated[bool, typer.Option('--json')] = False) -> None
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

Local `_doc` embedding consumer owned by the sanitized MCP worker process.

### Function `run_doc_embedding_loop`

```python
run_doc_embedding_loop(*, brain_url: str | None = None, stop_requested: Callable[[], bool] | None = None, on_ready: Callable[[], None] | None = None, service_bearer: str, write_contract_context: LocalMcpWriteContractContext | None = None) -> None
```

Drain Brain-owned `_doc` embedding jobs until the MCP lifecycle stops.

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
build_service_env(*, env_overrides: Mapping[str, str] | None = None) -> dict[str, str]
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
build_forge_subprocess_env(*, mode: str = 'subprocess', env_overrides: dict[str, str] | None = None, include_operator_credentials: bool = True) -> dict[str, str]
```

Public env builder for Forge HTTP + MCP subprocesses (incl. hot-reload restarts).

### Function `build_stdio_mcp_read_env`

```python
build_stdio_mcp_read_env(env: dict[str, str]) -> dict[str, str]
```

Return the fixed non-secret runtime environment for local MCP children.

### Function `credential_restart_delay`

```python
credential_restart_delay(bearer: str) -> float
```

Return the fail-closed restart delay before a managed credential expires.

### Function `mint_local_forge_docs_read_bearer`

```python
mint_local_forge_docs_read_bearer(*, platform_secret: str) -> str
```

Mint the read-only credential owned by one local stdio Forge MCP.

### Function `mint_local_forge_docs_service_bearer`

```python
mint_local_forge_docs_service_bearer(*, platform_secret: str) -> str
```

Mint the bounded service credential owned by one local Forge runtime.

### Function `read_forge_jobs_worker_readiness`

```python
read_forge_jobs_worker_readiness(fd: int, proc: subprocess.Popen[bytes]) -> ForgeJobsReadiness
```

Read and validate the worker's sole bounded startup frame.

### Function `require_forge_docs_service_bearer`

```python
require_forge_docs_service_bearer(env: dict[str, str]) -> None
```

Fail before spawning the document writer without its bounded service credential.

### Function `require_forge_operator_bearer`

```python
require_forge_operator_bearer(env: dict[str, str], *, purpose: str) -> None
```

Fail before spawning a Forge process that must authenticate to Brain.

### Function `start_forge_jobs_worker_service`

```python
start_forge_jobs_worker_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, subprocess.Popen[bytes]], reader_tasks: dict[str, asyncio.Task[None]], stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]], isolated_local_mcp: bool = False, service_bearer: str | None = None) -> ForgeJobsReadiness
```

Spawn the queue consumer owned by this local MCP supervisor.

### Function `start_forge_mcp_service`

```python
start_forge_mcp_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, subprocess.Popen[bytes]], reader_tasks: dict[str, asyncio.Task[None]], stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]], start_worker: bool = True, isolated_local_mcp: bool = False, docs_read_bearer: str | None = None, docs_worker_bearer: str | None = None, docs_worker_env_overrides: dict[str, str] | None = None) -> None
```

Spawn Forge MCP, optionally with isolated local-MCP child environments.

### Function `start_forge_service`

```python
start_forge_service(*, mode: str, env_overrides: dict[str, str], subprocesses: dict[str, subprocess.Popen[bytes]], reader_tasks: dict[str, asyncio.Task[None]], stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]]) -> None
```

Spawn the ContextForge HTTP dashboard (uvicorn) as a subprocess.

## `contextunity.cli.local.forge_document_jobs`

Path: `packages/cli/src/contextunity/cli/local/forge_document_jobs.py`

Typed in-process adapter from package CLI to Forge document jobs.

### Class `ForgeDocumentJobArgumentError`

```python
class ForgeDocumentJobArgumentError
```

The operator supplied a request outside Forge's closed job contract.

### Function `enqueue_delete`

```python
enqueue_delete(source_paths: list[str]) -> DocJobResult | DocJobUnavailable
```

### Function `enqueue_refresh`

```python
enqueue_refresh(*, paths: list[str] | None, deleted_source_paths: list[str] | None, service: str | None, force: bool) -> DocJobResult | DocJobUnavailable
```

### Function `enqueue_rename`

```python
enqueue_rename(*, from_source_path: str, replacement_path: str) -> DocJobResult | DocJobUnavailable
```

### Function `get_status`

```python
get_status(job_id: str) -> DocJobStatus | DocJobStatusUnavailable
```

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

### Class `BrainRuntimeInspection`

```python
class BrainRuntimeInspection
```

### Function `acquire_brain_lease`

```python
acquire_brain_lease(endpoint: str, *, runtime_dir: Path, brain_env_overrides: dict[str, str] | None = None) -> BrainLease
```

Attach one borrower to the managed Brain; compatibility gates writes, not reads.

### Function `inspect_brain_runtime`

```python
inspect_brain_runtime(endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection
```

Return a bounded non-secret process projection for reset admission.

### Function `local_mcp_platform_secret`

```python
local_mcp_platform_secret(endpoint: str, *, runtime_dir: Path) -> str
```

Return one generated mode-0600 signing secret scoped to this managed runtime.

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

### Function `runtime_alive`

```python
runtime_alive() -> bool
```

Return whether this lease still names its unchanged managed runtime.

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

## `contextunity.cli.local.mcp_reset`

Path: `packages/cli/src/contextunity/cli/local/mcp_reset.py`

Fail-closed reset for disposable dedicated MCP state.

### Function `reset_local_mcp_state`

```python
reset_local_mcp_state(*, confirmed: bool) -> list[str]
```

Resolve, report, and optionally remove exact disposable MCP authorities.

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

Acquire one borrower lease with the secret confined to Brain env.

### Function `run_mcp_lifecycle`

```python
run_mcp_lifecycle(owner: McpRuntimeOwner) -> None
```

Run one lease-authorized lifecycle until shutdown or bearer rotation.

### Function `start_forge_mcp`

```python
start_forge_mcp(owner: McpRuntimeOwner, mode: str, *, write_contract_context: LocalMcpWriteContractContext, write_enabled: bool) -> str
```

Start isolated Forge MCP and return its bounded reader bearer.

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
start_forge_mcp(mode: str, *, write_contract_context: LocalMcpWriteContractContext, write_enabled: bool) -> str
```

### Function `start_service_subprocess`

```python
start_service_subprocess(name: str, cmd: list[str], cwd: str | None = None) -> subprocess.Popen[bytes]
```

### Function `stream_output`

```python
stream_output(name: str, proc: subprocess.Popen[bytes]) -> Awaitable[None]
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

Stop every managed owner and preserve all cleanup failures.

### Function `start_forge_mcp`

```python
start_forge_mcp(mode: str, *, write_contract_context: LocalMcpWriteContractContext, write_enabled: bool) -> str
```

Start Forge MCP using the lease authority established by the MCP lifecycle.

### Function `start_grpc_servers`

```python
start_grpc_servers(mode: str = 'embedded')
```

Initialize and start the lightweight gRPC servers.

### Function `start_service_subprocess`

```python
start_service_subprocess(name: str, cmd: list[str], cwd: str | None = None) -> subprocess.Popen[bytes]
```

Start a service as a subprocess with colored output streaming.

### Function `stream_output`

```python
stream_output(name: str, proc: subprocess.Popen[bytes]) -> None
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
contracts(json: Annotated[bool, typer.Option('--json', help='Output contracts in JSON format.')] = False, out: Annotated[str | None, typer.Option('--out', '-o', help='Write contracts export to a manual file path.')] = None, format: Annotated[str, typer.Option('--format', help='Export format for --out: markdown or json.')] = 'markdown') -> None
```

Show typed command behavior contracts for implemented CLI commands.

### Function `local_init_command`

```python
local_init_command(yes: Annotated[bool, typer.Option('--yes', '-y', help='Auto-confirm config overwrite prompts.')] = False, skip_auth: Annotated[bool, typer.Option('--skip-auth', help='Skip operator login (not recommended).')] = False) -> None
```

Bootstrap local development: config skeleton and operator login.

### Function `local_mcp_command`

```python
local_mcp_command(http: Annotated[bool, typer.Option('--http', help='Expose Forge MCP over loopback HTTP instead of stdio.')] = False) -> None
```

Run the dedicated local Brain + Forge MCP runtime.

### Function `local_mcp_reset_command`

```python
local_mcp_reset_command(yes: Annotated[bool, typer.Option('--yes', '-y', help='Delete the resolved disposable MCP state.')] = False) -> None
```

Dry-run or reset stopped dedicated MCP Brain/jobs state.

### Function `local_start_command`

```python
local_start_command(profile: Annotated[str | None, typer.Option('--profile', help='Local operator profile instance.')] = None) -> None
```

Install and start one validated current-user local unit.

### Function `local_status_command`

```python
local_status_command(profile: Annotated[str | None, typer.Option('--profile', help='Local operator profile instance.')] = None) -> None
```

Show one validated current-user local unit's state.

### Function `local_stop_command`

```python
local_stop_command(profile: Annotated[str | None, typer.Option('--profile', help='Local operator profile instance.')] = None) -> None
```

Stop one validated current-user local unit.

### Function `local_up_command`

```python
local_up_command(profile: Annotated[str | None, typer.Option('--profile', help='Stored local operator profile used only for credential readiness.')] = None) -> None
```

Start the fully local, foreground platform supervisor.

### Function `main_callback`

```python
main_callback(_ctx: typer.Context, config_dir: Annotated[str | None, typer.Option('--config-dir', help='Path to the directory containing configuration files.')] = None) -> None
```

Global callback — passes CLI-level options to subcommands via context.

### Function `status`

```python
status(json_output: Annotated[bool, typer.Option('--json', help='Emit the typed service-health view as JSON.')] = False, watch: Annotated[bool, typer.Option('--watch', help='Continuously reconcile full service-health state.')] = False) -> None
```

Check transport liveness and optional degradation as separate states.

### Function `tui`

```python
tui(profile: Annotated[str | None, typer.Option('--profile', help='Stored local platform-admin operator profile.')] = None, endpoint: Annotated[str | None, typer.Option('--endpoint', help='Explicit loopback Router host:port override.')] = None) -> None
```

Attach a read-only TUI to one verified local platform target.

### Function `up`

```python
up(ctx: typer.Context) -> None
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
on_input_submitted(event: Input.Submitted) -> None
```

### Function `on_mount`

```python
on_mount() -> None
```

### Function `on_tabbed_content_tab_activated`

```python
on_tabbed_content_tab_activated(event: TabbedContent.TabActivated) -> None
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
watch_and_reload(on_change: Callable[[str], None], debounce_ms: int = 500, project_root: Path | None = None) -> None
```

Watch service paths and call on_change(service_name) when files change.
