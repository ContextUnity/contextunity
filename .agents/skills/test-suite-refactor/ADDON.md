[mode overridden: auto -> full, reason=intent-target]

[mode overridden: auto -> map, reason=knowledge-high-relevance]
[mode overridden: map -> full, reason=instruction file requires complete content]

[mode overridden: auto -> map, reason=knowledge-high-relevance]
[mode overridden: map -> full, reason=instruction file requires complete content]

[mode overridden: auto -> map, reason=knowledge-high-relevance]
[mode overridden: map -> full, reason=instruction file requires complete content]

[mode overridden: auto -> map, reason=knowledge-high-relevance]
[mode overridden: map -> full, reason=instruction file requires complete content]

[mode overridden: auto -> full, reason=instruction file requires complete content]

# ContextUnity Test-Suite-Refactor Add-On

Load this add-on after the global `test-suite-refactor` skill. It supplies
ContextUnity routes and does not weaken the base reachability, typing, split,
replace-then-delete, or verification requirements.

## Routes

1. Read the repository and owning package/service `AGENTS.md` before edits.
2. Load `contextunity-forge-mcp-tools`. Verify the configured Forge workspace
   identity and `code_map_query(operation="doctor")`; a sibling-worktree index
   is a mismatch, not evidence. For coverage use `code_map_overview` on the
   owner, `code_map_inspect` on exact functions/methods, `code_map_explain` for
   the boundary, and `code_map_impact` for consumers. Use `path`/`slice` only
   after exact selectors resolve, `ast_grep_search` for syntax variants, and
    live source for every material pointer. A preflight note that forbids Forge,
    MCP, or STDIO is void: the writer and reviewer still run that recipe this
    turn. Inspect `not_found` is not coverage; never record it as `resolved`.
    Prefer the public function the test calls. Classify every `test_*` in the
    write-set files; after-collection IDs must match the live file.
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

## External Evidence Root, Ledger, And Count Gate

Use only an external evidence root already admitted by the gate or coordinator.
It must be existing, absolute, resolved, and non-overlapping with this
repository. Do not infer a fallback, create a root, or write evidence,
baselines, ledgers, or redirects from this add-on. The gate/coordinator validates
the destination before it performs those actions; no repository-relative or
repository-contained destination is valid.

Unique deparameterized IDs must not increase unless each new ID has an `added`
ledger row naming a new unique observable dimension. A split that only moves
tests must keep the unique count flat or lower.

## ContextUnity Gates

For each bounded test-refactor cluster, record:

- replacement map for every `REMOVE`/`REWRITE` source test; old tests deleted
  in the same cluster;
- original and final unique-test counts; after ≤ before except justified
  `added` rows;
- original and final module line counts; no changed test module exceeds 800;
- `KEEP defensive`, `REWRITE`, `REMOVE`, or `UNCERTAIN` classification for each
  audited private/injected state;
- production caller, parser/constructor, and persistence/restore evidence when
  relevant;
- focused pytest receipt;
- `uv run basedpyright --project pyrightconfig.json --warnings` receipt with
  zero errors and warnings for every touched Python test/support path.
  `filesAnalyzed` must be at least the number of passed `--python-path`
  files. 0/0 with `Any`/`cast`/`type: ignore`/`pyright: ignore`, or with a
  pyright workaround (subclass that only assigns `self._…`, `exec`/`eval` of
  `_` names, `getattr`/`setattr`/`importlib` of `_` symbols), is FAIL. Independent
  verify greps those patterns; do not treat cluster 0/0 as owner-tree 0/0.
- independent review result for split/coverage/import/fail-closed/duplicate
  regressions.
- Forge coverage receipt naming workspace identity, doctor fingerprint, exact
  inspected production symbols, owner/boundary/impact calls, live-source
  confirmations, and every graph discrepancy.

`UNCERTAIN` or an incomplete replacement map blocks owner closure.

