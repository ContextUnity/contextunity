# Forge Workspace Queue

## Goal

Let up to five agents use Forge concurrently without making the same workspace
fight over Git, SQLite, filesystem scans, or subprocesses.

The simple rule:

> One expensive local evidence tool executes per workspace. Concurrent calls
> wait in a cross-process FIFO queue. Different workspaces execute independently.

No compatibility mode, migration schema, broker, cache, configurable workspace
limit, or new executor.

## Decisions

- Fixed workspace execution limit: one.
- Kilo MCP wait budget: 180 seconds.
- Tool execution deadline after dequeue remains 30 seconds.
- Queue waiting does not consume the 30-second execution deadline.
- All agents disconnect before cutover and reconnect afterward.
- One canonical admission layout is created after old disposable admission state
  is removed. No old-layout reader or dual behavior remains.
- A genuine execution timeout is retryable and tells the agent to repeat the
  search.

## Tool Classes

Keep only four classes.

### Workspace FIFO

These tools share one FIFO and one execution slot for the current workspace:

- `code_map_query`
- `code_map_explain`
- `code_map_inspect`
- `code_map_impact`
- `code_map_overview`
- `code_map_analyze`
- `code_map_prove_removal`
- `ast_grep_search`
- `session_checkpoint`
- `worktree`

They all use Git, SQLite, source scans, snapshots, or subprocesses. Serializing
them removes the confirmed same-workspace contention without tool-specific
queues.

### Fast

These keep existing fail-fast global capacity and do not enter the workspace
queue:

- `code_map_build`
- `get_workspace_job_status`
- `subscribe_workspace_job`
- `acknowledge_workspace_job_events`
- `enqueue_doc_refresh`
- `enqueue_doc_delete`
- `enqueue_doc_rename`
- `get_doc_job_status`

They perform bounded status or durable enqueue work and must not run a worker or
source build on the request path.

### Brain

- `search_docs`
- `get_doc`
- `traverse_cell_graph`

These do not contend for local workspace evidence resources. Keep them outside
the workspace queue. Wrap each complete Brain interaction in one Forge-owned
`asyncio.timeout` shorter than 30 seconds. Timeout closes the client and returns
a typed retryable dependency error. Do not change Core `BrainClient` APIs.

### Long Poll

- `read_workspace_job_events`

Keep the existing dedicated long-poll capacity and `wait_ms <= 30000`.

A registry test must prove every registered Forge MCP tool belongs to exactly
one class.

## Queue Design

Reuse the existing Linux `fcntl` ticket implementation. Generalize its snapshot
names to workspace-evidence names; do not create a second queue framework.

```text
tool call
  -> resolve launcher-owned LocalWorkspace
  -> enqueue workspace FIFO ticket
  -> acquire workspace execution lock as FIFO head
  -> wait for existing global and, when applicable, HEAVY capacity slots
  -> remove ticket
  -> create QueryRequest and 30s execution deadline
  -> execute and finish cleanup
  -> release global slot and workspace lock
```

Canonical files under owner-only `mcp-admission/`:

- existing global/heavy/long-poll slot files;
- `workspace-{workspace_id}.queue.lock`;
- `workspace-{workspace_id}.execute.lock`;
- `workspace-{workspace_id}.ticket-{sequence}-{pid}-{start}-{token}`;
- one exact current capacity profile.

`workspace_id` is already a bounded non-secret identity tied to the worktree and
Git common-directory generation. Do not hash it again and do not derive identity
from tool arguments.

### Ordering

- Workspace FIFO first, global capacity second.
- A queued call consumes no global slot and starts no worker.
- The workspace head retains its execution lock while waiting for required
  global/HEAVY capacity. Failed partial capacity acquisition releases only the
  partial capacity descriptors and retries without losing FIFO position.
- Other workspaces may acquire their own execution locks and global slots.
- Fast/Brain/long-poll tools keep current global resource limits.

### Cancellation

