# ADR-0019: Local Platform and MCP Brain Lifecycles Are Separate

## Status

Accepted — 2026-08-13.

## Context

ContextUnity has two local composition roots that need Brain capabilities:

- `contextunity local up` starts the local platform and its long-lived Brain;
- `contextunity local mcp` starts Forge MCP for one checkout or worktree and
  needs Brain APIs for the reserved `_doc` tenant.

The two roots have different owners and lifetimes. The platform Brain may serve
multiple platform components and tenants until the operator stops the platform.
The MCP launcher is client-managed, may be started by several short-lived agent
sessions, and stops its shared launcher-managed Brain after the last borrower
exits. Each worktree retains its own cache, identity manifest, jobs journal, and
Code Map snapshot.

Brain can provide storage and exact reads without vector enrichment. Local ONNX
and SQLite-vector dependencies are installed by default, but operator
configuration, unavailable provider assets, or an unavailable vector backend may
make semantic ranking unavailable. That condition must not turn all Brain or MCP
capabilities into one startup dependency.

Forge also owns two SQLite stores that are not Brain databases:

- `forge-jobs.sqlite3` is disposable scheduler, lease, fencing, event, and
  lifecycle-receipt control-plane state;
- `code-map.sqlite` is a replaceable source-graph cache derived from the live Git
  worktree.

Combining these stores with Brain would couple different schema, transaction,
reset, corruption, and rebuild boundaries.

## Decision

### 1. `local up` and `local mcp` own separate Brain lifecycles

`local mcp` uses one launcher-managed Brain endpoint for compatible concurrent
MCP borrowers. It does not borrow the Brain started by `local up`. The managed
Brain and its launcher lease manifest are shared runtime authorities; Forge
workspace state is not.

```text
contextunity local up
  -> platform Brain endpoint
  -> platform Brain SQLite

contextunity local mcp
  -> shared launcher-managed Brain endpoint
  -> launcher-managed Brain storage
  -> reserved `_doc` tenant

each resolved worktree
  -> workspace cache / workspace-manifest.json
  -> forge-jobs.sqlite3
  -> code-map.sqlite
```

The endpoint-scoped launcher manifest binds the managed Brain to PID/start-time
identity, borrower leases, write-contract fingerprint, and capacity profile.
The final borrower may stop only that managed Brain. It must not stop, restart,
reset, or delete the platform Brain.

Each initialized worktree has a canonical, versioned `workspace-manifest.json`
in that worktree's own workspace cache. It binds the resolved root, Git common
directory, stable workspace identity, and instance token. There is no
common-dir-shared workspace manifest, and a workspace manifest is never a job,
retry, or purge journal.

The launcher resolves that worktree from the MCP host's validated `cwd`; the
server owns the identity after validation. Clients do not select a workspace or
Brain lifecycle through environment overrides.

### 2. Starting `local up` does not live-migrate an active MCP session

If MCP starts first and later `local up` starts the platform Brain, both may run
in parallel because their lifecycle authorities are distinct. The MCP session
does not switch Brain endpoints while jobs or borrowers are active.

This avoids splitting `_doc` writes, receipts, and reads across authorities in
the middle of one session. A future shared-Brain mode requires an explicit
reconnect or restart boundary and a separate accepted extension to this ADR.

### 3. Embedding capability is optional; degradation is explicit

The CLI installation includes the supported local embedding dependencies by
default. Brain configuration remains authoritative and may disable enrichment.
Provider/runtime or vector-backend unavailability also produces a degraded Brain
rather than a failed Brain.

When embeddings are available, canonical `SearchCells` uses semantic/hybrid
ranking and reports `ranking_mode="semantic"`. When embeddings are disabled or
unavailable, Brain owns the transition to text-only retrieval and reports
`ranking_mode="lexical"` plus a typed `degraded_reason`.

The degraded MCP contract preserves:

- MCP startup and tool discovery;
- Forge jobs and Code Map operations;
- `_doc` source ingestion and durable lifecycle receipts;
- exact canonical `get_doc` reads;
- bounded lexical `search_docs` results.

