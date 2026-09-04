# ContextForge architecture

ContextForge is the local/operator dashboard, operational CLI, and MCP
development surface. Source is under `services/forge/src/contextunity/forge/`.

| Surface | Entrypoint | Default transport |
|---|---|---|
| dashboard | `python -m contextunity.forge` | HTTP on `127.0.0.1:8300` |
| MCP for an agent host | `contextunity local mcp` | stdio |
| remote/local HTTP MCP | `contextunity local mcp --http` | HTTP on `127.0.0.1:8301` |
| operator CLI | `contextunity-forge status|traces|memory|docs` | command output |

The dashboard lives in `dashboard/`; CLI commands in `cli/`; Brain adapters in
`lab/brain_client.py`; the MCP server in `mcp/`; and its bounded active tools in
`lab/mcp/tools/`. There is no Forge compiler package: Forge calls implemented
Brain/Router/Worker surfaces.

## Documentation tools

Documentation ingestion and search use Brain, not a Forge-owned database.
Discovery is whitelist-based:

- roots come from explicit CLI `--path` values or `FORGE_DOC_ROOTS`;
- every root must remain under the launcher-validated, server-owned workspace
  and the ContextUnity monorepo root; sibling roots such as `planner/` are
  rejected;
- only supported documentation sources (`.md`, `.py`, `.proto`, `.yaml`, and
  `.yml`) are recursively scanned;
- symlinks, escapes, and oversized files are rejected;
- `contextunity-forge docs refresh` writes bounded metadata to the durable queue
  and returns a job ID; the canonical `contextunity-forge jobs worker` owns
  documentation discovery/Brain effects and Code Map publication outside the MCP
  process (`docs worker` is a deprecated compatibility alias);
- exactly five tools are shared by HTTP/SSE and stdio:
  `enqueue_doc_refresh`, `enqueue_doc_delete`, `enqueue_doc_rename`,
  `get_doc_job_status`, and `traverse_cell_graph`. Stdio adds exactly 17
  workspace tools: `search_docs`, `get_doc`, eight Code Map tools,
  `ast_grep_search`, `session_checkpoint`, `get_workspace_job_status`,
  `subscribe_workspace_job`, `read_workspace_job_events`,
  `acknowledge_workspace_job_events`, and `worktree`. The complete local
  surface is therefore 22 tools. HTTP/SSE cannot discover the 17 stdio-only
  tools. `get_doc` returns pages of at most 64 current source records with one
  shared `revision_id` and `next_offset`; it filters by exact workspace scope
  plus canonical repository-relative `source_key`. Queue tools access metadata
  only and public job failures expose stable sanitized codes/summaries. The MCP
  server itself neither runs a documentation worker nor reads repository files;
  a writable `contextunity local mcp` launcher starts, supervises, and shuts down
  its mandatory CLI-owned docs worker outside a tool call;
- `search_docs` accepts only `query` and `limit`. It requires canonical
  `source_family=documentation`, `normalization_profile_id=documentation-symbols`,
  and current `source_revision_id`; foreign-workspace hits are excluded inside
  Brain before candidate ranking through exact workspace scope;
- canonical source lifecycle persists `source_record_ordinal`; exact-source
  QueryCells pages order by `(source_record_ordinal, id)` on SQLite and Postgres,
  and `get_doc` rejects gaps, duplicate offsets, or mixed revisions;
- full-corpus lists/statistics and staleness checks remain CLI operations so a
  slow scan cannot monopolize an agent's MCP request.

This supports current ContextUnity platform documentation and other
operator-selected supported sources inside the monorepo. Planner plans and
roadmaps are intentionally excluded and remain semantically indexed
in the MemPalace `planner` wing. All accepted paths write to the configured
Brain tenant/store through gRPC. Many MCP or CLI callers
may enqueue concurrently into the workspace-scoped durable Forge job repository.
The canonical CLI worker holds the workspace-cache process lock while draining
jobs; supervised successors recover interrupted running claims after taking the
lock. Jobs are admitted and claimed in durable order, coalesce exact active
requests, and preserve bounded attempts, progress, events, and terminal status.
Each request accepts at most 64 roots, discovery accepts at most 4096 Markdown
files, at most 256 jobs may remain active, only the newest 1024 terminal jobs
plus their referenced files are retained, and a purge plan contains at most 1000
receipt-backed document operations.

Every running job has a renewable owner lease and monotonically increasing lease
epoch. The runner heartbeats the lease while its handler executes. Claim
transitions, progress, lifecycle receipts, and fenced publication validate the
live owner and epoch; stale or expired claims fail closed. Expired claims are
requeued within their attempt budget or fail terminally, while process-lock
takeover recovers claims abandoned by the previous worker without waiting for
lease expiry. Each file's exact SHA-256 is verified again before Brain opens.
When an upsert source changes, the repository atomically supersedes the fenced
claim with at most one successor carrying the same canonical refresh intent; the
successor rediscovers current source content when claimed. A same-plan ABA change
replays once on the current claim using durable exact-operation receipts, and a
second same-plan drift remains retryable instead of creating a no-progress chain.
Delete recreation remains a typed terminal failure. Durable receipts prevent an
interrupted or superseded attempt from reporting false success.
Neither CLI nor MCP opens Brain SQLite directly.

For orphan purge, the service owns common-directory-generation admission and
public request serialization; the repository owns the immutable generation-bound
plan and receipts; the backend owns guarded Brain/delete and cache-finalization
phases. Cancellation preserves the plan, completed receipts, and recovery record
for a later request.

The workspace jobs database is disposable runtime state with one canonical
schema at SQLite `user_version=3`. Fresh pristine files create that exact schema;
any nonempty version or DDL/index/foreign-key/constraint/trigger mismatch fails
closed without migration or automatic deletion. Recovery uses the stopped-process
`contextunity local mcp-reset` procedure documented in the provisioning runbook.

