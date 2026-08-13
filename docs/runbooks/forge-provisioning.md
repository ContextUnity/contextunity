# Forge MCP: local runtime and operation

Forge MCP is a **local development tool**. It runs on the developer machine or
inside the local agent host. ContextUnity's Ansible deployment does not install,
start, stop, or expose a Forge MCP systemd service.

## Which command to use

| Use case | Command | Transport | Processes started |
|---|---|---|---|
| Codex, Pi, IDE, or another MCP client | `contextunity local mcp` | STDIO | dedicated local Brain, Forge MCP, Forge jobs worker; optional `_doc` embedding consumer |
| Manual HTTP MCP testing | `contextunity local mcp --http` | HTTP on loopback port `8301` | dedicated MCP-only Brain and Forge MCP lifecycle |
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

Configure this command directly as a stdio MCP server in the agent host. It
starts or reuses Brain, starts Forge MCP, and stops only processes it owns. It
does not require `local init`, an operator profile, or a configured platform
secret. The launcher creates one endpoint-scoped mode-`0600` runtime signing
secret and mints only bounded `_doc` service bearers. Only the managed Brain
receives the signing secret. Forge receives a bounded reader bearer; the
sanitized jobs-worker child receives a bounded writer bearer and owns the
embedding consumer. Five minutes before bearer expiry, the launcher exits
cleanly so the MCP host restarts the complete leased runtime with fresh
credentials. The secret is not a user credential and is never shared across
worktree runtime directories.

The launcher performs these steps:

1. Resolve the worktree-local ContextUnity configuration without loading a canonical checkout `.env`.
2. Acquire a per-user lease for the dedicated MCP Brain endpoint; concurrent sessions reuse its reachable Brain.
3. Confine the signing secret to Brain, then pass only the least-privilege reader and writer bearers to their child processes.
4. Run Forge MCP in the foreground over stdin/stdout.
5. On normal exit, `SIGINT`, or `SIGTERM`, stop owned children and release the Brain lease; the final borrower stops a Brain that this lifecycle started.

This mode does **not** start Router, the platform Worker, Temporal, Forge
dashboard, or a public HTTP listener.

### Codex configuration

```toml
[mcp_servers.contextunity]
command = "uv"
args = ["run", "contextunity", "local", "mcp"]
cwd = "/absolute/path/to/ContextUnity/contextunity"
startup_timeout_sec = 20
tool_timeout_sec = 180
```

## Local checkout evidence tools

The trusted `contextunity local mcp` stdio server also exposes:

- `code_map_build` to enqueue a durable Code Map refresh and `code_map_query` for bounded reads;
- `code_map_inspect`, `code_map_explain`, and `code_map_impact` for source-bound review evidence;
- `code_map_overview` for topology, hotspots, and cycles; `code_map_analyze` for sandboxed expert SQL;
- `ast_grep_search` for bounded structural search with enclosing-symbol enrichment;
- `search_docs` and `get_doc` for current canonical `_doc` source records;
- `session_checkpoint` to rebuild the index once when source changes and enqueue changed documentation metadata.

These tools resolve only Forge configured ContextUnity worktree, execute fixed-argv
Git/`ast-grep` commands, and use the XDG cache. They never stage, commit, rewrite,
or ingest source inline. `FORGE_WORKSPACE_TOOLS_ENABLED=false` removes local
workspace tools; `FORGE_LOCAL_EVIDENCE_ENABLED` remains a deprecated compatibility
alias. HTTP/SSE never registers workspace-local tools.

`session_checkpoint` returns a partial or blocked receipt when the Code Map has
parse errors or the documentation queue rejects work. A deleted or renamed source
runs as one ordered cleanup/refresh job and removes only exact hash-matched `_doc`
records.

## Standalone Forge

```bash
python -m contextunity.forge
contextunity local mcp
contextunity local mcp --http
```

The first command serves the dashboard, the second uses stdio, and the third
binds HTTP MCP. Standalone processes require explicit Brain endpoint and auth
configuration.

Restart the client-managed MCP process after changing Forge MCP imports, tool
schemas, or launcher code. Refreshing Code Map or `_doc` does not reload Python
modules in an already running server.

## HTTP lifecycle

For a manually managed loopback server:

```bash
contextunity local mcp --http
```

Connect to `http://127.0.0.1:8301/mcp`. Stop it with `Ctrl-C`; the supervisor
releases the same leased Brain lifecycle.

HTTP requests require the bearer configured in `CU_FORGE_MCP_BEARER` even on
loopback. This is distinct from `FORGE_DOCS_SERVICE_BEARER`, which is passed
only to the documentation jobs worker.
`FORGE_MCP_INSECURE=1` only permits the explicitly local development bind; it
does not disable request authentication or Brain authorization. Never bind this
mode to an externally reachable interface.

## Local state and ports

| State | Default or resolution rule | Owner |
|---|---|---|
| Dedicated MCP Brain endpoint | `127.0.0.1:50151`; configure `forge.mcp_brain_port` | CLI launcher |
| Dedicated MCP Brain SQLite | explicit `forge.mcp_brain_sqlite_path`; propagated as `CU_BRAIN_SQLITE_PATH` | CLI launcher / Brain |
| Lease/runtime manifest | `${CU_FORGE_MCP_RUNTIME_BASE_DIR:-<system-temp>}/contextunity-<uid>/` | CLI launcher |
| Workspace cache | `${XDG_CACHE_HOME:-~/.cache}/contextunity/workspaces/<workspace-id>/` | Forge local tooling |
| Code Map database | `<workspace-cache>/code-map.sqlite` | Forge jobs worker |
| Maintenance queue | `<workspace-cache>/forge-jobs.sqlite3` | Forge MCP/CLI enqueue; jobs worker consumes |
| HTTP MCP endpoint | `127.0.0.1:8301/mcp` by default | local supervisor or opt-in Compose profile |

