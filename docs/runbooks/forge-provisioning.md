# Forge MCP: local runtime and operation

Forge MCP is a **local development tool**. It runs on the developer machine or
inside the local agent host. ContextUnity's Ansible deployment does not install,
start, stop, or expose a Forge MCP systemd service.

## Which command to use

| Use case | Command | Transport | Processes started |
|---|---|---|---|
| Codex, Pi, IDE, or another MCP client | `contextunity local mcp` | STDIO | shared launcher-managed Brain, Forge MCP, Forge jobs worker; optional `_doc` embedding consumer |
| Manual HTTP MCP testing | `contextunity local mcp --http` | HTTP on loopback port `8301` | launcher-managed Brain, HTTP Forge MCP, and, when the write-capable lifecycle is enabled, Forge jobs worker owning `_doc` embedding consumption |
| Full local platform without forcing MCP | `contextunity local up` | service-specific | normal local Brain, Router, Worker, Forge HTTP, and configured optional services |
| Local Docker development | `docker compose --profile forge-mcp up forge-mcp` | HTTP on loopback port `8301` | opt-in Compose MCP container and its declared local dependencies |

For an agent integration, use `contextunity local mcp`. Configure the MCP host
with its `cwd` set to a validated Git worktree; the launcher requires that
validated worktree for its local evidence tools. Do not configure an HTTP URL
when the client is expected to own the server lifecycle: an HTTP MCP entry
connects to an already running server but does not start one.

## STDIO lifecycle

