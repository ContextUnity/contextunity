# Evidence routing

## Intent → tool

| Intent | Order |
|---|---|
| Task-scoped source orientation | `ctx_compose` → inspect selected live files |
| Ownership, boundaries, and file/module reverse impact | Code Map `explain` / profiled `impact` → inspect returned live files |
| Callers/callees of a symbol | Code Map `neighbors` / `explain` → ast-grep → inspect call sites |
| Dependency path between files/modules | Ranked Code Map `path` → inspect each hop |
| HTTP route inventory | `ctx_routes` → inspect route registration and handler |
| Platform docs | Forge `search_docs` → `get_doc` |
| Task / plan / phase / Linear | MemPalace `kg_query` → live Planner file |
| Exact identifier, term, path, error text, or residual | `ctx_grep` after graph/ast-grep |
| Control-flow / imports / decorators | **ast-grep** |

Use each surface for the evidence it owns:


- **Architecture index:** current module ownership, imports/calls, RPC slices,
  entrypoints, config/permission evidence, reverse impact, tests, and unwired
  contracts across `packages/`, `services/`, and `extensions/`. The graph also
  supports lifecycle, security-boundary, event/data-flow, migration, and
  regression-impact questions; it is not limited to launcher/config/caller
  slices. Treat every edge as a source pointer and inspect the referenced code.
- **Forge `_doc`:** current ContextUnity platform concepts, terminology,
  architecture docs, runbooks, and generated API reference. Planner paths are
  rejected. Start with bounded `search_docs`; use `get_doc` only for the
  selected Brain-backed source. Require a non-zero score and
  `index_status=ready` before relying on semantic results. Enqueue paths are
  workspace-relative (`contextunity/docs/...`); indexed `source_path` keys are
  repository-relative (`docs/...`). Pass the latter, preferably copied from a
  `search_docs` result or refresh status, to `get_doc`.
- **Planner MemPalace corpus:** semantic retrieval across live, backlog,
  completed, moved, and deleted plan/roadmap paths. Changed-set sync must reindex
  destinations and delete old sources atomically for renames. Verify current
  claims against the live Planner file; preserve non-file rationale separately.
- **MemPalace:** prior decisions, rejected alternatives, incidents,
  preferences, and cross-phase rationale. Query narrowly with
  `verify_authority=true`; reject stale/superseded hits and verify unverified
  hits against Planner/code. Never store graph nodes or routine progress.
- **ctx_compose:** select the smallest task-relevant source set before reading;
  use it for orientation, never as proof of a caller or invariant.
- **Code Map:** use `explain` for exact ownership and boundary evidence,
  profiled `impact` for bounded reverse dependencies and gates, `neighbors` for
  adjacent callers/callees, ranked `path` for a known seam, and `diff-impact`
  for the current Git changed set. Inspect every returned path that can execute,
  validate, persist, configure, or test the changed contract. Do not chain a
  second impact engine for ContextUnity.
- **ctx_routes:** inventory HTTP entrypoints for a changed handler, middleware,
  authorization, or request/response contract; inspect the registered route and
  production handler.
- **ast-grep:** exact structural verification after orientation: calls,
  decorators, imports, classes, and control-flow shapes. For relational rules,
  use `stopBy: end`.
- **ctx_grep:** literal identifiers, terminology, paths, configuration keys,
  exception text, residual checks, and a reported fallback when a higher-level
  surface is unavailable or stale.

## Structural versus literal search

Use ast-grep only when the query describes valid syntax, for example:

```python
await $CLIENT.$METHOD($$$ARGS)
raise $ERROR($$$ARGS)
class $NAME($BASE):
    $$$BODY
```

Use `ctx_grep` for exact identifiers, terminology, paths, configuration keys,
exception text, residual scans, and alternatives such as `foo|bar|baz`. If
ast-grep rejects a textual query or returns no structural match, do not retry
that term with invented AST syntax; route it to `ctx_grep`.

## MCP schema guard

For an unfamiliar MCP tool, or immediately after an MCP validation failure, run
`mcp describe` before calling or retrying it. Reuse the returned required
arguments and bounded defaults for the rest of the session. Do not guess
alternate parameter names.

## Mandatory pre-code evidence gate

Keep this gate bounded: issue one task-specific query per required surface,
request at most 20 results, and inspect only decisive source ranges. A miss may
widen one dimension (term, subtree, or file type) at a time with a recorded
reason. Do not read an entire large plan, reference, or source file when a
section or line range proves the claim, and do not use workspace-wide grep as a
fallback.

Before the **first code, test, proto, config, or manifest edit** of every
non-trivial ContextUnity implementation task (cross-module behavior, public
contract, storage, migration, security, runtime caller, or production config),
perform and record this gate in the selected task's design/contract journal or current
execution plan:

1. **Code Map orientation:** run a bounded task-relevant `slice` or `doctor`
   query, then inspect decisive live source pointers.
2. **Ownership and blast radius:** run `explain` with the relevant profile for
   each intended owner or boundary selector. Use profiled `impact` when wider
   reverse traversal is required, `neighbors` for adjacent callers/callees, and
   ranked `path` to prove a known producer-to-consumer seam. If the task begins
   from an authorized changed set, run `diff-impact(profile="release")`. Add returned
   owners, boundaries, production callers, validators, persistence paths,
   config owners, tests, risk reasons, and recommended gates to the matrices
   and generated review scope after inspecting their live code.
3. **Documentation slice:** run one bounded Forge `_doc` `search_docs` query,
   require a non-zero score and `index_status=ready`, then read the selected
   source with `get_doc`. The documentation slice is required even when the
   expected answer is “no document covers this seam”.
4. **Planner rationale:** query Planner MemPalace with
   `verify_authority=true`. It supplies rationale/history only; stale,
   superseded, unverified, or non-Planner hits cannot authorize implementation.
5. **Structural proof:** run an ast-grep query that inventories the intended
   call/handler/import/control-flow seam, then inspect the matched live files.
6. **Live authority:** reconcile Code Map, documentation, Planner, and
   structural results against the checkout,
   accepted ADRs, and the selected Planner task. Record exists/gap/decision,
   primary runtime caller, config/permission owner, relevant tests, and each
   unavailable/stale result.
7. **Architecture inventory:** identify every producer, reader, serializer,
   strict validator, storage codec, direct backend write, import/export path,
   cache, spool, fallback, retry/replay path, and legacy caller. Inventory
   ContextVar/state creation and reset, ID return types and callers, references
   resolved against active registries, and every policy/budget field consumed at
   the terminal boundary. Feed these paths into the architecture closure,
   authority/identity, and lifecycle/alternate-path matrices in
   [architecture-review.md](architecture-review.md).

This is a blocker, not a best-effort suggestion. Early Code Map + ast-grep here
is the anti-epistemic check: validate ownership, callers, and structural seams
**before** the first edit so a false premise cannot steer the whole Build.
A missing tool, zero-result
Forge search, or unavailable index must be recorded as such and resolved or
explicitly escalated before implementation begins; it may not be silently
replaced by a broad literal search. Documentation-only and purely mechanical
formatting changes are the only normal exception.

If any evidence surface disagrees with live authority, stop and load
[evidence-freshness.md](evidence-freshness.md). Do not preload that recovery
procedure during an ordinary successful design/contract pass.
