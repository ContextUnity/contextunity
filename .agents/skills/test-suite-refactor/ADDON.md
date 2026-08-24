# ContextUnity Test-Suite-Refactor Add-On

Load this add-on after the global `test-suite-refactor` skill. It supplies
ContextUnity routes and does not weaken the base reachability, typing, split,
replace-then-delete, or verification requirements.

## Routes

1. Read the repository and owning package/service `AGENTS.md` before edits.
2. Load `contextunity-forge-mcp-tools`. Verify the configured CU-489 workspace
   identity and `code_map_query(operation="doctor")`; a sibling-worktree index
   is a mismatch, not evidence. For coverage use `code_map_overview` on the
   owner, `code_map_inspect` on exact functions/methods, `code_map_explain` for
   the boundary, and `code_map_impact` for consumers. Use generic `path`/`slice`
   only after exact selectors resolve, `ast_grep_search` for syntax variants,
   and live source for every material pointer.
3. For contract-seam strengthening, also load `test-contract-seam` and its
   ContextUnity add-on after implementation review has converged.
4. Use `contextunity.core.types`, `contextunity.core.sdk.types`,
   `contextunity.core.narrowing`, and `contextunity.core.sdk.payload` at typed
   test boundaries. Do not use escape hatches.
5. Use the narrow pytest form from root `AGENTS.md` with `UV_CACHE_DIR` and
   `--all-packages`; do not start broad suites for orientation.
6. Inventory against current `HEAD`. Do not restore or re-split tests from
   another branch, stash, or prior suite snapshot.

## Write Set

Default: owner `tests/`, package `tests_support/` used by that owner, and
cluster-local fixtures.

Do not edit production, migrations, generated `docs/reference/api/`, or
`uv.lock` unless the user approved a bounded same-owner production fix under
global section 8. Owner test suites for CLI local MCP and Forge code map are
in scope; their production sources are not, except under that approval.

Do not edit another owner's tests. Root integration belongs to its primary
owner only.

## ContextUnity Gates

For each bounded test-refactor cluster, record:

- replacement map for every `REMOVE`/`REWRITE` source test; old tests deleted
  in the same cluster;
- original and final unique-test counts; after <= before except justified
  `added` rows;
- original and final module line counts; no changed test module exceeds 400;
- production caller, parser/constructor, and persistence/restore evidence when
  relevant;
- focused pytest receipt;
- `uv run basedpyright --project pyrightconfig.json --warnings` receipt with
  zero errors and warnings for every touched Python test/support path;
- independent review result for split/coverage/import/fail-closed/duplicate
  regressions;
- Forge coverage receipt naming workspace identity, doctor fingerprint, exact
  inspected production symbols, owner/boundary/impact calls, live-source
  confirmations, and every graph discrepancy.

## Evidence Lanes

Choose the weakest lane that proves the full seam; stronger boundaries are
mandatory when the contract crosses them.

| Lane | Use |
| --- | --- |
| `tests/contracts/` | Static source/schema/generated/config contracts; not runtime proof. |
| `tests/integration_inproc/` | Real `grpc.aio` server, production servicer/interceptor, real SDK client. |
| `tests/integration/` | Cross-process or repository-level integration using real production boundaries. |
| Owner integration suite | Service composition, SQLite/storage, workflow, or adapter behavior. |
| `integration_live` | Postgres/RLS, Redis, migration, filesystem, process, restart, or backend parity. |

Required skipped evidence blocks closure. Storage, RLS, migration, codec,
transaction, or backend-parity changes use the live gate from the repository
testing procedure; SQLite-only green is not backend parity.

Do not turn ContextUnity source/test/docs into MemPalace content. Preserve
unowned dirty changes, and obtain explicit approval before commit, push,
checkout, or restore.
