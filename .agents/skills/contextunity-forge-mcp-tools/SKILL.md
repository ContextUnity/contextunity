---
name: contextunity-forge-mcp-tools
description: Use the current ContextUnity Forge MCP tools for workspace identity, Code Map ownership and coverage, exact source inspection, impact, structural search, removal proof, documentation, and durable workspace jobs.
---

# ContextUnity Forge MCP Tools

Use Forge MCP as bounded orientation and evidence routing, never as architecture
authority. Verify every material result in the live checkout. Do not chain a
second impact engine before or after Forge Code Map.

## Doctor And Currentness

Start Code Map work with
`code_map_query(operation="doctor", mode="summary", refresh="never")`.
Doctor is a bounded diagnostic for the server-owned worktree, never a
source-currentness certificate:

- `summary` is the default. It reads bounded SQLite/index health only and
  returns `changed_source_paths_status="not_checked"`. It does not inspect live
  source, capture digests, run Git, infer currentness, or enqueue refresh.
  A valid readable cache returns `status="ready"`,
  `index_state="unchecked"`, and `evidence_currentness="unchecked_source"`.
  This means the snapshot is usable but source currentness was not checked; it
  is not `index_state="current"`.
- `candidates` returns bounded eligible `git status --porcelain` paths with
  `changed_source_paths_status="git_hint"`. These are routing candidates only,
  never source delta or currentness evidence.
- `audit` compares the persisted descriptor metadata with a descriptor-safe
  live inventory and hashes only metadata candidates. It returns
  `changed_source_paths_status="metadata_audit"`; its paths remain diagnostic
  candidates, not a source-currentness certificate.
- `changed_source_paths_status="unavailable"` means the selected diagnostic
  failed closed. It is not an empty delta.
- Doctor `unchecked_source` evidence is normal and does not invalidate direct
  live-source or focused-test evidence. `stale`, `missing`, and `invalid` are
  distinct cache/currentness failure states.

Stale Code Map blocks only findings requiring graph impact or absence proof; it
does not block direct-source diagnosis or focused-test review.

## Required Graph Refresh

Run this bounded route only when current graph coverage is required:

1. Call `code_map_build` once for the exact active worktree.
2. Read its terminal status. Subscribe and read bounded events only when
   progress is required; acknowledge every returned event cursor.
3. After `succeeded`, run one bounded non-Doctor Code Map query against the
   exact owner with `refresh="auto"` to obtain current graph evidence. A
   `refresh="never"` query intentionally returns snapshot-only unchecked/stale
   evidence and cannot verify that a rebuild is current. If the auto query is
   pending or stale, source changed after the published snapshot; record the
   coverage gap instead of treating the completed job as a failed publication.
   If the job is `superseded`,
   queue at most one successor build for its newer revision, then repeat this
   step once.
4. If that query is still stale, record the graph coverage gap and continue with
   exact live owners, callers, and tests. Do not poll, wait, or enqueue again.

Before current graph coverage or negative claims:

1. Read the active local MCP command and require the host `cwd` to be the exact
   active Git worktree. The launcher validates that directory and owns the
   workspace identity; do not set a workspace-root environment override or
   per-worktree Brain override.
2. Run the single bounded graph-refresh route above.
3. Treat current Doctor as current **for the server-owned workspace only**.
   Verify that identity against the active host-`cwd` worktree.
4. Check one known current symbol with `code_map_inspect`, then verify its
   returned path, digest, and source in that live checkout.

A workspace mismatch, missing index, or unavailable required tool blocks Code
Map coverage claims. Stale currentness requires the bounded refresh attempt,
not a claim that Forge is unavailable.

## Current Tool Surface