Forge does not scan an arbitrary documentation corpus or infer degradation from
empty results. It projects Brain's terminal `SearchCells` ranking metadata. When
capability is known unavailable before search, Forge uses canonical bounded
`QueryCells(query_text=..., exact workspace scope, limit+1)` and reports the same
lexical/degraded contract.

Typed embedding-provider failures may degrade retrieval. Authentication,
authorization, malformed protocol, tenant/scope violations, and Brain transport
failures remain errors and are not converted into lexical success.

### 4. Brain, workspace journals, and Code Map remain separate persistence authorities

```text
live Git worktree
  -> workspace cache
       -> workspace-manifest.json # versioned worktree identity, never a journal
       -> code-map.sqlite          # derived source graph
       -> forge-jobs.sqlite3       # retry/purge journal and lifecycle receipts

shared launcher-managed Brain
  -> Brain storage          # canonical `_doc` records and Brain state
```

The jobs database is the durable retry/purge journal. The runner retains it
while it executes logical expected-revision document CAS deletes, records their
lifecycle receipts and a terminal purge receipt, and completes the purge job.
Before service finalization, it writes a bounded, secure parent-owned recovery record at
`<workspace-cache-parent>/.workspace-purge-recovery/<workspace-id>.json`,
outside the workspace cache. The record binds the target identity, terminal job
and receipt inventory, and physical-finalization state. A purge discovers that
record before opening a new jobs database.

Service-owned idempotent finalization then revalidates the orphan and advances
the recovery record through Code Map artifacts, jobs store, manifest, and cache
removal in that order. The owner-only `.workspace-instance` marker remains after
manifest removal as the immutable instance-token anchor; final cache removal
revalidates it before unlinking it immediately before `rmdir`. It removes the
recovery record only after the cache has been removed. A finalization failure
retains the recovery record and original job/receipt; the manifest remains until
its phase, and the marker remains through the cache phase, so a repeated purge
resumes physical finalization without another Brain document delete. A manifest
never records purge progress and cannot substitute for the jobs journal.

`mcp-reset` operates only on explicitly resolved launcher-managed Brain state
and disposable Forge jobs state after its process/path guards pass. It preserves
`code-map.sqlite` and never targets the platform Brain.

### 5. Worktree lifecycle is a closed STDIO contract

The trusted STDIO MCP server exposes exactly one `worktree` tool with the closed
actions `list`, `init`, `purge`, and `diff`. It is not a CLI command, HTTP tool,
or MCP root. Existing tools remain scoped to the worktree resolved from the
current working directory and take no cross-worktree parameter.

- `worktree(action="list")` accepts no other fields and returns bounded
  same-common-dir worktree identities and their active, uninitialized, or
  orphaned state plus safe jobs/Code Map store projections.
- `worktree(action="init", path?)` accepts only an optional canonical absolute
  path to a discoverable, non-orphaned same-common-dir worktree; without `path`
  it initializes the current worktree. It writes that worktree's own versioned
  cache manifest.
- `worktree(action="purge", workspace_id=...)` accepts only one initialized
  workspace identity. It is limited to an orphaned non-current worktree, admits
  and runs one fenced purge job synchronously, and returns
  `status="purged"` with its `job_id` only after that job and final cache removal
  succeed.
- `worktree(action="diff", workspace_id=..., other_workspace_id=..., limit?)`
  requires distinct initialized identities and compares only their validated,
  persisted Code Map snapshots. `limit` is 1 through 100 and defaults to 20.

Unexpected fields, malformed identities, noncanonical paths, unavailable paths,
different common directories, unsafe or unreadable manifests, absent snapshots,
and incompatible snapshots fail closed. Diff neither reads a live checkout nor
refreshes, rebuilds, infers, or overlays a snapshot.

Purge revalidates that the target is orphaned and non-current, no longer exists
at its recorded root, and still matches its persisted worktree, common-directory,
and cache identity. It then takes target locks before destructive effects.
Ambiguous, live, unreadable, path-escaped, identity-mismatched, or locked state
fails closed.

