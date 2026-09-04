# Forge Multi-Agent Concurrency Reliability

## Status And Authority

- `status`: implementation-ready candidate
- `owner_repository`: ContextUnity
- `execution`: one direct builder per owner cluster; independent read-only review
- `commits`: not authorized by this plan
- `ACDD`: used only as a completeness template; no ACDD lifecycle is activated

User decisions:

1. Several Kilo agents may query Forge concurrently in one worktree.
2. Forge, not callers, owns serialization, cancellation, and backpressure.
3. Raising global capacity or query timeout alone is not a repair.
4. Exactly one Code Map snapshot query may execute per workspace. This is a
   fixed protocol invariant, not a configurable setting.
5. `doctor` must show whether source paths changed relative to the indexed
   generation.
6. AST search must honor caller bounds during execution.

## Problem Statement

Fresh-MCP evidence established the same-workspace failure curve:

| Concurrent snapshot calls | Result |
| ---: | --- |
| 1 | approximately 6 seconds |
| 2 | approximately 17 seconds; success |
| 3 | 28.9-29.6 seconds |
| 4-5 | all timed out at approximately 30.3 seconds |

Current admission gives snapshot calls FIFO access to the generic global pool,
but up to the global limit may execute concurrently in one workspace. Each call
then performs Git/source verification, SQLite reads, and graph projection under
its own 30-second deadline. Parallel calls amplify shared I/O and expire
together.

Observed secondary failures:

- `FORGE_MCP_CAPACITY`, host `-32001`, and `Connection closed`;
- generic validation errors for invalid arguments;
- AST default-root failures when an optional root is absent;
- AST output overflow before a small caller `limit` is applied;
- stale responses that do not explain whether the requested path changed.

## Contract Claims

### C1 - Per-workspace execution admission

For Code Map snapshot tools, exactly one request per workspace crosses into the
handler at a time. Same-workspace followers wait in crash-safe FIFO order.
Different workspaces retain independent execution slots.

Covered tools:

- `code_map_query` including doctor, explain, impact, inspect, overview, and
  analyze operations;
- dedicated aliases for those operations.

`code_map_build` remains a durable enqueue operation, not a synchronous snapshot
query. `ast_grep_search` remains a heavy subprocess operation and does not hold
the Code Map execution slot for its full run.

### C2 - Deadline ownership

Queue waiting occurs before handler invocation, worker-thread creation, Git,
SQLite, and `QueryRequest` construction. The 30-second `QueryDeadline` measures
execution only. Cancellation while queued removes the request's ticket and
starts no handler.

### C3 - Lease lifetime

Workspace and global leases remain held until handler completion and actual
thread/process/connection cleanup. Normal return, typed error, unexpected error,
cancellation, disconnect, and process death cannot strand a live lock or allow
the next request to overlap unfinished work.

### C4 - Honest stale graph reads

`refresh="never"` reads the best available immutable generation without full
worktree verification. It still validates SQLite schema, inventory, and
generation and returns:

```json
{
  "status": "stale",
  "evidence_currentness": "unchecked_source"
}
```

For inspect, source bytes are returned only when descriptor-stable live-file
SHA-256 equals the indexed file digest. Mismatch returns no source and an
explicit source status. Graph relationships remain labelled stale.

### C5 - Changed-since-index doctor evidence

Doctor reports changes relative to the indexed generation, not only current Git
`HEAD`:

```json
{
  "changed_since_index": {
    "status": "available",
    "paths": ["services/router/example.py"],
    "total": 1,
    "truncated": false,
    "cursor": null
  }
}
```

Candidate paths are the union of:

```text
dirty source paths persisted with the indexed generation
UNION current dirty source paths
UNION tracked source paths changed between indexed HEAD and current HEAD
```

Candidates are compared with indexed file digests and classified as added,
modified, or deleted. A generation without indexed HEAD/dirty-path metadata
returns `unavailable` until rebuilt.

Doctor supports `path_prefix`, `limit`, and an opaque cursor bound to both index
fingerprint and comparison-set fingerprint. A changed worktree invalidates the
cursor. Truncated/unavailable results never prove that an omitted path is
unchanged.