- Queued cancellation removes only that ticket and starts no handler.
- Active cancellation waits for the owned thread, SQLite transaction,
  subprocess, pipe readers, or Brain client cleanup before releasing capacity.
- Dead-process tickets are reaped using the existing PID/start-time identity.
- Kernel process death releases `fcntl` locks.

## Timeout Errors

Keep the 30-second execution bound. Change the public timeout projection to:

```json
{
  "error_code": "FORGE_LOCAL_EVIDENCE_QUERY_TIMEOUT",
  "message": "Forge could not complete this search within its execution budget",
  "retryable": true,
  "remedy": "Repeat the search. Concurrent workspace searches are queued and the next attempt receives a fresh execution budget."
}
```

Use the same remedy for Code Map, AST, removal proof, checkpoint, and worktree
execution timeouts. Brain dependency timeout uses its own code but the same
action: repeat the search.

Do not report a timeout for queue waiting unless the 180-second MCP host budget
expires. Supported proof load is five simultaneous workspace calls, each with a
maximum 30-second execution budget, leaving transport margin.

## Canonical Cutover

No compatibility code.

1. Stop every Forge MCP process sharing the configured runtime directory.
2. Prove managed, borrower, and linked process identities are dead.
3. Through one admission-reset owner, descriptor-admit and delete only the
   disposable `mcp-admission/` directory.
4. Preserve Brain, job-store, Code Map, receipts, and documentation state.
5. Start Forge with the one canonical layout.
6. Change `.kilo/kilo.json` MCP timeout from `60000` to `180000`.
7. Reconnect every agent.

The reset owner reuses existing path/symlink/dead-process/fsync protections. It
does not live in request handlers and does not accept an old layout afterward.

## Implementation Steps

1. Freeze current dirty changes in admission, AST, Code Map, and reset files as
   retained/unrelated/replaced. Do not overwrite concurrent work.
2. Replace `SNAPSHOT_QUERY_TOOLS` with one closed `WORKSPACE_FIFO_TOOLS` set.
3. Generalize existing ticket helpers to accept `workspace_id` and canonical
   workspace filenames.
4. Resolve and cache `LocalWorkspace.workspace_id` only for local stdio
   workspace tools. Keep remote HTTP admission separate and workspace-free.
5. Acquire workspace FIFO/lock before existing global/class capacity; make
   STANDARD and HEAVY workspace heads wait rather than return capacity errors.
6. Create `QueryRequest` only after both admissions.
7. Keep existing worker/subprocess/SQLite cancellation cleanup.
8. Add the Forge Brain timeout wrapper to the three Brain tools.
9. Update timeout error message/remedy.
10. Add admission-only reset and the one-time disconnect/reset/reconnect path.
11. Set Kilo MCP wait budget to 180 seconds.

## Tool Fixes And Optimizations

Implement these only after the shared workspace queue is green. Keep each fix in
the existing tool owner; do not add another scheduler or compatibility layer.

### Code Map

1. Preserve and prove the existing `refresh="never"` fast path: read the
   immutable SQLite generation without full-worktree fingerprinting and return
   `evidence_currentness="unchecked_source"`.
2. Preserve digest-safe inspect: attach live source only when descriptor-stable
   SHA-256 equals the indexed file digest; otherwise return `source=null` and a
   stale source status.
3. Profile serial `refresh="auto"` by stage: source revision, receipt, SQLite,
   and projection. If `worktree_fingerprint` remains the dominant cost, reduce
   its current four Git subprocesses to the smallest semantically equivalent
   fixed-argv capture (HEAD plus one bounded porcelain changed-set command).
   Preserve tracked, untracked, ignored, deleted, renamed, pathspec, UTF-8, byte,
   file-count, symlink, and dirty-content hashing behavior. No timestamp cache.
