# Concurrency And Indexing Queues

## MCP Runtime

ContextUnity MCP sessions borrow one managed Brain per endpoint. Cold start is
cross-process locked; the managed manifest records process identity, runtime
fingerprint, and borrower leases. Only the final borrower stops Brain, and an
unmanaged reachable endpoint is rejected without killing it.

Forge MCP exposes only `_doc` operations. Documentation mutations enter its
single durable SQLite WAL queue and return a pollable job. MCP and CLI producers
enqueue into the same queue; discovery, hashing, and Brain writes occur only in
the consumer. One workspace lock permits one consumer, with takeover recovery
after the owner exits.

Use `contextunity-forge docs refresh|delete|rename|status` for documentation
jobs. Run `contextunity-forge docs worker --once` only without a supervised MCP
worker. Revisions coalesce by source path and SHA-256, deletions win equal
generations, and a running revision has at most one successor.

## Durable Queue Rules

1. Key work by normalized workspace-relative path and revision.
2. Attach identical key/revision requests to existing work; queue one successor
   for a newer running revision.
3. Fence consumer leases and recover interrupted state before successor work.
4. Report queued, running, succeeded, failed, and superseded without payloads
   or secrets.
