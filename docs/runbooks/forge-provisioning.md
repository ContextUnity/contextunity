# Forge MCP: local runtime and operation

Forge MCP is a **local development tool**. It runs on the developer machine or
inside the local agent host. ContextUnity's Ansible deployment does not install,
start, stop, or expose a Forge MCP systemd service.

## Which command to use

| Use case | Command | Transport | Processes started |
|---|---|---|---|
| Codex, Pi, IDE, or another MCP client | `contextunity local mcp` | STDIO | dedicated local Brain, Forge MCP, Forge jobs worker; optional `_doc` embedding consumer |
| Manual HTTP MCP testing | `contextunity local mcp --http` | HTTP on loopback port `8301` | the same MCP-only slice under the foreground supervisor |
| Full local platform without forcing MCP | `contextunity local up` | service-specific | normal local Brain, Router, Worker, Forge HTTP, and configured optional services |
| Local Docker development | `docker compose --profile forge-mcp up forge-mcp` | HTTP on loopback port `8301` | opt-in Compose MCP container and its declared local dependencies |

For an agent integration, use `contextunity local mcp`. Do not configure an
HTTP URL when the client is expected to own the server lifecycle: an HTTP MCP
entry connects to an already running server but does not start one.

## STDIO lifecycle

```text
agent host
  └─ contextunity local mcp                 foreground lifecycle owner
       ├─ leased Brain                      127.0.0.1:50151 by default
       ├─ contextunity-forge jobs worker    durable local queue consumer
       ├─ optional _doc embedding consumer
       └─ Forge MCP                         stdin/stdout transport
```

The launcher performs these steps:

1. Resolve local ContextUnity configuration and ensure the existing local
   operator profile is usable.
2. Acquire a per-user lease for the dedicated MCP Brain endpoint. Concurrent
   agent sessions reuse the same reachable Brain; they do not start competing
   owners for the same SQLite database.
3. Pass the lease-bound write contract and existing bearer to Forge and its
   jobs worker. Forge never mints credentials and never opens Brain SQLite.
4. Run Forge MCP in the foreground over stdin/stdout.
5. On normal exit, `SIGINT`, or `SIGTERM`, stop child processes owned by this
   launcher and release its Brain lease. The final borrower stops a Brain that
   the MCP lifecycle started.

This mode does **not** start Router, the platform Worker, Temporal, Forge's web
dashboard, or a public HTTP listener.

### Codex configuration

```toml
[mcp_servers.contextunity]
command = "uv"
args = ["run", "--env-file", ".env", "contextunity", "local", "mcp"]
cwd = "/absolute/path/to/ContextUnity/contextunity"
startup_timeout_sec = 20
tool_timeout_sec = 180
```

Restart the client-managed MCP process after changing Forge MCP imports, tool
schemas, or launcher code. Refreshing Code Map or `_doc` does not reload Python
modules in an already running server.

## HTTP lifecycle

For a manually managed loopback server:

```bash
contextunity local mcp --http
```

Connect to `http://127.0.0.1:8301/mcp`. This command selects the MCP-only
foreground supervisor. It does not mean “start the full platform and add MCP”.
Stop it with `Ctrl-C`; the supervisor releases the same leased Brain lifecycle.

HTTP requests require the configured Bearer even on loopback.
`FORGE_MCP_INSECURE=1` only permits the explicitly local development bind; it
does not disable request authentication or Brain authorization. Never bind this
mode to an externally reachable interface.

## Local state and ports

| State | Default or resolution rule | Owner |
|---|---|---|
| Dedicated MCP Brain endpoint | `127.0.0.1:50151`; configure `forge.mcp_brain_port` | CLI launcher |
| Brain SQLite | `CU_BRAIN_SQLITE_PATH`; otherwise `~/.contextunity/brain_local.sqlite3` | Brain only |
| Lease/runtime manifest | `${CU_FORGE_MCP_RUNTIME_BASE_DIR:-<system-temp>}/contextunity-<uid>/` | CLI launcher |
| Workspace cache | `${XDG_CACHE_HOME:-~/.cache}/contextunity/workspaces/<workspace-id>/` | Forge local tooling |
| Code Map database | `<workspace-cache>/code-map.sqlite` | Forge jobs worker |
| Maintenance queue | `<workspace-cache>/forge-jobs.sqlite3` | Forge MCP/CLI enqueue; jobs worker consumes |
| HTTP MCP endpoint | `127.0.0.1:8301/mcp` by default | local supervisor or opt-in Compose profile |

