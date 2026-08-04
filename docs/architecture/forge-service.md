# ContextForge architecture

ContextForge is the local/operator dashboard, operational CLI, and MCP
development surface. Source is under `services/forge/src/contextunity/forge/`.

| Surface | Entrypoint | Default transport |
|---|---|---|
| dashboard | `python -m contextunity.forge` | HTTP on `127.0.0.1:8300` |
| MCP for an agent host | `python -m contextunity.forge mcp` | stdio |
| remote/local HTTP MCP | `python -m contextunity.forge mcp --http` | HTTP on `127.0.0.1:8301` |
| operator CLI | `contextunity-forge status|traces|memory|events|docs` | command output |

The dashboard lives in `dashboard/`; CLI commands in `cli/`; Brain adapters in
`lab/brain_client.py`; the MCP server in `mcp/`; and its bounded active tools in
`lab/mcp/tools/`. There is no Forge compiler package: Forge calls implemented
Brain/Router/Worker surfaces.

## Documentation tools

Documentation ingestion and search use Brain, not a Forge-owned database.
Discovery is whitelist-based:

- roots come from explicit CLI `--path` values or `FORGE_DOC_ROOTS`;
- every root must remain under both `FORGE_WORKSPACE_ROOT` and the ContextUnity
  monorepo root; sibling roots such as `planner/` are rejected;
- only Markdown files are recursively scanned;
- symlinks, escapes, and oversized files are rejected;
- `contextunity-forge docs refresh` writes bounded metadata to the durable queue
  and returns a job ID; the canonical `contextunity-forge jobs worker` owns
  documentation discovery/Brain effects and Code Map publication outside the MCP
  process (`docs worker` is a deprecated compatibility alias);
- Forge MCP exposes `search_docs`, `get_doc`, `enqueue_doc_refresh`,
  `enqueue_doc_delete`, `enqueue_doc_rename`, and `get_doc_job_status`. `get_doc`
  returns deterministic pages of at most 64 bounded chunks with `next_offset`;
  chunk status is `not_reported` rather than causing per-chunk Brain RPCs. Queue tools access
  metadata only, public job failures expose stable sanitized codes/summaries,
  and MCP never runs a documentation worker or reads repository files;
- `search_docs(service=...)` filters by exact component identity (`brain`,
  `forge`, `router`, `worker`, etc.). Source classification is independent and
  persists as `source_group` (`contextunity.api`, `contextunity.docs`, or
  `contextunity.workspace`); callers omit `service` for cross-component search;
- full-corpus lists/statistics and staleness checks remain CLI operations so a
  slow scan cannot monopolize an agent's MCP request.

This supports current ContextUnity platform documentation, generated API
reference, and other operator-selected Markdown inside the monorepo. Planner
plans and roadmaps are intentionally excluded and remain semantically indexed
in the MemPalace `planner` wing. All accepted paths write to the configured
Brain tenant/store through gRPC. Many MCP or CLI callers
may enqueue concurrently, but one CLI worker holds a workspace-scoped OS process
lock for its entire lifetime. Additional supervised workers wait for the lock
and take over automatically when its owner exits. The owner processes pending
files before additional discovery, coalesces identical
`(source_path, revision)` work, and runs changed revisions of one path in queue
order. Each request accepts at most 64 roots, discovery accepts at most 4096
Markdown files, at most 256 jobs may remain active, and only the newest 1024
terminal jobs plus their referenced files are retained.

The process lock is the write-serialization boundary; the queue has no job/file
leases, heartbeats, or fencing tokens. If a worker crashes, the OS releases the
lock. The next owner atomically returns `discovering` jobs to `queued` and
`running` files to `pending` before draining work. Each file's exact SHA-256 is
verified again before Brain opens, and a mismatch reaches a failed terminal
status. Transient file failures receive three bounded attempts before the job
reports a bounded diagnostic. The queue is the exact-revision completion
authority: every pending attempt replays all current chunks, so a Brain write
interrupted after one chunk cannot make the retry report a false success.
Neither CLI nor MCP opens Brain SQLite directly.

The first deployment of this lock-based worker requires all older lease-based
workers to be stopped before the new worker starts. There is intentionally no
mixed-version live-writer compatibility path.

## Local evidence and MCP failures

The stdio-only server may additionally expose Code Map, ast-grep, and checkpoint
tools for the configured canonical worktree. Code Map is a disposable SQLite
navigation cache, never architecture authority. Discovery uses a deterministic,
code-owned top-down policy that prunes dependency/build directories before
descent; lockfiles and minified artifacts remain in the repository but are not
indexed. A rebuild atomically stores its quality snapshot, and graph queries
bound coherent nodes and edges before serialization.

Protocol-facing Forge failures follow the shared ContextUnity exception scheme.
Intentional local-evidence failures inherit `ContextUnityError` through
`ContextForgeLabError` and carry a stable `FORGE_LOCAL_EVIDENCE_*` code. MCP
middleware preserves `isError=true` failure semantics and exposes only sanitized
JSON error content: `error_code`, `message`, `retryable`, and optional `remedy`. It does not return
errors as successful tool payloads, log source payloads, or automatically retry
effectful queue/checkpoint operations. A dead transport remains agent-host
lifecycle ownership; a server health tool cannot make cached metadata live.

## Authentication

HTTP/dashboard surfaces require their configured security bootstrap. MCP stdio
under `contextunity local mcp` trusts only the local launcher boundary and
forwards the existing CLI credential to Brain. The launcher does not mint a
credential.

`FORGE_MCP_INSECURE=1` may relax HTTP development bind/startup checks, but it
never disables per-request Bearer verification or Brain authorization. HTTP/SSE
uses a closed tool-to-permission registry: undeclared tools and missing HTTP
request context fail closed. stdio uses a separate server instance and installs
no HTTP auth middleware.

## Configuration

Use `services/forge/forge.yaml.example` and `services/forge/.env.example` as the
field inventory. Important documentation settings include
`FORGE_WORKSPACE_ROOT`, `FORGE_DOC_ROOTS`, document-size limits, Brain endpoint,
and the documentation tenant. Host/port defaults are configuration values, not
authorization.

## Tests and planning evidence

```bash
uv run pytest services/forge/tests
```

Current implementation plans are under
`../planner/plans/complete/forge/` or the active planner tree; planner status,
not an old handoff page, is the delivery authority.
