# Forge `_doc` / local MCP (ContextUnity)

**Leading word:** bounded refresh.

Use when changing or operating Forge documentation MCP/CLI paths. Queues:
[concurrency-and-queues.md](concurrency-and-queues.md). Search/read policy:
[evidence-routing.md](evidence-routing.md).

## Rules

1. `search_docs` first; require non-zero score and `index_status=ready`.
2. `get_doc` uses repository-relative `source_path` (`docs/...`), not workspace
   `contextunity/docs/...` enqueue paths.
3. Enqueue smallest changed roots; do not poll every job — inspect on error/stall.
4. One supervised consumer (`contextunity local mcp`); no competing workers.
5. Planner paths are rejected by Forge; Planner corpus is MemPalace-only.

## Done

Docs queryable when claimed; refresh accepted; no unsupervised dual consumers.
