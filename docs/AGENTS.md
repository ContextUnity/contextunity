# ContextUnity Documentation and Forge MCP

Use [`forge-mcp-development`](../.agents/skills/forge-mcp-development/SKILL.md)
for Forge MCP runtime, `_doc`, queue, CLI, and staleness work.

## Transport

| Runtime | Tools |
|---|---|
| STDIO: `contextunity local mcp` | All tools below |
| HTTP: `contextunity local mcp --http` | `_doc` and queue tools only |

## Forge MCP tools

| Tool | Transport | Use |
|---|---|---|
| `search_docs` | STDIO, HTTP | Semantic `_doc` search: `query`, optional exact component `service` (`brain`, `forge`, `router`, `worker`, etc.), `doc_type`, `limit` |
| `get_doc` | STDIO, HTTP | Read indexed chunks by `source_path` |
| `enqueue_doc_refresh` | STDIO, HTTP | Queue changed/added Markdown paths; optional service, deleted paths, force |
| `enqueue_doc_delete` | STDIO, HTTP | Queue exact deleted source paths |
| `enqueue_doc_rename` | STDIO, HTTP | Queue one old source path and one replacement path |
| `get_doc_job_status` | STDIO, HTTP | Inspect one job after error or suspected stall |
| `code_map_build` | STDIO | Queue durable local source-graph refresh |
| `code_map_query` | STDIO | Query local source graph |
| `ast_grep_search` | STDIO | Run bounded structural source search |
| `session_checkpoint` | STDIO | Refresh changed Code Map and documentation once per Git changed set |

`list_docs`, full-corpus stats, source discovery, lint, and tests are not Forge
MCP tools.

## Read documentation

1. Call `search_docs` with a bounded query. Omit `service` for cross-component discovery; when supplied, it is an exact component identity such as `brain` or `forge`, not a source category such as `contextunity.api`.
2. Require `score > 0` and `index_status=ready` before relying on a hit. Indexed metadata keeps the source category separately as `source_group` (`contextunity.api`, `contextunity.docs`, or `contextunity.workspace`).
3. Call `get_doc(source_path)` for the selected document.
4. Verify implementation claims in live source, contracts, and tests.
5. On a Forge import error for a live symbol: restart `contextunity local mcp`
   once, then repeat step 1. Do not treat it as missing documentation.

## Update documentation index

After documentation edits settle:

1. Added/changed Markdown: `enqueue_doc_refresh(paths=[...])` with the
   smallest affected paths under `FORGE_WORKSPACE_ROOT`.
2. Deleted Markdown: `enqueue_doc_delete(source_paths=[...])`.
3. Renamed Markdown: `enqueue_doc_rename(from_source_path, replacement_path)`.
4. Accepted enqueue: continue work. Do not poll routinely.
5. Error/stall: `get_doc_job_status(job_id)`.
6. No MCP supervisor: `contextunity-forge jobs worker --once`.
7. Verify refresh with a representative `search_docs` hit: `score > 0`,
   `index_status=ready`.

Use `force=true` only after an accepted normal refresh remains stale, or for an
intentional old-index embedding backfill. Use
`contextunity-forge docs sources|refresh|status|staleness|stats` for source
discovery and diagnostics; use `contextunity-forge jobs worker` for maintenance
execution.
