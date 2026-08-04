# Evidence freshness and disagreement recovery

Load only when Forge `_doc`, Planner MemPalace, Code Map, or live source actually
disagree. This is not part of an ordinary successful design/contract pass read.

1. Stop the affected code change. Classify the disagreement without choosing a
   stale secondary source over live code, accepted ADRs, or Planner authority.
2. Rebuild or re-query the relevant Code Map selector and inspect its live source
   pointers. An index miss is missing evidence, not proof of absence.
3. If Forge reports an import error for a live symbol, restart the client-managed
   `contextunity local mcp` once and repeat the bounded documentation health
   query. Do not first reinterpret it as missing documentation.
4. Reinject only the smallest affected documentation paths through
   `enqueue_doc_refresh`. Changed revisions normally enqueue without `force`;
   use `force=true` only when the current revision remains stale after the first
   accepted refresh.
5. If a specific job must be inspected, confirm supervisor absence before any
   lock-aware one-shot worker. Load
   [concurrency-and-queues.md](concurrency-and-queues.md) before that operation.
6. For changed Planner documents, queue Planner-only `mempalace_sync` after the
   documents stabilize. Never mine or sync ContextUnity source into MemPalace.
7. Resume only when Forge returns the refreshed source with non-zero score and
   `index_status=ready`, Code Map points to current source, and the task records
   the resolution.