### C6 - Bounded AST execution

When `paths` is omitted, search only existing roots among `packages`, `services`,
and `extensions`. Explicit unsafe or nonexistent paths still fail closed.

The subprocess stdout consumer stops and reaps `ast-grep` after `limit + 1`
complete JSON records. One oversized/malformed record still triggers the output
bound. Cancellation registration remains active until process and reader-thread
cleanup finishes.

## Inputs, Outputs, And Types

### Inputs

- launcher-owned `LocalWorkspace` identity;
- MCP tool name and validated arguments;
- refresh policy;
- Code Map immutable generation metadata;
- fixed-argv Git changed-path evidence;
- bounded AST language/pattern/path/limit inputs.

### Outputs

- existing bounded Code Map result unions;
- optional `evidence_currentness="unchecked_source"` on stale results;
- typed `changed_since_index` doctor projection;
- existing AST result with exact `match_count` and `truncated`;
- typed, secret-free errors.

No public payload uses `Any`, caller-supplied workspace paths, raw lock names,
PIDs, rejected values, or exception text.

## Reads, Writes, And Resources

### Reads

- canonical launcher workspace identity;
- per-user MCP admission directory;
- Code Map SQLite generation through descriptor-bound read connection;
- indexed HEAD, dirty-source inventory, and indexed file digests;
- fixed-argv Git name/status output;
- allowlisted live source files through descriptor-safe reads.

### Writes

- workspace-namespaced FIFO ticket and lock files;
- capacity profile protocol marker;
- indexed HEAD and bounded dirty-source inventory during Code Map publication;
- no product/database-domain writes.

### Resources

- `fcntl` descriptors for queue, workspace slot, and global slot;
- async wait task;
- worker thread only after admission;
- SQLite read transaction;
- AST source snapshot, subprocess, stdout/stderr readers, and cancellation
  registration.

Every resource has one owner and one idempotent cleanup path.

## Admission Design

### Workspace key

Middleware runs before tool handlers and must not derive identity from tool
arguments. Server composition injects a key derived from the validated
launcher-owned workspace:

```text
domain-separated SHA-256(
  LocalWorkspace.workspace_id,
  canonical common-directory device/inode identity
)
```

Raw paths do not appear in filenames or responses.

### State machine

```text
NEW
 -> TICKETED
 -> WORKSPACE_ADMITTED
 -> GLOBAL_ADMITTED
 -> RUNNING
 -> CLEANING
 -> RELEASED
```

Cancellation may move any non-terminal state to cleanup. Cleanup releases only
states reached by that request.

### Lock order

```text
workspace FIFO/slot -> generic global slot
```

No path acquires these in reverse order. A request waiting for its workspace
turn consumes neither a global slot nor a query worker.

### FIFO and crash recovery

- ticket order uses a monotonic sequence under the workspace queue lock;
- dead tickets are identified by existing process-identity rules;
- process death releases `fcntl` leases through the kernel;
- a released slot does not permit overtaking an earlier live ticket;
- queued cancellation removes only its own ticket.

### Protocol migration

Do not add `code_map_limit` configuration. Increment the capacity protocol
marker because old servers do not acquire the workspace slot.

1. New server plus active old profile returns typed
   `FORGE_MCP_CAPACITY_PROFILE` with restart remedy.
2. Request handlers never rewrite profile metadata.
3. The local MCP supervisor may recreate the profile only after proving no live
   leases/process identities remain.
4. Old and new servers must never use separate namespaces for the same user and
   workspace; that would silently restore overlap.

## Failure Matrix

