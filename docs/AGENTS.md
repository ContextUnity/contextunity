# ContextUnity Documentation and Forge MCP

Use [`forge-mcp-development`](../.agents/skills/forge-mcp-development/SKILL.md)
for Forge MCP runtime, `_doc`, queue, CLI, and staleness work.

## Transport

| Runtime | Tools |
|---|---|
| STDIO: `contextunity local mcp` | Documentation reads/queue metadata, CellEdge traversal, Code Map, structural search, removal proof, and workspace maintenance tools |
| HTTP: `contextunity local mcp --http` | Documentation queue metadata and CellEdge traversal only; every call requires `CU_FORGE_MCP_BEARER` |

## Forge MCP tools

| Tool | Transport | Use |
|---|---|---|
| `search_docs` | STDIO | Semantic search over current canonical source-document records for this exact worktree |
| `get_doc` | STDIO | Read one exact current source revision by workspace-relative path with bounded record pagination |
| `enqueue_doc_refresh` | STDIO, HTTP | Queue changed/added supported document-source paths; optional service, deleted paths, force |
| `enqueue_doc_delete` | STDIO, HTTP | Queue exact deleted supported source paths |
| `enqueue_doc_rename` | STDIO, HTTP | Queue one old supported source path and one replacement path |
| `get_doc_job_status` | STDIO, HTTP | Inspect one job after error or suspected stall |
| `traverse_cell_graph` | STDIO, HTTP | Traverse authorized CellEdge topology without Cell content |
| `code_map_build` | STDIO | Queue durable local source-graph refresh |
| `code_map_query` | STDIO | Query local source graph |
| `code_map_inspect` | STDIO | Read digest-verified source plus compact direct/indirect graph and test evidence |
| `code_map_explain` / `code_map_impact` | STDIO | Read bounded ownership/boundary and reverse-impact projections |
| `code_map_overview` | STDIO | Summarize topology, exact/high boundaries, hotspots, direct-test coverage, and import cycles |
| `code_map_analyze` | STDIO | Run sandboxed bounded read-only `SELECT/WITH` against allowlisted Code Map tables |
| `code_map_prove_removal` | STDIO | Evaluate bounded static graph/source/Git replacement evidence |
| `ast_grep_search` | STDIO | Run raw or `call`/`function`/`class` structural search enriched with enclosing Code Map symbols |
| `session_checkpoint` | STDIO | Refresh changed Code Map and documentation once per Git changed set |
| `get_workspace_job_status` | STDIO | Inspect one durable workspace-maintenance job |
| `subscribe_workspace_job` / `read_workspace_job_events` / `acknowledge_workspace_job_events` | STDIO | Consume bounded resumable workspace-job events |
| `worktree` | STDIO | List or initialize same-common-dir worktree manifests, compare two persisted Code Map snapshots, or purge one admitted orphan worktree cache. This stdio-only tool never mutates Git or refreshes a Code Map. |

`list_docs`, full-corpus stats, source discovery, lint, and tests are not Forge
MCP tools.

## Read documentation

1. Call `search_docs(query, limit)` with a bounded query.
2. Inspect `ranking_mode`: semantic results require `score > 0`; lexical
   degraded results require a typed `degraded_reason`. Each hit names its exact
   `source_path`, `record_key`, and current `revision_id`.
3. Call `get_doc(source_path, offset, limit)` for current-revision records. Follow `next_offset` only while `truncated=true`.
4. Verify implementation claims in live source, contracts, and tests.
5. On a Forge import error for a live symbol: restart `contextunity local mcp`
   once, then repeat step 1. Do not treat it as missing documentation.

## Update documentation index

After documentation edits settle:

1. Added/changed supported document sources: `enqueue_doc_refresh(paths=[...])` with the
   smallest affected paths under the launcher-validated, server-owned workspace.
2. Deleted supported document sources: `enqueue_doc_delete(source_paths=[...])`.
3. Renamed supported document sources: `enqueue_doc_rename(from_source_path, replacement_path)`.
4. Accepted enqueue: continue work. Do not poll routinely.
5. Error/stall: `get_doc_job_status(job_id)`.
6. No MCP supervisor: `contextunity-forge jobs worker --once`.
7. Verify refresh with a representative `search_docs` hit whose `revision_id`
   matches the new current source revision. Require `score > 0` in semantic mode
   or a typed `degraded_reason` in lexical mode.

Use `force=true` only after an accepted normal refresh remains stale, or for an
intentional old-index embedding backfill. Use
`contextunity-forge docs refresh|delete|rename|status` for documentation queue
maintenance; use `contextunity-forge jobs worker --once` only when no MCP
supervisor owns the worker.

Forge admission accepts `DOCUMENT_SOURCE_EXTENSIONS`: `.md`, `.py`, `.proto`,
`.yaml`, and `.yml`, as defined in
`services/forge/src/contextunity/forge/documentation/sources.py`. CU-487's
canonical source-lifecycle owner is Brain's `SourceLifecycleUseCase` in
`services/brain/src/contextunity/brain/source_lifecycle/__init__.py`.
