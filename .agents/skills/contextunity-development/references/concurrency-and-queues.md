# MCP concurrency and indexing queues

## Shared runtime invariants

- ContextUnity MCP sessions borrow one managed Brain per configured endpoint.
  Cold start is cross-process locked; the managed manifest records PID identity,
  runtime fingerprint, and live borrower leases. Only the final borrower stops
  Brain. An unmanaged reachable endpoint is rejected without killing it.
- Forge MCP exposes only `_doc` tools: `search_docs`, `get_doc`,
  `enqueue_doc_refresh`, `enqueue_doc_delete`, `enqueue_doc_rename`, and
  `get_doc_job_status`.
- MemPalace MCP sessions read independently. Mutations enter the single durable
  per-palace daemon queue; mine/sync return a pollable job immediately.
- MCP servers are optional (`required=false`), so an unavailable retrieval
  surface does not disable unrelated skills or tools.

## Forge operations

Enqueue through MCP or CLI:

```bash
contextunity-forge docs refresh --path contextunity/docs
contextunity-forge docs delete --source-path docs/obsolete.md
contextunity-forge docs rename --from-source-path docs/obsolete.md --path contextunity/docs/replacement.md
contextunity-forge docs status JOB_ID
```

`contextunity local mcp` supervises one separate workspace-scoped Forge queue
consumer. All MCP sessions and CLI producers enqueue into the same SQLite WAL
queue; they never discover files or write Brain on the request path. A
workspace process lock ensures that concurrent MCP supervisors cannot start a
second active consumer. Their worker subprocesses wait on the lock and one
automatically takes over when the current owner exits.

For standalone diagnosis when `contextunity local mcp` is not running, process
queued work with the same lock-aware worker:

```bash
contextunity-forge docs worker --once
```

Discovery, file hashing, and Brain writes run only in that consumer. Exact
`(source_path, sha256)` upserts and source-generation tombstones coalesce; a
changed revision becomes one successor, and revisions run in queue order. Deterministic cell IDs and content
hashes make restart retries idempotent. A pending revision always replays its
complete current chunk set; the durable queue, not the presence of one Brain
chunk, is the completion authority. On supervisor restart or takeover, the new
owner recovers interrupted queue state before accepting the successor. Run
`worker --once` only when no supervised MCP worker is active.

## MemPalace operations

`mempalace_mine` and `mempalace_sync` enqueue work and return immediately.
Accepted work is fire-and-forget. Use argument-free `mempalace_get_jobs` only
after an enqueue error or suspected stall, then inspect a specific job only when
needed. Queue diagnostics never expose the verbatim queued payload.

File ingress uses a canonical project identity plus normalized relative path.
Queued generations coalesce, delete wins an equal-generation tie, and a running
generation may have one successor. The worker computes SHA-256 and rejects a
source whose version changed after enqueue. Daemon leases are heartbeat-driven
and fenced.

## Durable single-consumer file model

For future queue extensions, preserve these fields:

1. `file_key = workspace_id + normalized_relative_path`.
2. `revision` is SHA-256 for content or a tombstone for deletion.
3. Same key+revision attaches the requester to existing work; a newer queued
   revision becomes the one successor of running work.
4. A workspace process lock admits exactly one queue consumer.
5. Chunk identity is stable within a file; unchanged chunk hashes are skipped
   and removed chunks become tombstones.
6. Status reports queued/running/succeeded/failed/superseded plus dedupe counts,
   without source contents or secrets.