## Local evidence and MCP failures

The stdio-only server exposes Code Map, ast-grep, and checkpoint tools for the
server-owned worktree resolved from the launcher `cwd`. Code Map is a disposable SQLite
navigation cache, never architecture authority. Discovery uses a deterministic,
code-owned top-down policy that prunes dependency/build directories before
descent; lockfiles and minified artifacts remain in the repository but are not
indexed. A rebuild atomically stores its quality snapshot, and graph queries
bound coherent nodes and edges before serialization. The canonical
`code_map.index_schema.SCHEMA_VERSION` is part of the current-index predicate:
missing, older, malformed, or future schema metadata forces a disposable rebuild
before query SQL runs. Ranked discovery
uses SQLite ordering and keyset admission with a `limit + 1` probe; it never
materializes the complete candidate corpus or performs per-corpus-candidate
queries. Package-qualified protobuf RPC identities remain exact, while the
short `Service.Method` form resolves only when its package suffix is globally
unique.

`code_map_query(operation="doctor")` defaults to `mode="summary"`: it reads
only bounded SQLite/index counts and reports
`changed_source_paths_status="not_checked"`. Summary does not inspect live
source, capture digests, run Git, infer currentness, or enqueue refresh work.
When the cache is schema-valid and readable, Doctor returns
`status="ready"`, `index_state="unchecked"`, and
`evidence_currentness="unchecked_source"`: the graph snapshot is usable, but
its source currentness was deliberately not checked. `stale`, `missing`, and
`invalid` remain failure/currentness states and are not synonyms for unchecked.
`mode="candidates"` returns bounded eligible `git status --porcelain` paths as
`git_hint` routing candidates only. `mode="audit"` compares the persisted
per-file `mtime_ns` and `size` manifest with a descriptor-safe live inventory,
hashing only metadata candidates; it returns `metadata_audit`. Both path modes
carry `changed_source_paths_authority="diagnostic_candidates_only"` and are not
source-currentness certificates. RPC classification rows require explicit audit
mode and remain response-bounded. Exact full source comparison remains a
separate proof-owner primitive, not an ordinary Doctor route.

The stdio-only `code_map_prove_removal` tool returns bounded static evidence;
it never executes tests or emits `proven_absent`. Its manifest-bound build
producer records residual, graph, Git deletion or rename, replacement, corpus,
fingerprint, producer-ID, and argv-digest evidence atomically. Every dimension
is fenced both by the public source-domain worktree fingerprint and by a digest
of the exact bounded corpus inventory it inspected, including non-Code-Map
files. Missing/type-changed roots, unreadable inventory, unstable fingerprints,
or a pre-serialization finding cap return a typed non-clean outcome. A separate
registered architecture-conformance check runs the required tests. Missing, malformed, failed,
mismatched, or unregistered evidence remains non-clean and fails the check.
Its public `forbidden` rows are discriminated `{kind, value, replacement}` objects
for `module_path`, `symbol`, `import`, `entrypoint`, or `config`; the server derives
the matching internal replacement selector. `module_path` accepts only a dotted
module identity without a `.py` suffix, not a repository-relative source path.

Protocol-facing Forge failures follow the shared ContextUnity exception scheme.
Intentional local-evidence failures inherit `ContextUnityError` through
`ContextForgeLabError` and carry a stable `FORGE_LOCAL_EVIDENCE_*` code. MCP
middleware preserves `isError=true` failure semantics and exposes only sanitized
JSON error content: `error_code`, `message`, `retryable`, and optional `remedy`. It does not return
errors as successful tool payloads, log source payloads, or automatically retry
effectful queue/checkpoint operations. A dead transport remains agent-host
lifecycle ownership; a server health tool cannot make cached metadata live.

Every MCP tool call also acquires one non-blocking aggregate slot under the
shared per-user MCP runtime. Subprocess/static-proof tools additionally acquire
one heavy slot, and workspace event reads acquire one long-poll slot. Defaults
are `12` aggregate, `2` heavy, and `4` long-poll; class limits cannot exceed the
aggregate limit. Slot locks are process-owned `flock` descriptors, so normal
completion, cancellation, and process death release capacity without stale PID
records. The first over-limit call returns retryable `FORGE_MCP_CAPACITY` while
the initialized stdio/HTTP channel remains usable. HTTP authorization runs
before admission, so denied calls consume no slots.

## Authentication

HTTP/dashboard surfaces require their configured security bootstrap. MCP stdio
under `contextunity local mcp` trusts only the local launcher boundary and needs
no user/operator credential. The launcher creates an endpoint-scoped runtime
secret, mints separate bounded documentation reader and writer bearers, and
passes the secret only to its managed Brain.

`FORGE_MCP_INSECURE=1` may relax HTTP development bind/startup checks, but it
never disables per-request Bearer verification or Brain authorization. HTTP/SSE
uses a closed tool-to-permission registry: undeclared tools and missing HTTP
request context fail closed. stdio uses a separate server instance and installs
no HTTP auth middleware.

## Configuration

Use `services/forge/forge.yaml.example` and `services/forge/.env.example` as the
field inventory. Important documentation settings include
`FORGE_DOC_ROOTS`, document-size limits, Brain endpoint, the documentation
tenant, `CU_FORGE_MCP_RUNTIME_DIR`, and the three
`CU_FORGE_MCP_CAPACITY_*` limits. Host/port defaults are configuration values,
not authorization.

## Tests and planning evidence

```bash
uv run pytest services/forge/tests
```

Current implementation plans are under
`../planner/plans/complete/forge/` or the active planner tree; planner status,
not an old handoff page, is the delivery authority.