`CU_FORGE_MCP_RUNTIME_BASE_DIR` must point to a per-user shared location when
multiple agent hosts need to discover the same Brain lease. The default uses
the system temporary root rather than `XDG_RUNTIME_DIR` because different agent
hosts may receive different XDG environments.

Do not inspect or edit Brain SQLite directly. MCP and Forge CLI communicate
with Brain through its gRPC API.

## Tools and transport boundary

The trusted STDIO server exposes documentation tools plus checkout-local tools:

- documentation: `search_docs`, `get_doc`, `enqueue_doc_refresh`,
  `enqueue_doc_delete`, `enqueue_doc_rename`, `get_doc_job_status`;
- source navigation: `code_map_build`, `code_map_query`, `ast_grep_search`;
- handoff: `session_checkpoint`, workspace-job status and subscription tools;
- Brain graph reads: the explicitly registered bounded traversal tools.

Checkout-local Code Map, AST, and checkpoint tools exist only on the trusted
STDIO launcher boundary. HTTP MCP does not register them. They resolve the
configured ContextUnity checkout, use bounded fixed operations, and never
stage, commit, or rewrite source files.

## Workspace and documentation roots

- `FORGE_WORKSPACE_ROOT` is the containing workspace, normally
  `/absolute/path/to/ContextUnity`.
- The ContextUnity repository is the only Forge documentation/source authority
  below that workspace.
- `FORGE_DOC_ROOTS` contains stable ContextUnity Markdown roots. Explicit CLI
  or MCP paths should be narrower for one operation.
- Sibling `planner/` content is not Forge `_doc` input. Planner semantic memory
  belongs to the Planner MemPalace workflow.
- Path traversal, symlinks, non-Markdown documentation inputs, files outside the
  trusted checkout, and oversized inputs fail closed.

## Queue and worker behavior

Write-like MCP calls enqueue bounded metadata and return a durable job ID. The
request process does not open every source or build Code Map inline. While
`contextunity local mcp` is running, its lease-authorized jobs worker consumes
the queue.

```bash
# Enqueue one documentation refresh.
contextunity-forge docs refresh \
  --path contextunity/docs/runbooks/forge-provisioning.md

# Inspect only after an error or suspected stall.
contextunity-forge docs status JOB_ID

# Run one queue pass only when no MCP supervisor owns the worker.
contextunity-forge jobs worker --once
```

Do not run `jobs worker --once` from an unrelated shell while the MCP supervisor
is active. The worker requires the inherited lease-bound local write contract;
starting it without that contract fails closed.

## Verification and troubleshooting

1. Start `contextunity local mcp` from the repository root and confirm the MCP
   client completes initialization.
2. Run one bounded `search_docs` query. A usable hit has `score > 0` and
   `index_status=ready`.
3. Run `code_map_query(operation="doctor", refresh="never")` for Code Map
   health. A stale result is navigation evidence only; enqueue one refresh and
   let the supervised jobs worker consume it.
4. After a documentation enqueue error or stall, inspect the returned job ID;
   do not repeatedly enqueue identical jobs.

Common failures:

| Symptom | Meaning | Action |
|---|---|---|
| MCP import error after a source change | Long-lived Python process is stale | Restart the client-managed `contextunity local mcp` process once |
| `Local MCP write contract is unavailable` | A jobs writer was started outside the leased launcher | Stop that writer and use the supervised worker |
| Code Map job remains queued | No valid lease-authorized worker is consuming the queue | Keep/start the canonical MCP lifecycle; do not start a second unbound writer |
| Documentation search reports `missing` index state | Brain embedding/index capability is unavailable or still rebuilding | Verify Brain/worker health, then retry the representative search |
| Source rejected | Path is outside the trusted checkout or violates file policy | Correct the root/path; do not weaken validation |

## Deployment boundary

Ansible deploys Forge HTTP and the Forge durable jobs service required by the
platform. It does not deploy Forge MCP, port `8301`, an MCP systemd unit, local
checkout mounts, Code Map cache, or developer documentation roots. Local MCP
configuration must remain outside production inventory and service templates.