4. `doctor` must report exact `changed_since_index`, not only current Git dirty
   paths. Persist indexed HEAD and indexed dirty source paths during publication;
   compare the union of indexed dirty, current dirty, and indexed-HEAD-to-current-
   HEAD paths against indexed digests. Support bounded `path_prefix`, pagination,
   and a cursor bound to index and comparison fingerprints. Missing required
   metadata returns `unavailable`, never an empty proof.

### AST

1. Preserve and test optional default roots: absent `packages`, `services`, or
   `extensions` are skipped; explicit invalid paths fail closed.
2. Preserve and test streaming early stop: terminate and reap after
   `limit + 1` complete JSON records, retain single-record/output-byte bounds,
   and join reader threads before release.
3. Measure default-root inventory and snapshot time separately from subprocess
   time. If broad search still exceeds the execution budget, process the
   deterministic source inventory in bounded snapshot batches and stop globally
   at `limit + 1`; do not snapshot the complete repository before returning a
   small result and do not search live mutable files directly.

### Worktree, Removal Proof, And Checkpoint

1. Thread the existing execution deadline check through worktree discovery,
   manifest/cache scans, snapshot diff, removal-proof inventory/read/parser/Git
   loops, checkpoint changed-set collection, and workspace-lock polling.
2. Optimize `worktree(list)` to perform one bounded discovery generation and one
   projection. Do not run Code Map source-currentness verification while merely
   listing worktree manifests.
3. Keep purge fences until terminal cleanup. Timeout or cancellation cannot
   convert an active purge into early lease release.
4. Keep `code_map_build`, checkpoint refresh, and documentation refresh as
   durable enqueue operations; no worker/build moves onto the MCP request path.

### Brain And Job Tools

1. Use the single Forge-owned Brain timeout wrapper already specified; close the
   client on timeout/cancellation and keep Core SDK unchanged.
2. Ensure status/enqueue/job-event repository calls use bounded SQLite busy
   handling and cancellation joins the active offloaded transaction.
3. Keep long-poll reads at `wait_ms <= 30000` and retain capacity through the
   final cursor read.

## Validation

Use deterministic barriers and overlap counters, not timing alone.

1. Five same-workspace tools invoked together execute FIFO with overlap exactly
   one and all finish before the 180-second host budget.
2. Two different workspaces execute simultaneously when global capacity exists.
3. Mixed Code Map, AST, worktree, removal-proof, and checkpoint calls use the
   same workspace queue.
4. Queued cancellation invokes no handler/Git/SQLite/subprocess.
5. Active cancellation releases the next ticket only after cleanup.
6. Owner death releases the lock and reaps its ticket.
7. Fast tools remain callable while workspace evidence is queued, subject only
   to existing global capacity.
8. Blocked Brain unary/stream calls close the client and return typed retryable
   timeout before 30 seconds.
9. Long-poll behavior remains bounded and cancellation-safe.
10. Registry conformance covers all 22 tools exactly once.
11. Canonical reset refuses live processes and deletes only admission state.
12. Fresh post-reset stdio session lists all tools and completes one call from
    each class.
13. `refresh="never"` tests fail if any full-worktree fingerprint runs.
14. Inspect digest mismatch returns no source bytes.
15. Doctor covers added, modified, deleted, renamed, reverted-after-index,
    truncated, unavailable, and cursor-drift cases.
16. AST broad search with `limit=1` stops at two records and leaves no process,
    reader thread, or snapshot; batched mode is required only if the measured
    pre-subprocess phase exceeds its budget.
17. Worktree/removal/checkpoint timeout tests prove cooperative stop and cleanup,
    not only an outer coroutine timeout.

Run narrow tests first:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <target> -q --tb=line
```

Then run Ruff, BasedPyright 0/0, architecture conformance, `git diff --check`,
and independent reviews for queue/cancellation and reset containment.

## Out Of Scope

- configurable workspace concurrency;
- Unix-socket broker;
- custom thread pool;
- verification cache or source timestamp cache;
- changing Core SDK timeout signatures;
- raising the 30-second execution deadline;
- job-store WAL/fence redesign.