Before terminal completion, retryable Brain-delete and lock errors leave the
durable job queued until its configured attempt limit; non-retryable contract,
identity, and CAS-result errors fail it. One tool invocation runs at most one
runner attempt and raises when that attempt does not reach `succeeded`; a later
purge invocation can run the queued job again. Once the terminal receipt and
runner completion are durable, recovery discovery resumes only service
finalization. The journal remains through every document CAS delete, terminal
receipt, and runner completion; retry state never moves to the workspace
manifest.

Any persisted `_doc` compatibility is limited to the source/revision and
lifecycle identity needed to associate an already persisted canonical record
with a worktree snapshot. It does not create per-worktree `_doc` authorities,
copy records, widen documentation roots, or physically purge historical Brain
records.

This contract does not add CLI commands, MCP roots, arbitrary-repository
support, Git mutation, overlays, cross-worktree parameters on existing tools,
or historical physical purge.

## Consequences

- `local up` and `local mcp` may consume more memory because each can run a Brain
  process and load an embedding model independently.
- Platform Brain data and MCP `_doc` data are not automatically shared.
- MCP worktree caches remain separate without requiring unique Brain ports,
  SQLite paths, or runtime-base directories.
- Missing vectors reduce ranking quality but do not remove exact documentation,
  queue, or source-graph capabilities.
- Scheduler traffic and Code Map rebuilds cannot lock or migrate Brain SQLite.
- Code Map corruption or deletion does not erase job history or Brain records;
  jobs reset does not erase Code Map.
- Worktree lifecycle uses per-worktree manifests, durable jobs receipts, and
  persisted snapshots rather than a common-dir manifest, live checkout diff, or
  historical Brain deletion.
- Owner-only worktree caches, recovery records, and local runtime parents are
  trusted OS-user state. Descriptor/no-follow checks, instance tokens, exact
  job claims, and advisory locks protect normal local operation and accidental
  replacement; they do not isolate against a hostile process with the same OS
  user identity that can rename trusted paths.

## Alternatives considered

- **Always reuse the platform Brain.** Deferred: lifecycle ownership, startup
  ordering, credentials, reset safety, and worktree isolation are not yet one
  accepted contract.
- **Live-switch MCP to platform Brain when `local up` appears.** Rejected: active
  jobs and reads could split `_doc` authority across two databases.
- **Require embeddings for all Brain and MCP startup.** Rejected: vector ranking
  is an optional capability, while storage, exact reads, jobs, and Code Map have
  independent value.
- **Store jobs and Code Map inside Brain SQLite.** Rejected: authoritative queue
  state, derived source cache, and Brain records require independent durability,
  transaction, schema, and reset boundaries.
- **Use unique Brain ports, SQLite paths, or runtime-base directories per
  worktree.** Rejected: the launcher-managed Brain is shared; worktree isolation
  belongs to their separate cache stores.
- **Use a common-dir-shared workspace manifest.** Rejected: canonical manifest
  identity belongs in each workspace cache and is not a retry journal.
- **Share jobs or Code Map across same-common-dir worktrees.** Rejected: queue
  leases and source snapshots belong to one resolved worktree even when the
  launcher-managed Brain can be shared.
- **Use live worktrees or physical `_doc` deletion for worktree diff/purge.**
  Rejected: historical comparison must be reproducible from persisted snapshots,
  while canonical Brain records are not disposable per-worktree cache state.

## Outside scope: borrowed platform Brain

Borrowing an already-running platform Brain is outside this contract. Any later
ADR change must define, at minimum:

- endpoint and process identity discovery;
- authentication and bounded `_doc` credentials;
- tenant and workspace isolation;
- ownership of start, stop, restart, and reset operations;
- compatibility and capability admission;
- behavior when `local up` starts or stops during MCP sessions;
- explicit reconnect/handover and `_doc` reindex semantics;
- prohibition on deleting or treating shared platform Brain state as disposable.

Until that change is accepted, the launcher-managed MCP Brain remains canonical.
