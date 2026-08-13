---
name: contextunity-code-map
description: Navigate the current ContextUnity checkout through Forge's trusted local Code Map. Use for bounded RPC/module/config/permission/test orientation and impact; use ast_grep_search for exact syntax and Forge _doc for semantic documentation.
---

# ContextUnity Code Map

Use **Code Map** for source orientation, never as architecture authority. Every
result is a bounded source pointer that must be checked in the live checkout.
This is the sole ContextUnity ownership and dependency-impact surface; do not
chain a second impact engine before or after Code Map.

## Quick path

| Need | Tool |
|---|---|
| Runtime caller, handler, config, permission, tests | `code_map_query(operation="slice", selector=...)` |
| One exact ownership/boundary overview | `code_map_query(operation="explain", selector=..., profile=...)` |
| Current Git changed-set blast radius | `code_map_query(operation="diff-impact", profile="release")` |
| Blast radius / reverse dependencies | `code_map_query(operation="impact", selector=..., depth=..., view="summary", profile="runtime")` |
| Relationship or ranked route between known symbols | `code_map_query(operation="neighbors" | "path", ..., profile=...)` |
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

## Tool-call guards

- `code_map_query` is the registered tool; use `operation="explain"` for one
  ownership/boundary overview. Do not invent or substitute a `describe` call.
- Pass `with_rationale` only when `operation="query"`; omit it for `impact`,
  `explain`, `slice`, `neighbors`, `path`, `doctor`, and `diff-impact`.
- `ast_grep_search` accepts only canonical checkout paths below `packages/`,
  `services/`, or `extensions/`. Do not pass `worktrees/`, absolute paths, or
  `planner/`; those are outside the trusted source server. Use live file reads
  for an isolated worktree and treat canonical AST results as unavailable when
  the indexed checkout differs from that worktree.
- Before an AST call, validate the pattern against the target language and use a
  repository-relative path such as `services/forge`, not a worktree prefix.

## Bounded query examples

```text
code_map_query(operation="slice", selector="rpc:LogTrace")
code_map_query(operation="explain", selector="function:validate_token_for_write", profile="security")
code_map_query(operation="diff-impact", depth=2, profile="release")
code_map_query(operation="impact", selector="function:validate_token_for_write", depth=3, view="summary", profile="security", limit=80)
code_map_query(operation="path", selector="function:log_trace", selector_to="handler:LogTrace", profile="contract")
code_map_query(operation="doctor")
```

`explain` composes the existing `impact`, `neighbors`, and `slice` primitives and adds
exact indexed ownership/boundary evidence; it does not infer missing owners. `diff-impact`
reuses the checkpoint Git changed-set collector and file-selector impact projection. `path`
uses the same profiles to rank equal-depth exact graph routes. None of these operations uses
heuristics, and every response says so explicitly.

Selectors use `kind:value`: `rpc`, `handler`, `function`, `test`, `module`,
`component`, `config`, `permission`, `entrypoint`, `service`, `message`,
`declaration`, and `file`. Impact profiles are `runtime` (default), `contract`,
`security`, `config`, `tests`, and `release`; they preserve the same bounded
reverse traversal while adding deterministic risk reasons, source evidence,
and recommended verification gates.

Read responses expose `status`, `index_state`, and `result_available`.
`refresh="never"` returns the best available stale graph evidence; a missing or
invalid index returns a typed diagnostic instead of blocking the read.
`refresh="auto"` is the default and adds a `status="pending"` durable job
receipt while returning stale evidence when available. `refresh="force"` also
returns a pending receipt. Refresh enqueue rejection is a bounded
`refresh_warning_code`, not a read failure. Use `code_map_build` when a caller
needs a fail-closed write operation.

## Evidence and handoff

Inspect returned `path`, `line`, and confidence before claiming behavior.
`exact`/`high` are evidence strengths, not authority; missing or `unwired`
evidence is not proof of absence.

Before the first non-trivial production, test, proto, configuration, or manifest
edit, follow [the pre-code evidence gate](references/pre-code-evidence.md).
Record its bounded evidence in the selected Planner task or execution plan.

After code and documentation stabilize, call `session_checkpoint` once with the
exact caller-owned changed set. It refreshes Code Map once when indexed source
changed and queues `_doc` metadata only. Accepted jobs are fire-and-forget;
delete/rename cleanup is handled by the durable queue and its single worker.

Read [references/evidence-model.md](references/evidence-model.md) only for edge
semantics, confidence limits, or dynamic-dispatch caveats.
