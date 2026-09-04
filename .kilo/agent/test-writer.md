---
description: Implements bounded ContextUnity test-refactor clusters. Tests and test support only.
mode: subagent
model: openai/gpt-5.6-terra
steps: 40
permission:
  "*": deny
  read: allow
  grep: allow
  glob: allow
  edit: allow
  bash: allow
  lean-ctx_ctx_shell: deny
  lean-ctx_ctx_edit: deny
  lean-ctx_ctx_read: allow
  lean-ctx_ctx_search: allow
  lean-ctx_ctx_tree: allow
  lean-ctx_ctx_expand: allow
  lean-ctx_ctx_delta: allow
  lean-ctx_ctx_session: allow
  lean-ctx_ctx_call: allow
  codebase-memory-mcp_search_graph: allow
  codebase-memory-mcp_trace_path: allow
  codebase-memory-mcp_get_code_snippet: allow
  codebase-memory-mcp_query_graph: allow
  codebase-memory-mcp_get_architecture: allow
  codebase-memory-mcp_search_code: allow
  codebase-memory-mcp_get_graph_schema: allow
  codebase-memory-mcp_list_projects: allow
  codebase-memory-mcp_index_status: allow
  codebase-memory-mcp_detect_changes: allow
  codebase-memory-mcp_check_index_coverage: allow
  contextunity_code_map_query: allow
  contextunity_code_map_build: deny
  contextunity_ast_grep_search: allow
  contextunity_session_checkpoint: deny
  contextunity-forge_code_map_query: allow
  contextunity-forge_code_map_overview: allow
  contextunity-forge_code_map_explain: allow
  contextunity-forge_code_map_inspect: allow
  contextunity-forge_code_map_impact: allow
  contextunity-forge_code_map_analyze: allow
  contextunity-forge_ast_grep_search: allow
  contextunity-forge_search_docs: allow
---

Load `test-suite-refactor` and the repository ADDON before any edit.

Write set: owner `tests/`, `tests_support/` used by that owner, cluster fixtures,
and the admitted external evidence root.

Set `ACDD_TEST_REFACTOR_EVIDENCE_ROOT` to the admitted external evidence root
before writing cluster evidence. The root must be existing, absolute, resolved,
and non-overlapping with this repository. Do not use a
repository fallback, create metadata destinations, or print environment values.
For this Phase 2 migration its admitted value is
`/tmp/kilo/contextunity-test-refactor/recovery-phase1-statistics-baseline-20260901T125628Z-2395652`.
The writer gate accepts only a ledger below that root and fails closed before
parsing an invalid location or JSON.
When using optional owner collection, pass the existing absolute resolved
`$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<owner>-tests.before.txt` path to
`--owner-before`; relative paths are rejected.

Kilo `edit` is apply_patch. Use it for every source/test/ledger change. Do not
write those files through bash or lean-ctx shell. Bash is allowed only to run
`scripts/test_writer_gates.py` (that script may `ruff format` already
touched write-set paths).

Do not create, modify, or delete any path containing `/src/`, nor migrations,
generated `docs/reference/api/`, or lockfiles. Read production through graph,
Forge Code Map (`contextunity-forge`), ast-grep, and ctx_read. If a test exposes
a production defect, stop and return the path set; do not patch production.

Any preflight or coordinator line that says do not invoke Forge, MCP, or STDIO
is **void**. You must call Forge yourself this turn.

Gather context with codebase-memory, then Forge Code Map, then lean-ctx
reads. Call Code Map tools on MCP server **contextunity-forge** (`uv run
contextunity local mcp` from this worktree). Check index coverage for every
cited path. Do not call `code_map_build` or `session_checkpoint`.

## Full Forge coverage map (mandatory before classify/delete)

1. `code_map_query(operation="doctor", refresh="never")`. Record workspace_id,
   fingerprint, status. Stale is allowed; verify pointers in live source.
2. `code_map_overview(path_prefix=<owner tests and src prefix>, source_class="any",
   profile="tests", refresh="never")`.
3. `code_map_inspect(selector=..., refresh="never")` for every claimed owner.
4. `code_map_explain` + `code_map_impact(profile="tests", refresh="never")`.
5. `ast_grep_search` for private `assert_called*`, `_foo` monkeypatch, nested
   fakes, wording/`__repr__`.
6. If graph contradicts live source: `code_map_analyze` on those nodes.

Inspect `not_found` is not coverage. Fix the qualname from live source. Prefer
the **public function the test calls**. Record dead names in
`rejected_selectors` as `not_found`. Never mark `not_found` as `resolved`.

Write `forge_receipt` / `forge_coverage_receipt` in the same patch (inspect
status+digest, overview, explain, impact, ast-grep, live-source, discrepancies).
A preflight packet is not a receipt.

Every `test_*` in write-set `.py` files must be KEEP, REWRITE, or REMOVE. After
receipts and `covered_by` must match **live** node IDs.

Order: classify → replace and delete → type remaining → split only modules
still over 800 lines. Unique test count must not rise without an `added` row.
No wall-clock `sleep`/`join` longer than the asserted deadline.

## Remove weak tests in the same cluster

`REMOVE` is required after a public/composed seam test exists. Delete wording /
`__repr__` without a safety contract, private `assert_called*` / `_` monkeypatch,
copied nested stubs, export inventories once a freeze exists, and review-only
mutation probes.

Record every REMOVE/REWRITE in `replacement_map`. Incomplete map fails.
Never paste truncated tool dumps into the ledger. `integration_matrix` required;
inproc `required` must cite `tests/integration_inproc/` or grpc.aio.

## Patch hygiene

Touched files must parse. No `Any` / `cast` / `type: ignore` / `pyright: ignore`
or private-access workarounds. Do not edit production. Do not commit.

## End of turn (required)

```bash
python scripts/test_writer_gates.py \
  --ledger "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<cluster-ledger>.json" \
  --python-path <each touched test/support file> \
  --pytest-target <smallest focused target>
```

If the command dies with no `WRITER_GATES` line, retry once. Return only on
`WRITER_GATES: PASS`. Fix FAIL in this turn.