| Scenario | Required behavior |
| --- | --- |
| Same-workspace follower | Wait FIFO before execution deadline |
| Different workspace | Independent workspace slot; global limit still applies |
| Cancel queued follower | Remove ticket; no handler/thread/SQLite |
| Cancel active request | Finish cleanup before lease release |
| Typed handler failure | Preserve typed payload; next waiter proceeds |
| Unexpected handler failure | Secret-free generic payload; next waiter proceeds |
| Process death | Kernel releases slot; dead ticket reaped |
| Old capacity protocol | Fail closed with restart remedy |
| Missing/invalid graph DB | Typed unavailable/invalid; no stale evidence |
| Inspect digest mismatch | `source=null`; stale source status |
| Doctor legacy generation | `changed_since_index.status=unavailable` |
| Doctor cursor after change | Typed stale-cursor rejection |
| AST optional root absent | Search remaining existing roots |
| AST broad match | Stop at `limit + 1`; `truncated=true` |
| AST malformed large record | Typed output-bound failure |

The supported acceptance load is five simultaneous snapshot requests per
workspace. Unbounded success cannot be guaranteed. If host cancellation occurs
while queued, Forge must cleanly cancel without converting it into an execution
timeout or leaking work.

## Forbidden Effects

- no caller-side manual serialization requirement;
- no increase of global capacity or query deadline as the primary fix;
- no process-local lock as cross-process authority;
- no workspace key derived from request arguments;
- no global serialization across unrelated workspaces;
- no global slot held while waiting for workspace admission;
- no query worker or SQLite connection before admission;
- no early lease release while cleanup remains active;
- no silent old/new capacity profile coexistence;
- no stale source bytes after digest mismatch;
- no claim that Git `HEAD` changes equal changes since index;
- no inference from truncated doctor pages;
- no full AST stdout collection before applying `limit`;
- no broker, result cache, custom executor, or configurable Code Map concurrency
  in this repair.

## Scope

Primary production owners:

- `services/forge/src/contextunity/forge/mcp/capacity.py`
- `services/forge/src/contextunity/forge/mcp/admission_queue.py`
- `services/forge/src/contextunity/forge/mcp/server.py`
- `services/forge/src/contextunity/forge/lab/mcp/tools/workspace.py`
- `services/forge/src/contextunity/forge/workspace/code_map_request.py`
- `services/forge/src/contextunity/forge/workspace/code_map_query.py`
- `services/forge/src/contextunity/forge/workspace/code_map_query_execution.py`
- Code Map publication/contract owner for indexed HEAD and dirty paths
- `services/forge/src/contextunity/forge/workspace/code_map_inspection.py`
- `services/forge/src/contextunity/forge/workspace/ast_search.py`
- `services/forge/src/contextunity/forge/workspace/ast_process.py`

Tests are limited to corresponding Forge MCP capacity, Code Map currentness,
public MCP, AST service/process, spawned-process support, and architecture tests.
CLI changes are allowed only if required to perform safe protocol-profile
restart detection; no new user-facing capacity setting is added.

Current partial edits in these files are proposals, not authority. The builder
must reconcile them against this contract and preserve unrelated concurrent
work without destructive Git operations.

## Ordered Implementation

### Cluster 0 - Baseline and containment

1. Freeze scoped diff and classify each existing partial change as retained,
   replaced, or unrelated.
2. Capture raw serial and five-concurrent fresh-stdio results.
3. Capture AST broad-search and stale doctor baselines.
4. Record current capacity profile bytes/protocol and workspace identity source.

### Cluster 1 - Workspace admission

1. Add canonical workspace-key injection at server composition.
2. Namespace existing ticket queue by workspace key.
3. Add one fixed workspace execution lock.
4. Claim the generic global slot only after workspace admission.
5. Ensure middleware invokes the handler only after both leases exist.
6. Increment protocol profile and implement fail-closed restart behavior.
7. Add deterministic cross-process regressions before broader tests.

Cluster acceptance:

- five same-workspace requests enter handlers strictly one at a time and all
  return results;
- two different workspace handlers can overlap;
- queued cancellation starts no handler;
- failure/process death allows the next ticket to progress.

### Cluster 2 - Stale inspect and doctor evidence

1. Finalize graph-only `refresh="never"` path without full source fingerprint.
2. Apply descriptor/digest-safe source attachment to inspect.
3. Persist indexed HEAD and indexed dirty-source paths during publication.
4. Implement exact changed-since-index candidate union and digest comparison.
5. Add bounded `path_prefix`/cursor response through one doctor owner. A
   dedicated alias may forward to generic doctor, but cannot duplicate logic.