`CU_FORGE_MCP_RUNTIME_BASE_DIR` must point to a per-user shared location when
multiple agent hosts need to discover the same Brain lease. The default uses
the system temporary root rather than `XDG_RUNTIME_DIR` because different agent
hosts may receive different XDG environments.

Defaults are deliberately per-user and shared. Concurrent worktrees require
explicit unique Brain SQLite, loopback-port, and MCP runtime-base configuration;
they are not isolated by checkout path alone.

## Reset disposable MCP state

Configure an absolute isolated `forge.mcp_brain_sqlite_path`; the command refuses
the canonical `~/.contextunity/brain_local.sqlite3` path. Stop the dedicated MCP
launcher first, then inspect the exact targets without deleting anything:

```bash
contextunity local mcp-reset
```

After verifying the printed isolated Brain and workspace `forge-jobs.sqlite3`
paths, confirm deletion explicitly:

```bash
contextunity local mcp-reset --yes
```

Reset validates the endpoint manifest plus PID/start-time identities for the
managed Brain, borrowers, Forge MCP, and jobs worker. Live, unreadable,
unidentifiable, symlinked, wrong-owner, ambiguous, or path-escaped state refuses
before deletion. Only the isolated Brain DB, jobs DB, and their exact `-wal` and
`-shm` sidecars are disposable; missing targets are reported as no-ops.
`code-map.sqlite` is always preserved and reported as current or rebuild-required.
When rebuilding is required, restart `contextunity local mcp`, call
`code_map_build(force=true)`, and poll `get_workspace_job_status(job_id)` to
terminal success before documentation refreshes and queries. Never inspect or
delete Brain SQLite manually.

The CLI install includes the local ONNX and SQLite-vector embedding providers by
default. Brain configuration remains authoritative: when embedding enrichment is
disabled, or an installed provider/vector runtime is unavailable, Brain and the
dedicated MCP still start. Jobs, Code Map, `_doc` ingestion, and `get_doc` remain
available; `search_docs` returns bounded lexical results with
`ranking_mode="lexical"` and a typed `degraded_reason`. A ready vector runtime
returns `ranking_mode="semantic"` and ranked scores.

Do not inspect or edit Brain SQLite directly. MCP and Forge CLI communicate
with Brain through its gRPC API.

## Tools and transport boundary

The trusted STDIO server exposes documentation tools plus checkout-local tools:

- documentation: `search_docs`, `get_doc`, `enqueue_doc_refresh`,
  `enqueue_doc_delete`, `enqueue_doc_rename`, `get_doc_job_status`;
- source navigation: `code_map_build`, `code_map_query`, `code_map_inspect`, `code_map_explain`, `code_map_impact`, `code_map_overview`, `code_map_analyze`, and `ast_grep_search`;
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
- `FORGE_DOC_ROOTS` contains stable ContextUnity document-source roots. Explicit
  CLI or MCP paths should be narrower for one operation.
- Sibling `planner/` content is not Forge `_doc` input. Planner semantic memory
  belongs to the Planner MemPalace workflow.
- Path traversal, symlinks, unsupported source extensions, files outside the
  trusted checkout, and oversized inputs fail closed. Forge accepts
  `DOCUMENT_SOURCE_EXTENSIONS`: `.md`, `.py`, `.proto`, `.yaml`, and `.yml`.
  CU-487's canonical source-lifecycle owner is Brain's `SourceLifecycleUseCase`
  in `services/brain/src/contextunity/brain/source_lifecycle/__init__.py`;
  Forge admission policy is in
  `services/forge/src/contextunity/forge/documentation/sources.py`.

## Queue and worker behavior

Write-like MCP calls enqueue bounded metadata and return a durable job ID. The
request process does not open every source or build Code Map inline. While
`contextunity local mcp` is running, its lease-authorized jobs worker consumes
the queue.

Code Map refreshes build a staged SQLite database and publish it atomically.
Concurrent reads continue against the complete prior snapshot while the worker
builds and until publication completes; they never read a partially rebuilt
database. The shared MCP admission profile permits 12 total calls, including at
most 2 heavy `ast_grep_search` or removal-proof calls. Capacity exhaustion is a
typed retryable response, not an indefinitely queued request.

```bash
# Enqueue one documentation refresh.
contextunity-forge docs refresh \
  --path docs/runbooks/forge-provisioning.md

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
2. Run one bounded `search_docs` query. A usable hit has `score > 0` and the
   expected current `revision_id`.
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
| `search_docs` returns zero results or lacks the expected hit | No current canonical record ranked for that query, or an accepted refresh is not yet available | Check the enqueue job only after an error or suspected stall; otherwise verify the supervised worker and embedding capability, then retry a representative search |
| Source rejected | Path is outside the trusted checkout or violates file policy | Correct the root/path; do not weaken validation |

## Deployment boundary

Ansible deploys Forge HTTP and the Forge durable jobs service required by the
platform. It does not deploy Forge MCP, port `8301`, an MCP systemd unit, local
checkout mounts, Code Map cache, or developer documentation roots. Local MCP
configuration must remain outside production inventory and service templates.
