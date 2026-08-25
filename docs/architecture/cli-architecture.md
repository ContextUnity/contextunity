# ContextUnity CLI architecture

The `contextunity` package is the operator entrypoint for configuration,
authentication, local development, Forge, Router, tenants, agents, memory, and
documentation commands. Commands live under
`packages/cli/src/contextunity/cli/commands/`; local process orchestration lives
under `packages/cli/src/contextunity/cli/local/`.

## Configuration

The CLI reads unified `contextunity.yml` configuration through
`packages/cli/src/contextunity/cli/config.py`. Environment variables remain the
final runtime override. Local defaults are:

| Component | Endpoint/default |
|---|---|
| Router gRPC | `127.0.0.1:50050` |
| Brain gRPC | `127.0.0.1:50051` |
| Worker gRPC | `127.0.0.1:50052` |
| Forge dashboard | `127.0.0.1:8300` |
| Forge HTTP MCP | `127.0.0.1:8301` |
| dedicated MCP Brain | `127.0.0.1:50151` |
| local Brain SQLite | `~/.contextunity/brain_local.sqlite3` unless configured |

Runtime endpoint discovery happens when a service starts, not while configuration
is parsed.

## Local lifecycle modes

### Full stack

```bash
contextunity local up
contextunity tui
```

`local up` starts embedded Brain, Router, and Worker plus Forge when installed; `tui` separately attaches the read-only local operations view.
Development/reload mode may use subprocesses. The full-stack lifecycle never
starts MCP.

### Agent-host MCP

```bash
contextunity local mcp
contextunity local mcp --http
```

`contextunity local mcp` is a stdio server command suitable for Codex and other
local MCP hosts. A writable launch:

1. applies the local MCP runtime profile;
2. reuses a reachable Brain or owns one temporary Brain subprocess;
3. rejects an incompatible write lease before Forge initialization;
4. starts and waits for the mandatory CLI-owned Forge docs worker that drains
   the durable documentation queue;
5. runs Forge MCP over stdio in the foreground and fails the lifecycle if that
   worker exits;
6. terminates and reaps the owned worker before releasing its Brain lease, and
   stops only any Brain subprocess it created.

An MCP host must set this command's current working directory to a validated
Git worktree. The launcher rejects another working directory rather
than selecting an arbitrary repository. That validated `cwd` is the
server-owned workspace identity; do not inject a workspace-root variable or
per-worktree Brain, port, or runtime override.

The dedicated MCP Brain uses `forge.mcp_brain_port` so it does not collide with
a normal local stack. `CliConfig` resolves `forge.mcp_runtime_base_dir` from
`contextunity.yml` or `CU_FORGE_MCP_RUNTIME_BASE_DIR`. By default it uses the
system temporary root so Codex, Grok, and other local MCP hosts share the same
per-user lease manifest even when their `XDG_RUNTIME_DIR` values differ or are
absent. The lease runtime then creates and validates its own owned `0700`
per-user directory.
The lease module does not read environment variables. Both CLI modes resolve
the same configured Brain SQLite path. SQLite access remains owned by the Brain
service; Forge talks to Brain via gRPC instead of opening the database directly.

The command does not read an existing operator credential. After validating the
worktree, the launcher creates an endpoint-scoped runtime signing secret and
mints short-lived, least-privilege reader and writer bearers for its Forge and
jobs-worker children. It does not create or bypass user-facing Brain
authorization. `FORGE_MCP_INSECURE=1` may
relax HTTP development bind/startup checks, but HTTP/SSE still requires a
verified per-request Bearer ContextToken. stdio trust remains a separate local
launcher boundary.

## Ownership and shutdown

`LocalSupervisor` owns embedded gRPC servers and any subprocesses it starts.
The dedicated writable stdio launcher separately owns its optional Brain child,
the foreground Forge process, and its mandatory Forge docs worker. Concurrent
MCP sessions may each start a worker; the workspace-cache worker lock selects
the single active queue consumer. Both paths preserve externally started
services and terminate and reap only their owned process groups on normal exit,
startup failure, or interrupt. Development reload uses the worker's exact
standalone command and Forge environment. Filesystem discovery, Brain mutation,
and Code Map publication stay in the jobs worker, never in the MCP request or
server process.

Use `contextunity status` for configured-service reachability and each
subcommand's `--help` as the command-line authority.