Cluster acceptance:

- stale query/inspect never invoke full-worktree fingerprint;
- changed, added, deleted, reverted-after-index, unchanged, truncated,
  unavailable, and cursor-drift cases pass.

### Cluster 3 - AST bounds

1. Skip absent optional default roots.
2. Stream stdout and terminate/reap after `limit + 1` records.
3. Preserve malformed-single-record overflow and cancellation cleanup.
4. Keep symbol enrichment stale and bounded.

Cluster acceptance:

- 10,000 matching calls with `limit=1` return one match and
  `truncated=true`, with no surviving process/thread/snapshot.

### Cluster 4 - Integration and handoff

1. Run combined fresh-stdio five-agent burst across inspect, impact, explain,
   overview, and doctor.
2. Run different-workspace concurrency proof.
3. Run independent reviews and close findings by owner cluster.
4. Collect context and create exact changed-set checkpoint.

## Proof Policy

Use deterministic state/barrier evidence, not timing-only assertions.

Required proofs:

1. Unit: ticket ordering, workspace namespace, lock order, protocol mismatch.
2. Spawned process: same-workspace serialization and different-workspace
   overlap using real `fcntl`.
3. Cancellation: queued handler/thread/SQLite never starts.
4. Failure: typed/unexpected/cancelled active call releases after cleanup.
5. Fresh stdio: five simultaneous same-workspace requests all return bounded
   responses without execution timeout, capacity error, host timeout, or
   connection closure.
6. Stale inspect: exact digest returns source; mismatch returns none.
7. Doctor: exact added/modified/deleted/reverted candidate matrix and cursor
   invalidation.
8. AST: broad output, optional roots, timeout, cancellation, malformed output,
   and process reaping.
9. Ruff, BasedPyright 0/0, architecture conformance, and `git diff --check`.
10. Three read-only reviews: admission/process safety; stale/doctor truthfulness;
    AST resource safety.

Repository test invocation:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <smallest-target> -q --tb=line
```

## Sensitivity And Mutation Matrix

Tests must fail if implementation is changed to:

- omit or globally key the workspace slot;
- start the query deadline before admission;
- acquire global before workspace;
- release before worker/process cleanup;
- retain or overtake a cancelled/live ticket;
- invoke a queued cancelled handler;
- accept the old protocol silently;
- fingerprint the full worktree for stale reads;
- return source after digest mismatch;
- omit indexed dirty paths from changed-since-index candidates;
- treat a truncated page as complete;
- require all AST default roots;
- collect complete AST stdout before truncation.

## Agent Orchestration

1. One builder owns Cluster 1. No parallel writer touches admission owners.
2. Freeze Cluster 1 and run two independent read-only reviews before proceeding.
3. Cluster 2 and Cluster 3 may use separate builders only when their exact write
   sets do not overlap. Shared Code Map request/execution or test-support files
   force serial execution.
4. Freeze the combined diff before final reviewers. Reviewers never edit.
5. A finding reopens its owner cluster; do not start another broad review while
   an incomplete-remediation finding remains unresolved.

## Deferred Work

Explicitly outside this plan:

- shared Unix-socket workspace broker;
- process-local or cross-process verification-result cache;
- custom Code Map thread executor;
- configurable Code Map concurrency;
- broad metrics/telemetry redesign.

These require measured evidence after fixed-slot admission is stable. They are
not prerequisites for eliminating the confirmed same-workspace herd.

## Completion And Handoff

Completion requires:

- all contract claims and mutation proofs green;
- five-request and different-workspace fresh-stdio receipts;
- no surviving ticket, lock, thread, process, SQLite connection, or snapshot;
- exact capacity protocol restart behavior;
- stale inspect and changed-since-index examples;
- AST broad-output receipt;
- static/architecture gates and three independent reviews;
- explicit remaining limits without claiming unbounded concurrency.

The handoff records exact changed paths, test commands/results, profile migration
behavior, review dispositions, and deferred-work evidence. It does not commit or
push without separate user authorization.