| Need | Preferred tool |
| --- | --- |
| Health and generic operations without a dedicated alias | `code_map_query` |
| Queue a durable graph refresh | `code_map_build` |
| Exact owner plus bounded boundary evidence | `code_map_explain` |
| Digest-verified symbol source and direct/indirect evidence | `code_map_inspect` |
| Reverse dependants and blast radius | `code_map_impact` |
| Component topology, hotspots, direct-test counts, cycles | `code_map_overview` |
| Bounded read-only graph SQL for discrepancies | `code_map_analyze` |
| Static replacement/removal evidence against an exact baseline | `code_map_prove_removal` |
| Exact structural syntax and enclosing symbols | `ast_grep_search` |
| Semantic documentation discovery and exact records | `search_docs`, then `get_doc` |
| Queue/check documentation refresh | `enqueue_doc_refresh`, `get_doc_job_status` |
| Stable changed-set handoff | `session_checkpoint` once |
| Read one durable workspace job | `get_workspace_job_status` |
| Follow a running workspace job | `subscribe_workspace_job`, `read_workspace_job_events`, then `acknowledge_workspace_job_events` |

Prefer dedicated aliases because their schemas expose only valid parameters.
Use `code_map_query` for `doctor`, `discover`, `diff-impact`, `neighbors`,
`path`, `query`, `slice`, and `unwired`, or when the dedicated alias is not
available. Never invent `describe`.

## Coverage Recipe

For each behavioral seam:

1. `code_map_overview(path_prefix=<owner>, source_class="any",
   profile="tests", refresh="never")` finds owner topology, hotspots, and
   suspicious direct-test gaps.
2. `code_map_inspect(selector=<exact function or method>, refresh="never")` verifies the
   production symbol and its direct/indirect test evidence. A helper in a test
   file may appear under `tests`; exact/high-confidence test callers of that
   helper appear under `indirect_tests` with full bounded paths.
3. `code_map_explain(selector=<exact symbol>, profile=<contract/security/...>,
   refresh="never")` identifies bounded ownership and boundary evidence.
4. `code_map_impact(selector=<exact symbol>, profile="tests",
   refresh="never")` finds consumers and regression scope.
5. Use `code_map_query(operation="path", selector=<test-or-entry>,
   selector_to=<consumer>, refresh="never")` only after both exact selectors
   resolve. Use `neighbors` or `slice` with `refresh="never"` for one bounded
   missing link.
6. Use `ast_grep_search` for exact constructor, decorator, call, or private
   access variants and verify matches in live source.
7. If graph coverage contradicts source, use `code_map_analyze` to inspect exact
   nodes/edges and classify the graph limitation. Do not infer absence.
8. Before deleting a test or compatibility path, use
   `code_map_prove_removal` with the exact baseline SHA, bounded corpus, and
   explicit forbidden identity/replacement rows.

Coverage must still trace:

```text
test state -> ingress/composition -> parser/normalized type -> auth/gate ->
persistence or runtime propagation -> production consumer -> observable result,
rejection, cleanup, or non-mutation
```

Code Map cannot prove runtime wiring, authorization correctness, persistence,
timing, cleanup, or test quality by itself. Required transport, live backend,
process, restart, and cross-service lanes remain mandatory.

## Generic Query Guards

- `profile` is valid only for `diff-impact`, `explain`, `impact`, `overview`,
  and `path`.
- `view` is valid only for `impact`; `direction` only for `neighbors`;
  `selector_to` only for `path`; `with_rationale` only for `query`.
- `discover` uses `query_text` and its discovery filters, not `selector`.
- `analyze` uses `analysis_sql`; prefer `code_map_analyze`.
- Selectors use `kind:value`: `rpc`, `handler`, `function`, `test`, `module`,
  `component`, `config`, `permission`, `entrypoint`, `service`, `message`,
  `declaration`, and `file`.

## Structural Search Guards

`ast_grep_search` accepts repository-relative paths below `packages/`,
`services/`, or `extensions/`. Do not pass absolute paths, `worktrees/`, or
`planner/`. Validate each pattern against a known positive before using a zero
match as bounded evidence.

## Refresh And Jobs

Use `refresh="never"` for snapshot review and orientation after Doctor; it
cannot establish current graph evidence. Use the Required Graph Refresh route
and then a bounded `refresh="auto"` owner query for current graph evidence. Use
`refresh="auto"` when a stale/pending result and its durable receipt are
acceptable.
Do not poll optional/checkpoint jobs, or enqueue the same revision repeatedly.

After code and docs stabilize, call `session_checkpoint` once with the exact
changed set. It may refresh Code Map and queue documentation metadata; it does
not stage or commit files.

Read [references/evidence-model.md](references/evidence-model.md) for edge
semantics and confidence limits.