Writer gates (`scripts/test_writer_gates.py`) fail the cluster when the
ledger is invalid/truncated JSON, `replacement_map` omits a `REMOVE` or
`REWRITE` id or its preserved dimension, unique IDs appear that are not
baseline/`retained`/`added`, `integration_matrix` marks a lane `required`
without `covered_by` (including inproc `required` that does not cite
`tests/integration_inproc` / `grpc.aio`), or `--python-path` files use a
pyright workaround (`exec`/`eval`, `getattr`/`setattr` of `_` names,
  imported-subclass `self._…` stores). The coordinator owns any optional owner
  collection after external-root admission; this add-on supplies no collection
  command, baseline path, or ledger destination.


## Harness Versus Assertion

Ordinary Brain/Forge live call sites that need a migrated disposable Postgres
store use the owner canonical helper (`async with migrated_postgres_store(...)`
or the local equivalent). Replace outer `try`/`finally` create/drop/connect
lifecycles with that helper. That is harness `REWRITE`, not a new test.

Retain a direct `psycopg` (or sibling driver) connection only when the test
asserts corruption, concurrency, extra-session visibility, RLS/security, or
fail-closed cleanup the store API cannot see. Do not invent a second schema
disposal pattern beside the canonical helper.

Hunt and collapse in Core (and later owners) using global section 3b:

- `assert_called*` on `._build_denial_handler` and other privates in
  `test_security.py`
- six copied `_AsyncFakeRedis` classes in the same file — one fake
- overlapping permission tables (`known_profiles` + `access_matrix` +
  `profile_permissions`) — one mapping test
- per-RPC inner `_Stub` classes in `test_sdk_clients_contracts.py` — one table
- `has_no_dead_*` / export inventories — one architecture-guard, keep a single
  removed-kwarg freeze
- Router `*_facade_patching.py` and "legacy seam" modules — remove after a
  public invoke/stream test exists
- `__repr__` and "human readable" message tests unless redaction/client-safety
  is the contract
- `type: ignore` / method-assign on clients — rewrite construction
- wall-clock hangs: `asyncio.sleep(10)` in `_HangingRedis`, `asyncio.sleep(60)`
  in health-reader slow probe, CLI `time.sleep(60)` subprocess helpers and
  `join(timeout=10)` loops — deadline + cancel pending, never wait out the clock

A cluster that still sleeps longer than its asserted deadline does not close.

## Evidence Lanes

Choose the weakest lane that proves the full seam; stronger boundaries are
mandatory when the contract crosses them.

| Lane | Use |
| --- | --- |
| `tests/contracts/` (`contract`) | Static source/schema/generated/config contracts; not runtime proof. |
| `tests/integration_inproc/` (`inproc`) | Real `grpc.aio` server, production servicer/interceptor, real SDK client; fake only external dependencies behind the service. |
| `tests/integration/` (`integration`) | Cross-process or repository-level integration using real production boundaries. |
| Owner integration suite | Service composition, SQLite/storage, workflow, or adapter behavior owned by one package/service. |
| `integration_live` | Postgres/RLS, Redis, migration, filesystem, process, restart, or backend parity that in-process tests cannot model. |

For every cluster record each lane as `covered-by:<test>`, `required`, or
justified `N/A`. Required skipped evidence blocks closure. Storage, RLS,
migration, codec, transaction, or backend-parity changes use the live gate from
the repository testing procedure; SQLite-only green is not backend parity.

Owner closure requires focused tests, required integration lanes, aggregate
root import-mode collection, Ruff, BasedPyright `0/0`, size checks, count gate,
replacement maps, and independent review of integration sufficiency.

## Replacement Rule

When a public or composed production-seam test proves a behavior that an older
private, mock-shaped, or partial test only approximated, remove the older test.
Do not retain both merely because the older test once exposed a review finding.

Keep exactly the smallest set of tests that covers the current behavioral seam:

- retain a test when it uniquely covers an accepted, denied, malformed,
  persistence, cleanup, or restart dimension;
- remove a test when its full observable contract is subsumed by a stronger
  public-seam test;
- remove review-specific mutation probes after their seam contract is covered;
- do not add a new regression test solely to preserve reviewer history.

Before removal, record `old test -> retained seam test -> preserved observable
contract`; run the smallest affected suite, Ruff, and BasedPyright after each
bounded removal set.

Do not turn ContextUnity source/test/docs into MemPalace content. Preserve
unowned dirty changes, and obtain explicit approval before commit, push,
checkout, or restore.