```text
agent host
  └─ contextunity local mcp                 foreground lifecycle owner
        ├─ shared leased Brain               127.0.0.1:50151 by default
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
credentials. The secret is not a user credential. Endpoint runtime state is
shared by compatible launcher borrowers; workspace state is not.

The launcher performs these steps:

1. Resolve the current worktree's ContextUnity configuration without loading a canonical checkout `.env`.
2. Acquire a per-user lease for the launcher-managed MCP Brain endpoint; compatible concurrent sessions, including sessions in other worktrees, reuse its reachable Brain.
3. Confine the signing secret to Brain, then pass only the least-privilege reader and writer bearers to their child processes.
4. Run Forge MCP in the foreground over stdin/stdout.
5. On normal exit, `SIGINT`, or `SIGTERM`, stop owned children and release the Brain lease; the final borrower stops a Brain that this lifecycle started.

This mode does **not** start Router, the platform Worker, Temporal, Forge
dashboard, or a public HTTP listener.

### Request cancellation and deadlines

For an in-progress local Code Map read, an MCP client can send
`notifications/cancelled` with the exact `tools/call` request ID. Forge interrupts
only that request's SQLite connection and retains its MCP admission until the
worker has closed the connection and completed cleanup. The cancellation protocol
does not produce a normal tool result; callers can continue using the same stdio
session after cleanup.

A bare stdio disconnect is not a protocol cancellation signal. Without
`notifications/cancelled`, the request remains bounded by its request deadline
and retains admission through cleanup. Retry after the typed Code Map timeout;
do not promise an immediate SQLite interrupt from a disconnected client.

### Worktree STDIO contract

The trusted STDIO server exposes one closed `worktree` tool. It accepts only
`action` plus the fields assigned to that action; it is not a CLI command, HTTP
tool, or MCP root. Existing tools remain current-worktree-only and take no
cross-worktree parameter.

- `worktree(action="list")` takes no other fields and returns bounded
  same-common-dir worktree identities, state, jobs-store presence, and safe Code
  Map snapshot metadata.
- `worktree(action="init", path?)` takes only an optional canonical absolute
  path to a discoverable non-orphaned same-common-dir worktree. Without `path`,
  it initializes the current worktree and writes its versioned
  `workspace-manifest.json` in that worktree's cache.
- `worktree(action="purge", workspace_id=...)` accepts only one initialized
  workspace identity. It is limited to an orphaned non-current worktree, admits
  and runs one fenced purge job synchronously, and returns `status="purged"`
  with its `job_id` only after the job and final cache removal succeed.
- `worktree(action="diff", workspace_id=..., other_workspace_id=..., limit?)`
  requires two distinct initialized identities; `limit` is 1 through 100 and
  defaults to 20. It compares only validated persisted Code Map snapshots.

Malformed or unexpected fields, noncanonical or unavailable paths, different
common directories, unsafe manifests, and missing or incompatible snapshots
fail closed. Diff does not inspect a live checkout, refresh or rebuild a Code
Map, infer history, or compare overlays.

Purge revalidates that the target is orphaned and non-current, no longer exists
at its recorded root, and still matches its persisted worktree, common-directory
path plus device/inode generation, and cache identity. Init passes its observed
common-directory generation into the resolver before it can create a cache or
manifest; recovery rejects an old generation before a cache write. It takes
target locks before destructive effects. Ambiguous,
live, unreadable, path-escaped, identity-mismatched, or locked targets fail
closed.

After terminal logical deletion, physical finalization uses its parent-owned
recovery record. The manifest phase verifies the owner-only
`.workspace-instance` marker before removing `workspace-manifest.json`, then
advances the recovery record to the cache phase. The cache phase verifies that
marker again and removes it before releasing target locks and removing the
cache directory; a marker mismatch or same-name replacement fails closed.

The jobs database is the retry/purge journal. Before any Brain delete, the runner
persists one workspace purge-plan epoch and its exact per-document delete operation
IDs. Retry exhaustion, request cancellation, or a later purge invocation reuses
that plan and its IDs;
it never derives a new Brain idempotency key from a replacement job. The runner
then records corresponding lifecycle receipts and the terminal purge receipt.
Before finalization, it writes a bounded secure parent-owned recovery record
at `<workspace-cache-parent>/.workspace-purge-recovery/<workspace-id>.json`,
outside the workspace cache. The record binds target identity, the terminal job
and receipt inventory, and physical-finalization state. Purge discovers it
before opening a new jobs database.

Service-owned idempotent finalization revalidates the orphan and checks the
request deadline/cancellation before every destructive effect. It advances the
record through Code Map artifacts, jobs
store, manifest, and an identity-bound tombstone rename/removal in that order.
It removes the recovery record only after tombstone removal. A failed
finalization retains the recovery record, original job and receipt, and manifest
so a repeated purge resumes physical finalization without another Brain document
delete. Cache entry enumeration is bounded and deadline-aware. The trusted cache
parent is an authority boundary; finalization preserves a same-name replacement
after the verified cache was renamed, but does not claim protection from a hostile
trusted-parent owner. The manifest is worktree identity, never a journal.

Before terminal completion, retryable Brain-delete, request-interruption, and lock errors leave the
durable job queued until its configured attempt limit; non-retryable contract,
identity, and CAS-result errors fail it. One invocation runs at most one runner
attempt and raises when it does not succeed; concurrent identical public purge
calls serialize to the same terminal job/outcome, and a later purge invocation can run
the queued job again. Once the terminal receipt and runner completion are
durable, recovery discovery resumes only service finalization. The journal
remains through every document CAS delete, terminal receipt, and runner
completion; retry state never moves to the manifest.

Persisted `_doc` compatibility is limited to source/revision and lifecycle
identity for associating an existing canonical record with a worktree snapshot.
It neither creates per-worktree `_doc` authorities nor copies or physically
purges historical Brain records.

This contract adds no CLI commands, MCP roots, arbitrary-repository support,
Git mutation, overlays, cross-worktree parameters on existing tools, or
historical physical purge.

### Codex configuration

Every stdio MCP host must set `cwd` to a validated Git worktree. It is not
the workspace parent or an arbitrary project directory.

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
to the documentation jobs worker and the guarded local stdio Forge process for
synchronous orphan-workspace purge; it is never passed to the HTTP MCP process.
`FORGE_MCP_INSECURE=1` only permits the explicitly local development bind; it
does not disable request authentication or Brain authorization. Never bind this
mode to an externally reachable interface.

## Local state and ports

| State | Default or resolution rule | Owner |
|---|---|---|
| Launcher-managed Brain endpoint | `127.0.0.1:50151`; configure `forge.mcp_brain_port` | CLI launcher |
| Launcher-managed Brain storage | `forge.mcp_brain_sqlite_path`, when configured; propagated as `CU_BRAIN_SQLITE_PATH` | CLI launcher / Brain |
| Endpoint lease/runtime manifest | `${CU_FORGE_MCP_RUNTIME_BASE_DIR:-<system-temp>}/contextunity-<uid>/`; endpoint-scoped, not worktree-scoped | CLI launcher |
| Workspace cache | `${XDG_CACHE_HOME:-~/.cache}/contextunity/workspaces/<workspace-id>/` | Forge local tooling |
| Versioned workspace manifest | `<workspace-cache>/workspace-manifest.json`; canonical worktree identity, never a journal | Forge local tooling |
| Purge recovery record | `<workspace-cache-parent>/.workspace-purge-recovery/<workspace-id>.json`; owner-only terminal-finalization state outside the cache | Forge local tooling |
| Code Map database | `<workspace-cache>/code-map.sqlite` | Forge jobs worker |
| Maintenance queue and retry/purge journal | `<workspace-cache>/forge-jobs.sqlite3` | Forge MCP/CLI enqueue; jobs worker consumes |
| HTTP MCP endpoint | `127.0.0.1:8301/mcp` by default | local supervisor or opt-in Compose profile |

`CU_FORGE_MCP_RUNTIME_BASE_DIR` must point to a per-user shared location when
multiple agent hosts need to discover the same Brain lease. The default uses
the system temporary root rather than `XDG_RUNTIME_DIR` because different agent
hosts may receive different XDG environments.

The launcher-managed Brain lease is deliberately per-user and shared. Worktree
isolation is provided by the separate workspace caches, versioned manifests,
jobs journals, per-worktree recovery records, and Code Map databases; do not
assign unique Brain SQLite paths, loopback ports, or runtime-base directories
merely because sessions use separate worktrees.

### Local cache trust boundary

Workspace cache, recovery, and launcher runtime directories are owner-only
local state. Forge protects normal concurrent operations, stale state, symlink
substitution, malformed manifests, and accidental replacement through exact job
claims, instance tokens, descriptor-safe reads, durable receipts, and retry.

The local MCP threat boundary trusts processes running as the owning OS user.
It does not claim isolation from a hostile same-UID process that can arbitrarily
rename or replace the trusted cache or recovery parent directory. Such isolation
requires a separately deployed host-owned coordinator; do not infer it from
`flock`, owner-only permissions, or no-follow path checks.

## Reset disposable MCP state

Stop the MCP launcher and jobs worker, then inspect the admission-state target:

```bash
contextunity local mcp-reset
```

After verifying the printed `mcp-admission` directory, confirm deletion:

```bash
contextunity local mcp-reset --yes
```

Reset validates runtime identities and acquires the worker and job-store fences.
Live processes or unsafe admission entries refuse deletion. The command removes
only recognized files inside the stopped runtime's `mcp-admission` directory.
Brain cells, canonical `_doc` records, jobs, receipts, and Code Map remain intact.
Missing admission state is a no-op.

Normal job-repository startup separately rebuilds a readable, structurally
incompatible `forge-jobs.sqlite3` cache into the current `forge-jobs/v1` schema.
Only the jobs cache and its exact SQLite sidecars are replaced; cached jobs,
events, subscriptions, and local lifecycle receipts are discarded. Brain's
canonical cells and document records remain intact. Current compatible job
caches retain their contents. Read-only admission (`create=False`), corrupt
SQLite, and unsafe filesystem identities fail closed without rebuilding.

Canonical Brain startup upgrades the exact admitted source-lifecycle catalog to
the current catalog in one transaction. Source and revision records gain the
explicit `not_redacted` status; cells, document manifests, and embeddings retain
their contents. Unsupported catalogs or invalid persisted records refuse
startup and roll back schema changes. Brain storage is never a disposable cache.

The CLI install includes the local ONNX and SQLite-vector embedding providers by
default. Brain configuration remains authoritative: when embedding enrichment is
disabled, or an installed provider/vector runtime is unavailable, Brain and the
launcher-managed MCP lifecycle still starts. Jobs, Code Map, `_doc` ingestion, and `get_doc` remain
available; `search_docs` returns bounded lexical results with
`ranking_mode="lexical"` and a typed `degraded_reason`. A ready vector runtime
returns `ranking_mode="semantic"` and ranked scores.

Do not inspect or edit Brain SQLite directly. MCP and Forge CLI communicate
with Brain through its gRPC API.

## Tools and transport boundary

Forge has 22 MCP tools in the full local surface. Exactly five are shared by
HTTP/SSE and stdio: `enqueue_doc_refresh`, `enqueue_doc_delete`,
`enqueue_doc_rename`, `get_doc_job_status`, and `traverse_cell_graph`. HTTP/SSE
registers no others.

Stdio adds exactly 17 tools: `search_docs`, `get_doc`, `code_map_build`,
`code_map_query`, `code_map_explain`, `code_map_inspect`, `code_map_overview`,
`code_map_analyze`, `code_map_impact`, `code_map_prove_removal`,
`ast_grep_search`, `session_checkpoint`, `get_workspace_job_status`,
`subscribe_workspace_job`, `read_workspace_job_events`,
`acknowledge_workspace_job_events`, and `worktree`. `worktree` accepts only
the closed `list`, `init`, `purge`, and `diff` actions.

Checkout-local Code Map, AST, and checkpoint tools exist only on the trusted
STDIO launcher boundary. HTTP MCP does not register them. They resolve the
validated Git worktree, use bounded fixed operations, and never
stage, commit, or rewrite source files.

## Workspace and documentation roots

- The launcher derives its workspace from the host's validated Git-worktree
  `cwd` and owns that identity for the session.
- The ContextUnity repository is the only Forge documentation/source authority
  inside that server-owned workspace.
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

Do not run `contextunity-forge jobs worker --once` from an unrelated shell while
the MCP supervisor is active. The worker requires the inherited lease-bound local
write contract; starting it without that contract fails closed.

### Durable limits and recovery

The worker lock is one owner-only, descriptor-contained advisory `flock` for a
complete worker lifetime. A successor that acquires it recovers interrupted
running jobs immediately; normal lease expiry also requeues work. Claims carry
an incrementing lease epoch, and completion, failure, progress, or renewal from
an expired owner is fenced out. A claim defaults to three attempts, accepts at
most ten, and permits leases up to 300 seconds. Retryable failures requeue only
while attempts remain; non-retryable failures become terminal.

The jobs journal bounds active jobs at 256 per workspace, retained terminal jobs
at 1,024, events at 4,096, subscriptions at 256, payloads at 64 KiB, and a
subscription lifetime at one hour. Retention does not delete a terminal job or
event still needed by an unexpired subscription. Document lifecycle receipts
are append-only and exact replay of the same operation is idempotent; purge
reuses the persisted plan epoch and document operation IDs rather than deriving
replacement-job idempotency keys.

Code Map publication stages and validates a complete SQLite snapshot before its
fenced replacement. The builder bounds each source file to 8 MiB, and the purge
recovery record is owner-only, capped at 4 KiB, and enumerates at most 16 cache
entries. Descriptor-relative opens reject symlinks and verify device/inode
identity where the operation needs a stable target. These safeguards coordinate
normal same-UID local processes; they do not isolate a hostile process that owns
the trusted cache parent.

## Verification and troubleshooting

1. Start `contextunity local mcp` from the repository root and confirm the MCP
   client completes initialization.
2. Run one bounded `search_docs` query. A usable hit has `score > 0` and the
   expected current `revision_id`.
3. Run `code_map_query(operation="doctor", refresh="never")` for Code Map
    health. A stale result is navigation evidence only; enqueue one refresh and
    let the supervised jobs worker consume it. When available, its
    `changed_source_paths` compare current source with the persisted Code Map
    snapshot, not with Git `HEAD`.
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
