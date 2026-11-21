# ContextUnity ACDD Add-On

Load this add-on after the global `acdd` skill. It routes to
canonical ContextUnity repository authority and does not duplicate it.

## Read First

1. Read [docs/architecture/code-quality.md](../../../docs/architecture/code-quality.md)
   for contract and boundary invariants.
2. Read [docs/architecture/type-boundaries.md](../../../docs/architecture/type-boundaries.md)
   for typed payload and narrowing rules.
3. Read [`TESTS.md`](../../../TESTS.md) for test taxonomy, markers, and proof routing.
4. Read [docs/runbooks/acdd.md](../../../docs/runbooks/acdd.md) for task and milestone operations.

## ContextUnity Worktree Invariants

- **Worktree Alignment**:
  - Always call `code_map_overview()` at the start of a session. Verify that
    `workspace_root` matches your active worktree root.
  - If `workspace_root` points to a sibling worktree or an older checkout, run
    `acdd scan` or rebuild the index for the active tree.
  - Validate workspace and spec integrity fail-closed via `acdd validate`.
- **Linked Sibling Worktrees**:
  - In `acdd.yaml`, use `enabled: true/false` under `linked_workspaces`
    to toggle sibling worktrees (e.g. `traverse`, `gridviewspec`) without
    removing their configuration blocks.
- **Selector Precision & Discovery**:
  - ACDD MCP resolves file paths (e.g. `packages/core/src/types.py`), path:symbol (`src/file.py:func`), and path:line (`src/file.py:42`) seamlessly.
  - Bare symbol names never get hijacked into modules; if multiple symbols match, ACDD prompts with candidate IDs.
  - Markdown documents (`docs/*.md`) should be read with `get_doc` or `search_docs` (or `acdd_read`).
  - For graph queries in `code_map_query`, use `operation="cypher"` or supply `MATCH ...` directly. Aliases `doctor` -> overview and `search` -> code_map_search are supported.
- **Component Topography**:
  - `packages/core`: Canonical shared types, narrowing, payload contracts, and gRPC protos.
  - `services/<service>`: Service domains (`brain`, `router`, `shield`, `worker`, `commerce`).
  - `tests/`: Integration, contract, and architecture verification suites.
  - `docs/`: Architecture contracts, ADRs, and guidelines.
- **Cross-Service Impact Analysis**:
  - When modifying shared contracts in `packages/core`, run `code_map_impact`
    with `depth=1` to uncover all dependent services before editing.
  - Never remove public symbols in `packages/core` without running
    `code_map_prove_removal`.
- **Test Routing & ACDD Gates**:
  - Use `code_map_tests(selector="...", direction="inbound")` to locate
    specific unit or integration tests covering a changed symbol or module.
  - Follow the ACDD 0.7.0 task gates (`build`, `review`, `deliver`, plus
    `rearchitect` on architectural drift) and run stages (`blueprint_synthesis.synthesize`,
    `blueprint_synthesis.review`, `tasks`, `run_tests`, `polish`,
    `integration_review`, `handoff`).
  - Route tests through [`TESTS.md`](../../../TESTS.md).
- **Brain SQLite Boundary**:
  - ACDD uses its own independent code-graph index and state database (`.acdd/state.sqlite`). It must never directly
    open or modify Brain's operational SQLite database (`CU_BRAIN_SQLITE_PATH`).
