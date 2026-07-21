---
name: contextunity-code-map
description: Navigate the current ContextUnity checkout through Forge's trusted local Code Map. Use for bounded RPC/module/config/permission/test orientation and impact; use ast_grep_search for exact syntax and Forge _doc for semantic documentation.
---

# ContextUnity Code Map

Use **Code Map** for source orientation, never as architecture authority. Every
result is a bounded source pointer that must be checked in the live checkout.

## Quick path

| Need | Tool |
|---|---|
| Runtime caller, handler, config, permission, tests | `code_map_query(operation="slice", selector=...)` |
| Blast radius / reverse dependencies | `code_map_query(operation="impact", selector=..., depth=..., view="summary")` |
| Relationship or route between known symbols | `code_map_query(operation="neighbors" | "path", ...)` |
| Exact AST shape | `ast_grep_search(...)` |
| Semantic docs / runbook / current product meaning | Forge `search_docs` then `get_doc` |
| End of a stable code-and-docs session | `session_checkpoint(expected_paths=[...])` once |

Start the trusted stdio MCP server from `contextunity/`:

```bash
contextunity local mcp
```

## Local-only contract

```text
code_map_build(force=false|true)
code_map_query(operation, selector?, selector_to?, depth?, limit?, ...)
ast_grep_search(pattern, language, paths?, limit?, timeout_seconds?)
session_checkpoint(expected_paths?, refresh_code_map?, refresh_docs?, ...)
```

These checkout tools exist **only** on the launcher-owned stdio server. They use
a disposable XDG `code-map.sqlite` cache, fixed-argv Git/ast-grep commands and a
canonical worktree. HTTP/SSE never discovers or dispatches them. They never
stage, commit, rewrite sources or run a documentation worker.

## Bounded query examples

```text
code_map_query(operation="slice", selector="rpc:LogTrace")
code_map_query(operation="impact", selector="function:validate_token_for_write", depth=3, view="summary", limit=80)
code_map_query(operation="path", selector="function:log_trace", selector_to="handler:LogTrace")
code_map_query(operation="doctor")
```

Selectors use `kind:value`: `rpc`, `handler`, `function`, `test`, `module`,
`component`, `config`, `permission`, `entrypoint`, `service`, `message`,
`declaration`, and `file`. `refresh="auto"` is the default; `refresh="never"`
rejects a missing/stale map instead of silently rebuilding.

## Evidence and handoff

Inspect returned `path`, `line`, and confidence before claiming behavior.
`exact`/`high` are evidence strengths, not authority; missing or `unwired`
evidence is not proof of absence.

After code and documentation stabilize, call `session_checkpoint` once with the
exact caller-owned changed set. It refreshes Code Map once when indexed source
changed and queues `_doc` metadata only. Accepted jobs are fire-and-forget;
delete/rename cleanup is handled by the durable queue and its single worker.

Read [references/evidence-model.md](references/evidence-model.md) only for edge
semantics, confidence limits, or dynamic-dispatch caveats.
