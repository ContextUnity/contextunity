# Owner-Sequential Strong-Seam Test Refactor

## Goal

Refactor every Python test in the repository owner by owner into the smallest
typed suite that proves current public/composed production seams. Replace weak,
private, mock-shaped, partial, and review-history tests; do not accumulate both
old and new coverage.

## Branch, Coordinator, And Waves

`test-refactor` is rebased onto `phase5` at
`c9b54f860799e53e56d5dd12bc12e3c73daae837`. Do not restore the abandoned
`5332dc09` suite or replay stale test splits from a stash. Treat the current
rebased tree as the only test and production authority.

The coordinator owns sequencing, collect baselines, count gates, and rebase.
Implementation uses the current `.kilo/agent/test-writer.md` binding; review
uses the current `.kilo/agent/test-reviewer.md` binding. Writer Kilo `edit` is
apply_patch. Writer bash is only `scripts/test_writer_gates.py`.
Writer and reviewer must not use bash or `lean-ctx_ctx_shell` to write sources.
They may use lean-ctx read tools, codebase-memory, and Forge/ContextUnity Code
Map / ast-grep. Default write set is tests, test support, fixtures, and the
admitted external evidence root named by `ACDD_TEST_REFACTOR_EVIDENCE_ROOT`.
That root must be existing, absolute, resolved, and non-overlapping with this
repository; do not create a repository fallback or any evidence root. No `/src/` edits
unless the user explicitly approves a bounded same-owner production fix.

The CU-489 and Forge landing/rebase sequence is complete. The post-rebase
owner amendment below is the active authority for Core, Extensions, Shield,
and Worker. Historical Wave 1/Wave 2 detail remains provenance only where it
conflicts with that amendment.

### Wave 1 — now, before those merges

Core only. Inventory against current `HEAD`. Do not start Foundation, CLI,
Forge, or Brain. Do not restore stash splits.

Defer until Wave 2 (filename overlap with the landing branches):

- `packages/core/tests/test_cell_source_contract.py`
- `packages/core/tests/test_service_permission_profiles.py`

After Wave 2 rebase, re-run Core collect/tests for `cell_source` /
`search_cells` / permissions production diffs even if those test files were
untouched.

### Wave 2 — after rebase onto merged `phase5`

Re-inventory. Finish deferred Core files. Then Foundation, CLI, Forge, Brain,
Router, Extensions, Shield, Worker, Root. Re-measure Forge/Brain/CLI module
sizes and collection at Wave 2 entry; numbers in this plan are orientation
from the pre-merge tree.

Do not push or soft-reset during refactoring. At final handoff, inspect the
complete branch range and request explicit confirmation before any push or
soft reset.

Historical pre-rebase inventory (source-defined `test_*` functions in
pytest-compatible filenames, not parametrized nodeid count). These counts are
not ledger authority after the rebase:

| Phase | Scope | Modules | Tests | Modules >800 lines |
| --- | --- | ---: | ---: | ---: |
| Foundation | root architecture/cutover + integration lanes | included below | included below | 2 |
| 1 | `packages/core/tests` | 76 | 778 | 1 |
| 2 | `packages/cli/tests` | 33 | 196 | 0 |
| 3 | `services/forge/tests` | 51 | 530 | 3 |
| 4 | `services/brain/tests` + `services/brain/benchmarks` | 100 | 788 | 2 |
| 5 | `services/router/tests` | 190 | 1,593 | 1 |
| 6 | pytest-collected `extensions/*` | 38 | 231 | 0 |
| 7 | `services/shield/tests` | 27 | 295 | 0 |
| 8 | `services/worker/tests` | 26 | 150 | 0 |
| 9 | root `tests` | 52 | 350 | 2 |
| **Filename-eligible total** |  | **593** | **4,911** | **9** |

Additionally audit 14 Commerce `test_*` methods in Django-style `tests.py`
modules. Commerce accepts `tests.py` in `python_files`, but its default
`testpaths=["tests"]` does not discover source-package `tests.py` modules.
Classify each as intentionally collected by an explicit package/Django runner,
migrate it into the default owner suite, or remove it as dead test code.
Including these non-default-collected tests, the source-defined baseline is
**4,925 tests in 596 modules**.

## Post-Rebase Owner Re-Audit And Verification

This is the active execution amendment for `packages/core`,
`extensions/commerce`, `extensions/rag`, `extensions/spatial`,
`services/shield`, and `services/worker`. It fully supersedes the historical
status checks and pre-rebase counts for these owners. It does not close the
other owner phases or the repository-wide final gate.

The branch range contains production changes in all four owner areas. Those
production paths are frozen authority, not test-refactor write scope. A target
owner may close only with test/test-support/fixture/artifact changes and an
explicit replacement map; a product defect stays failing and is returned to
delivery unless the user approves its bounded source path.

### Current Evidence And Baselines

- Forge Code Map evidence is current: workspace
  `69c4a795262c5e0373a4bbba`, fingerprint
  `b328c86df0bacadeb215bb7c25d44f28922ef410da26416fd03ed934166a7704`, and
  `doctor` reports zero parse errors. Refresh/re-check that evidence at every
  owner closure; a stale, mismatched, or unavailable map blocks closure.
- The observed collected counts below are re-audit orientation only. They are
  not immutable baselines until the exact `.before.txt` case and unique-ID
  artifacts exist on current `HEAD`.
- The old Core ledger reports 809 cases while current collection reported 662;
  it is stale. Existing Shield, Worker, Commerce, RAG, and Spatial evidence
  must likewise be reconciled from current artifacts, not inferred from a
  previous completed cluster.

| Owner | Current collect scope | Observed collected cases | Required ledger/artifact name |
| --- | --- | ---: | --- |
| Core | `packages/core/tests` | 662 | `core` |
| Commerce | `tests` plus eligible source-package `tests.py` modules | 154 default-suite cases | `commerce` |
| RAG | `extensions/rag/tests` | 42 | `rag` |
| Spatial | `extensions/spatial/tests` | 1 | `spatial` |
| Shield | `services/shield/tests` | 364 | `shield` |
| Worker | `services/worker/tests` | 162 | `worker` |

Before editing an owner, produce `<owner>-cases.before.txt` and
`<owner>-tests.before.txt` with the standard pipeline in this plan, then create
or replace `$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<owner>.json` at current `HEAD`.
Record `supersedes_revision` for a stale prior ledger and retain every baseline
row as `KEEP defensive`, `REWRITE`, `REMOVE`, or `UNCERTAIN`. A changed count
requires an explicit nodeid/unique-ID reconciliation; it is never accepted as
an unexplained rebase delta.

Commerce has two mandatory inventories. Collect its default `tests` suite and
all currently eligible source-package `tests.py` modules separately, then
combine and de-duplicate their full nodeid lists before writing the Commerce
artifacts. If a source-package path no longer collects, classify it as an entry
blocker, migrated test, or dead test with a ledger row. A default-suite-only
Commerce closure is forbidden.

### Re-Audit Sequence

1. Freeze fresh artifacts for all six owners and record current module line
   counts, production seams, support ownership, required evidence lanes, and
   all collection blockers. Do not mark an owner closed in this step.
2. Complete Core's bounded clusters and owner verification before starting
   Commerce. Process Commerce, RAG, and Spatial as separate extension owners;
   they share no support module or ledger.
3. Complete Shield, then Worker. A root in-process integration test belongs to
   the owner of the inbound trigger; the new Worker-to-Router tenant test is a
   Worker-owned test with Router as a read-only consumer dependency.
4. Repeat collect/reconcile, complete owner suites, required integration/live
   lanes, static gates, and an independent review. Only then run the combined
   target-owner re-verification described below.

Never re-run a previously closed cluster merely because it existed before the
rebase. Re-open it only when the current baseline/ledger, a current production
seam, or an independent review identifies a distinct unresolved test shape.

### Core Re-Audit

Audit every current Core test and close these bounded clusters in order:

1. **Bootstrap composition:** rewrite private `module.__dict__` access and
   ineffective `_BOOTSTRAPPED` mutation in
   `packages/core/tests/sdk/test_bootstrap_helpers.py` and
   `test_auto_resolve_prompts.py` through public bootstrap and prompt-resolution
   entry points. Retain manifest priority, discovery, passthrough, missing and
   malformed manifests, and exactly-once behavior.
2. **Service-health Redis:** rewrite private RESP/registry probes through
   public registration, replacement runtime, stale heartbeat/release, and
   discovery/readback. Preserve invalid/oversized RESP rejection, fencing, TTL,
   pubsub hint, snapshot recovery, and runtime target fields. Redis restart or
   fencing claims require a non-skipped live Redis lane.
3. **gRPC health lifecycle:** replace private skip/shutdown probes in
   `test_grpc_standard_health.py` with a real `grpc.aio` server and public
   lifecycle synchronization. Preserve exact health/reflection admission,
   lookalike denial, state transitions, bounded shutdown, and cleanup.
4. **Shield session signing:** replace private facade patches in
   `test_signing.py` through the existing in-process Shield issuance/renewal
   seam. Preserve identity, renewal forwarding, permission profile, fail-closed
   missing-secret behavior, and open-source HMAC isolation.
5. **SearchCells contracts:** remove `brain.proto` comment/wording inspection
   only after generated request/SDK contract tests retain canonical fields,
   prohibited legacy fields, terminal ordering, limits, and EOF behavior.

Run the complete Core suite, its assigned root in-process lanes, and the live
gate for every required Redis/backend row. Directly re-audit the deferred
`cell_source`, `search_cells`, and permission paths against the rebased
production diff even when their tests are unchanged.

### Extensions Re-Audit

**Commerce**

1. Make the taxonomy Postgres migration proof required: it must fail rather
   than skip when its required live DSN is unavailable. Preserve isolated
   database guards, forward/back migration, tenant/content/source hashes, and
   sentinel persistence.
2. Replace matcher Router facade patching with one public matcher-tool or
   in-process federated-dispatch seam. Preserve graph selection, bootstrap
   authorization, payload tenant exclusion, decode, fallback, and error
   behavior.
3. Rewrite patched Django form persistence through a valid form, public
   `save()`, and real SQLite model refresh. Remove grid/source scans only when
   existing GridViewSpec loaders/validators prove their observable contract.
4. Remove retired-import history checks after manifest/toolkit discovery proves
   the live contract. Keep Django import, route authorization, tenant ORM, and
   transformer failure dimensions.

**RAG**

1. Replace fake `psycopg.connect` persistence claims with a required isolated
   live-Postgres store lane. Preserve transaction/DDL behavior, partial unique
   index semantics, authentication secrecy, immutable bookmark ownership, and
   owner-scoped deletion.
2. Rewrite private SQLite/config patches through public configured storage,
   link-code, revocation, and claim operations. Preserve fail-closed outage,
   shared persistence, expiry, and one-time claim behavior.
3. Replace repeated private manifest-loader patches in settings tests through
   the public manifest/project loader and authenticated `/settings` HTTP seam.
   Remove wording-only labels after client-observable settings behavior is
   retained.

**Spatial**

- Keep the package-version contract unless a current implementation seam
  introduces behavior beyond the scaffold. Record an explicit `N/A` live-lane
  decision rather than manufacturing tests.

Complete Commerce's two discovery modes and full final target, then the RAG
and Spatial suites independently. Required Commerce/RAG Postgres proof uses
the repository live gate; a skipped or fake-driver lane blocks its owner.

### Shield Re-Audit

1. Replace copied `grpc.aio.ServicerContext` and direct PKI/interceptor handler
   probes with real `grpc.aio` transport through production interceptors,
   Shield service, PKI handler, and SQLite/Redis boundaries.
2. Remove secret-facade tests that are fully subsumed by public in-process RPC
   tests; rewrite malformed Get/List/Put/Rotate cases through that same seam.
   Preserve exact path/project/tenant scope, traversal rejection, no disclosure,
   and denied-write non-mutation.
3. Remove the private `base64.b64decode` master-key rotation probe after public
   malformed-input and non-mutation tests remain. Keep encrypted rotation,
   rollback, wrong-key, parser, secret-coverage, and ciphertext-redaction
   dimensions.
4. Retain unique audit redaction, trace tamper, middleware ordering, telemetry,
   SQLite restart/expiry, and trace-RPC non-disclosure tests as defensive
   contracts until a complete replacement map proves subsumption.

Run the full Shield suite plus `test_shield_inproc_grpc.py` and the trace
artifact in-process lane. Any shared Redis revocation or cross-process PKI
claim requires its non-skipped live evidence before closure.

### Worker Re-Audit

1. Rewrite the tenant-metadata regression in
   `services/worker/tests/test_orchestrator.py` through
   `execute_router_graph -> real RouterClient -> grpc.aio Router
   servicer/interceptor -> graph executor`. Fake only graph execution behind
   the Router boundary. Preserve async execution, exact tenant metadata,
   payload/result propagation, foreign-tenant denial before graph mutation, and
   Temporal retry/no-retry policy.
2. Remove Core-owned direct tenant helper coverage in
   `test_service_helpers.py` when Core's boundary test is retained. Rewrite its
   remaining error decorator assertions through a public Worker RPC boundary;
   preserve validation classification, permission/security redaction, generic
   error safety, and trace/security-envelope behavior.
3. Keep queue runtime, trace archive, lifecycle, and memory-synthesis harnesses
   that uniquely prove retry, cleanup, tenant, redaction, or non-mutation
   threats. Do not merge fakes with different queue, lifecycle, or failure
   protocols.

Run the full Worker suite and every Worker-owned in-process lane. Temporal
durability or process claims require the specified live/process gate; a unit or
Huey-only pass is not sufficient evidence.

### Target-Owner Closure And Repeat Verification

For each of Core, Commerce, RAG, Spatial, Shield, and Worker, owner closure
requires all of the following:

1. Complete case- and unique-ID before/after reconciliation, including every
   moved, rewritten, removed, retained, and `added` row. No `UNCERTAIN` row,
   missing replacement map, duplicate lineage, or unexplained delta remains.
2. Every current test has an owner/seam verdict. Every `REMOVE` and `REWRITE`
   row names the stronger retained test and its preserved accepted, denied,
   malformed, tenant, persistence, cleanup, restart, concurrency, or
   alternate-caller dimensions.
3. Focused cluster tests, touched-path Ruff check/format, BasedPyright 0/0,
   changed-module size checks, and `git diff --check` pass. Required live or
   in-process lanes may not skip, mock above the claimed boundary, or silently
   downgrade to SQLite/in-memory proof.
4. A current Forge workspace/doctor/owner/boundary/impact receipt and an
   independent read-only test review pass. Review findings reopen the same
   cluster and ledger.

After all six owner closures, run their complete suites from the required
working directories, then repeat aggregate collection and compare it to the
new owner artifacts. Re-run all assigned root in-process targets, the required
Commerce/RAG Postgres lanes, Core Redis/backend lanes, Shield Redis/PKI lanes,
and Worker process/Temporal lanes. Finish with the repository heavy live gate:

```bash
python3 scripts/test_gate.py pre-push
```

This amendment establishes closure only for the six named owners. Foundation,
CLI, Forge, Brain, Router, and Root retain their own phases and are still
required for repository-wide completion.

## Immediate Gate Recovery And Test Optimization

This amendment is the active execution order. It supersedes the post-rebase
owner sequence only until all four stages below have receipts. It does not
weaken any replacement map, required evidence lane, count, type, or review
condition elsewhere in this plan.

Current Forge warning-remediation paths are a **verified Forge subcluster, but
not a completed Stage 1 gate**:

- `services/forge/src/contextunity/forge/workspace/code_map/index_build.py`
- `services/forge/src/contextunity/forge/workspace/code_map_currentness_snapshot.py`
- `services/forge/src/contextunity/forge/workspace/code_map/index_inventory.py`
- `services/forge/src/contextunity/forge/workspace/code_map/refresh_job.py`
- `services/forge/src/contextunity/forge/workspace/code_map/index_cache.py`
- `services/forge/src/contextunity/forge/workspace/code_map/code_map_publication.py`
- `services/forge/src/contextunity/forge/jobs/repository_contract.py`
- `services/forge/src/contextunity/forge/workspace/workspace_git.py`
- `services/forge/src/contextunity/forge/workspace/ast_process.py`
- `services/forge/src/contextunity/forge/dashboard/host.py`
- `services/forge/src/contextunity/forge/app.py`
- `services/forge/src/contextunity/forge/dashboard/pages/builders.py`
- `services/forge/tests/test_code_map_verification.py`
- `services/forge/tests/test_forge_jobs.py`
- `services/forge/tests/conftest.py`
- `services/forge/tests/test_forge_mcp_error_projection_transports.py`
- `services/forge/tests/test_forge_mcp_tool_surface.py`
- `services/forge/tests/test_documentation_job_replay_subprocess.py`
- `services/forge/tests/test_code_map_logical_relations.py`
- `services/forge/tests/test_code_map_parity.py`
- `services/forge/tests/test_dashboard_route_parity.py`
- `services/forge/tests/test_app.py`

**User decision:** the user explicitly authorizes the eight listed Forge
`/src/` paths for this bounded resource-lifecycle repair. The allowed behavior
is only explicit release of temporary SQLite, process, and file resources while
preserving transaction, publication, job, and public MCP contracts. No public
API, schema, configuration, migration, permission, or cross-owner behavior may
change under this authorization.

**User decision extension:** `services/forge/src/contextunity/forge/workspace/ast_process.py`
may close only the existing ast-grep stdout and stderr streams after their
reader threads terminate. The fixed argv, timeout, cancellation, registration,
and MCP behavior remain unchanged.

**User decision extension:** `services/forge/src/contextunity/forge/dashboard/host.py`
and `services/forge/src/contextunity/forge/app.py` may close and reset only the
process-global `SqlitePrefs` connection from the existing Starlette lifespan.
Routes, preference schema, and public dashboard behavior remain unchanged.

**User decision extension:** `services/forge/src/contextunity/forge/dashboard/pages/builders.py`
may close only its lazily-created `AgentStore` instances. Caller-injected stores,
dashboard output, and the SQLite schema remain unchanged.

**User decision extension:** root `pyproject.toml`,
`services/forge/pyproject.toml`, and `services/shield/pyproject.toml` may set
only `asyncio_default_fixture_loop_scope = "function"` to make the repository
pytest-asyncio lifecycle explicit and warning-clean. No other test selection,
marker, warning-filter, dependency, or configuration behavior may change under
this extension.

Do not count that diff as a completed warning fix, performance result, Forge
refactor, or owner closure until its focused and full receipts pass.

### 1. Zero-Warning Gate

1. Freeze the current warning inventory under `-W error`. Attribute every
   warning to a concrete allocation/caller site and classify it as product
   lifecycle, test lifecycle, fixture/harness, third-party environment, or
   invalid finding. A warning filter, blanket `ignore`, skipped test, delayed
   garbage collection, or weakened assertion is never a remediation.
2. Finish the Forge resource-lifecycle cluster first. Close every temporary
   SQLite connection and process/file descriptor at its owning lifecycle;
   preserve transaction commit/rollback and cross-process test semantics.
   Use `spawn` or another safe process model only where it preserves the
   asserted concurrency/crash behavior and removes inherited descriptors.
3. Run strict focused gates after each subcluster. At minimum, require:

   ```bash
   UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest \
     services/forge/tests/test_code_map_verification.py -q --tb=line -W error
   UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest \
     services/forge/tests/test_forge_jobs.py -q --tb=line -W error
   ```

4. Continue by warning source, not test filename, until the default root,
   package, service, Commerce, RAG, and Spatial targets are warning-clean.
   The final default gate must report `0 warnings`; then make `-W error` a
   pre-push enforcement argument only after its complete current suite passes.
5. Validate every touched path with Ruff, BasedPyright, module-size policy,
   `git diff --check`, current Forge impact/coverage evidence, and independent
   test review. Existing static diagnostics in a touched file are not exempt.

The default hook receipt of `5797 passed, 150 skipped, 39 warnings in 7m07s`
is a failed baseline for this stage, not an acceptable final result.

#### 2026-08-26 Forge Resource-Lifecycle Receipt

- Strict focused receipts passed: Code Map verification `15`, Forge jobs `72`,
  Code Map parity `114`, logical relations `250`, dashboard route parity `15`,
  dashboard data `16`, dashboard grid preferences `3`, and app lifecycle `1`.
- Explicitly seeded strict Forge suite passed warning-clean:
  `1267 passed, 1 skipped in 218.06s`. The sole skip is the documented
  `BRAIN_TEST_DSN`-absent live-Postgres parity case; it is not a zero-skip
  receipt.
- Forge Code Map was refreshed after the repair. The `host.py` singleton close
  is reached by the production `app.lifespan`; all three `default_store()`
  calls in dashboard builders are scoped by their owning context managers.
- Database-only live pre-push was attempted without recreating `cu-postgres`:
  `22 failed, 5984 passed, 45 skipped, 2 warnings in 504.15s`. Stage 1 remains
  open. The failures are outside this Forge lifecycle write set: Brain SQLite
  schema/catalog and durable-row contract tests, Core exception registration,
  documentation consistency, and Router API contract artifacts. The two
  warnings are the CLI multiprocessing-fork deprecation. No failure or warning
  is attributed to the repaired Forge owners from this receipt.

#### 2026-08-26 ACDD Admission Blocker

- The user selected Stage 1 completion before any test profiling or speed
  optimization. The two remaining Python 3.13 CLI multiprocessing-fork
  warnings are attributable to the two child forks in
  `packages/cli/tests/test_mcp_brain_runtime_security.py`.
- A bounded test-only Design and Contract draft preserve the real
  `local_mcp_platform_secret` concurrency, uniqueness, and mode assertions by
  switching only that test's parent-process child context to a spawn-compatible
  context. No source, hook, configuration, documentation, or unrelated-test
  mutation is authorized by that draft.
- The user authorized and the coordinator created `.kilo/acdd/settings.yaml`; native
  settings now validate the independent verifier and every configured role. The
  user then explicitly waived native ACDD reservation for this one test-only
  repair. `packages/cli/tests/test_mcp_brain_runtime_security.py` now uses
  `spawn` only for the two child processes that create the concurrent runtime
  secret; its assertions and the production seam are unchanged.
- Before the change, the normal CLI owner suite reported `335 passed, 42
  skipped, 2 warnings` from those two parent-process forks. Afterwards it
  reported `335 passed, 42 skipped in 46.88s` with no warnings. The isolated
  focused test passes under `PYTHONWARNINGS=error`; a strict whole-CLI run still
  reports separately-owned unclosed file, socket, and event-loop resources.
  Stage 1 therefore remains open, with no global-green claim.

#### 2026-08-26 CLI Profiling Receipt

- Serial CLI owner baseline: `335 passed, 42 skipped in 46.63s`; the top
  duration was `test_stdio_retains_brain_lease_when_jobs_worker_survives_cleanup`
  at `21.00s`.
- The test's own cleanup invariant is now deterministic: it simulates the
  docs-worker cleanup failure and proves the lease remains unreleased. The
  bounded process-group TERM/KILL behavior remains covered by the composed
  normal-reap, escalation-failure, and real descendant-reap tests in
  `test_forge_docs_worker_process_supervision.py`; the five duplicate private
  probes were removed with that replacement map.
- Focused strict receipt: `7 passed in 0.59s`; the retained-lease test is
  `0.20s`. Serial reprofile: `335 passed, 42 skipped in 25.66s` (about 45%
  lower wall time), with the former 21-second wait absent. The next measured
  candidates are real cross-process lifecycle cases at `4.24s` and `3.95s`;
  do not optimize them before preserving their process/reap contract.
- Ruff is clean for the optimized test file. Its pre-existing file-wide static
  diagnostics remain a recorded gap; they are not attributed to this harness
  rewrite and are outside the bounded timing change.
- Parallel CLI lifecycle repairs closed the owner-suite strict resource gate:
  `330 passed, 42 skipped in 27.09s` under `PYTHONWARNINGS=error -W error`.
  The repairs close background gRPC test loops and their Unix sockets, reaped
  subprocess streams, and departed-leader child process handles without adding
  filters, skips, or production changes. The five removed private process-group
  probes are represented by the explicit normal-reap, escalation-failure, and
  real descendant-reap replacement map above.

### 2. Measured Speed Optimization

Measure only after the warning gate is green. A performance edit may not remove
a test target, lower an assertion, replace a required live lane with a mock, or
move a heavy test out of the gate without a named replacement owner and receipt.

1. Record cold and warmed serial wall-clock time, collected nodeids, pass/fail/
   skip/warning counts, and the 20 slowest tests for each cluster: root,
   packages/core, packages/cli, Brain, Router, Worker, Shield, Forge, Commerce,
   RAG, and Spatial. Run clusters serially so contention cannot be reported as
   product timing.
2. Preserve the current known baselines: Core about 12s, Shield about 10s,
   Worker about 5s, and the default serial hook about 7m07s. Re-measure them
   after every speed change rather than relying on an old cache result.
3. Separate startup/collection, fixture setup, test body, cleanup, Docker
   readiness, database setup, subprocess teardown, and source-scan cost. A
   slow test must name its owner and plausible mutation before refactoring.
4. Prefer fixture reuse, deterministic event signaling, bounded awaits,
   explicit resource cleanup, and narrower owner-specific test selection.
   Do not add `xdist` unless an isolated benchmark proves wall-clock gain with
   no SQLite/Postgres/Redis/Temporal race, order dependency, or changed result.
5. Repair the pre-push target set before optimizing it. The current default
   hook omits RAG, Spatial, and most Commerce tests despite branch coverage in
   those owners. It must either run their complete canonical suites or name
   exact stronger replacement gates in the hook contract.

Use the database-only live lane selected for this worktree:

```bash
COMPOSE_PROJECT_NAME=contextunity \
  CU_REQUIRE_LIVE=1 \
  python3 scripts/test_gate.py live brain
```

`cu-postgres` belongs to the primary `contextunity` Compose project; reuse it
through `COMPOSE_PROJECT_NAME=contextunity`. Do not remove, recreate, or run
`docker compose down` against that container. Database-dependent tests may not
skip in the live receipt. Real-LLM/provider-gated tests remain outside this
database-only decision and must be reported explicitly, never relabeled as
complete zero-skip evidence.

### 3. Repeat Core, Extensions, Shield, And Worker

After the warning and speed stages, resume these owners in this exact order:
Core, Commerce/RAG/Spatial, Shield, Worker. Re-freeze their current nodeid and
unique-ID ledgers before any test edit; previous counts are orientation only.

1. **Core:** complete Bootstrap, Redis, gRPC lifecycle, Shield session, and
   SearchCells replacement maps already defined above. Include required
   in-process and live Redis/backend proof; do not retain private-state tests
   beside their stronger public replacement.
2. **Extensions:** maintain separate Commerce, RAG, and Spatial ledgers.
   Commerce must inventory both default and source-package `tests.py` paths.
   Commerce/RAG persistence claims require non-skipped live Postgres evidence;
   Spatial records its explicit `N/A` live-lane decision.
3. **Shield:** replace copied transport contexts and direct handler probes with
   interceptor-to-service-to-store evidence. Retain fail-closed authorization,
   tenant, tamper, redaction, rollback, and non-mutation dimensions.
4. **Worker:** prove tenant metadata through the real Router transport seam,
   remove duplicate Core helper coverage only after composed Worker coverage
   exists, and preserve queue, retry, archive, lifecycle, and memory-synthesis
   failure dimensions.
5. For every owner, rerun full owner collection, owner suite, all required
   root in-process/live targets, static gates, count reconciliation, Forge
   currentness/impact evidence, and independent review. No owner advances with
   a warning, accidental skip, incomplete replacement map, `UNCERTAIN` row,
   or unexplained nodeid delta.

### 4. Forge Test Optimization And Refactor

Start only after stages 1-3 have complete receipts. Forge is a separate owner;
do not use its warning cleanup as evidence that its refactor is complete.

1. Freeze Forge case and unique-ID baselines, module sizes, support ownership,
   multiprocessing/process-handle inventory, SQLite lifecycle inventory, and
   all direct/private Code Map and job seams.
2. Replace and delete implementation-shaped lifecycle tests only where a
   stronger public Code Map/job/MCP seam proves the same observable receipt,
   failure, cancellation, recovery, or non-mutation contract. Preserve real
   cross-process, crash, source-drift, durable job, and descriptor-safety
   dimensions.
3. Split oversized Forge test modules only after replacement/deletion. Split by
   Code Map verification, publication/currentness, durable job lifecycle, or
   MCP contract boundary; preserve markers, fixtures, nodeid lineage, and
   import behavior. Do not create generic test helpers or a cross-owner fake
   framework.
4. Benchmark each retained Forge module and its support setup after every
   change. A `spawn` lifecycle proof may cost more than `fork`; retain it when
   it is required for resource-safe semantics and optimize repeated setup
   instead of weakening process isolation.
5. Close Forge only after warning-clean focused tests, full Forge suite,
   Forge-owned source roundtrip integration, current Code Map evidence,
   BasedPyright/Ruff/size checks, unique-ID reconciliation, and independent
   review pass.

### Immediate Completion Rule

This amendment completes only when the full database-only pre-push gate is
warning-clean and no database-backed test skips, the repaired pre-push target
set covers every changed test owner, performance receipts identify and address
material owner-bound delays, Core/Extensions/Shield/Worker have their renewed
closure receipts, and Forge has a separate closure receipt. Do not use a fast
default-only result, warning suppression, test omission, or real-LLM skip as a
substitute for those receipts.

## Execution Preflight

Before the first edit:

1. Confirm `HEAD` is this worktree's `test-refactor`, dirty paths are only the
   kept skill/agent/plan files, and the abandoned-suite stash is not applied.
2. Treat this approved plan as execution authority. Record each cluster's write
   set, exact gates, and integration matrix in the owner ledger; no separate
   Planner task is required.
3. Refresh Codebase Memory for the exact worktree at the current revision.
   A stale generation is not sufficient for negative/exhaustive claims.
4. Queue/await a fresh ContextUnity Code Map and require `doctor` to return a
   readable canonical worktree. Unavailable Code Map blocks owner closure, not
   Wave 1 collect-only.
5. Generate immutable collected-nodeid baselines at each owner phase entry
   against **current HEAD**, after that owner's collection blockers are
   repaired. Static counts in this plan are orientation; pytest nodeids are
   ledger authority. After the Wave 2 rebase, discard pre-merge baselines for
   unfinished owners and freeze new `.before.txt` files.
6. Wave 1: collect Core only. Wave 2: collect Foundation and every remaining
   owner at that owner's entry. Collection errors block that owner, not earlier
   closed owners.

Re-discover collection blockers on current HEAD. The previous Core 10-file and
Router 6-file lists described the abandoned split and are not authority.

Before any baseline or ledger write, require the existing admitted external
evidence root. The following guard fails closed for an unset, relative,
unresolvable, missing, repository-contained, or repository-parent root; it
never creates a root. The writer gate independently enforces the same policy
for ledger paths.

```bash
: "${ACDD_TEST_REFACTOR_EVIDENCE_ROOT:?must name the admitted external evidence root}"
case "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT" in /*) ;; *) exit 1 ;; esac
EVIDENCE_ROOT="$(realpath -e -- "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT")" || exit 1
REPO_ROOT="$(git rev-parse --show-toplevel)" || exit 1
test -d "$EVIDENCE_ROOT" || exit 1
case "$EVIDENCE_ROOT" in "$REPO_ROOT"|"$REPO_ROOT"/*) exit 1 ;; esac
case "$REPO_ROOT" in "$EVIDENCE_ROOT"|"$EVIDENCE_ROOT"/*) exit 1 ;; esac
export ACDD_TEST_REFACTOR_EVIDENCE_ROOT="$EVIDENCE_ROOT"
```

When Wave 2 starts Foundation, write its baseline beneath that admitted root:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest \
  tests/test_architecture_conformance.py \
  tests/test_canonical_document_cutover.py \
  --collect-only -q --strict-markers \
  | rg '^[^= ].*::' | LC_ALL=C sort \
  > "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/foundation-cases.before.txt"
perl -pe 's/\[[^\[]*\]$//' \
  "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/foundation-cases.before.txt" \
  | LC_ALL=C sort -u \
  > "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/foundation-tests.before.txt"
```

For every owner, run the exact collect command from the Owner Gates table after
entry blockers are fixed. Produce two artifacts:

- `<owner>-cases.before.txt`: full normalized nodeids including parameter IDs;
- `<owner>-tests.before.txt`: deparameterized unique IDs
  (`path::class::test`) used as ledger rows.

Use this exact pipeline, replacing only `<owner-target>` and `<owner>` from the
table:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <owner-target> --collect-only -q --strict-markers \
  | rg '^[^= ].*::' | LC_ALL=C sort \
  > "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<owner>-cases.before.txt"
perl -pe 's/\[[^\[]*\]$//' \
  "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<owner>-cases.before.txt" \
  | LC_ALL=C sort -u \
  > "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<owner>-tests.before.txt"
```

At owner closure write equivalent external-root `.after.txt` artifacts and
reconcile both case- and test-level files with the ledger equations below.
Parameter IDs that contain nested brackets require explicit ledger handling
instead of silent normalization. Artifact generation is allowed shell output;
source and test edits remain `apply_patch`-only.

## Non-Negotiable Rules

1. Load global `test-suite-refactor`, repository add-on, and the active owner's
   `AGENTS.md` before each phase. Load `close-review-findings` for defects and
   `test-contract-seam` when strengthening a settled contract. Follow live
   skill + ADDON for order (replace/delete before split), count gate, and write
   set. Do not rewrite skills during execution. If this plan contradicts live
   skill text, stop and report; do not silently weaken either.
2. Use Codebase Memory first, then ContextUnity Code Map, then exact source.
   Check index coverage for every operated path. Direct-read all excluded Brain
   integration, Router integration/tools, extension, and root integration
   scopes. A stale/unavailable required Code Map blocks owner closure.
3. Use only model-bound Task subagents:
    - writer: `test-writer` (Cursor Composer 2.5, not `composer-2.5-fast`);
    - reviewer: `test-reviewer` (`openai/gpt-5.6-terra`).
4. Keep up to four active, non-overlapping subtasks inside the current owner.
   Start independent Terra review immediately when one cluster finishes; reuse
   that slot for remediation or the next cluster without waiting for peers.
   Never start the next owner before the current owner closes.
5. Writer edits with Kilo `edit` (apply_patch) only. No bash/`ctx_shell` source
   writes, no commits, push, reset, restore, checkout, or stash without
   explicit authorization. Writer bash is only
   `scripts/test_writer_gates.py` (includes `ruff format` on the write
   set). Coordinator does not re-run cluster gates; it may still collect owner
   baselines and git status.
6. No `Any`, `cast`, `type: ignore`, `pyright: ignore`, new suppressions, or
   configuration weakening. Every touched test/support file ends at static
   `0 errors, 0 warnings`.
7. Every changed test module must be at most 800 lines. Split by behavioral
   seam, not line count, and keep support package-local unless root contract
   ownership genuinely spans packages.
8. Do not edit `/src/`, migrations, generated API dumps, or lockfiles by
   default. A production repair needs explicit user approval, the same
   canonical owner, no public API/schema/config/migration/cross-owner security
   change, and `close-review-findings`. Otherwise return the defect to delivery
   and keep the failing test.
9. Store per-test verdict and replacement evidence only under
   `$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<owner>.json`. The writer gate rejects
   missing, relative, repository-contained, or out-of-root ledger paths before
   parsing JSON. Treat it as uncommitted execution evidence, not source
   authority. The plan records immutable baselines and owner closure summaries
   only.

Ledger rows use the baseline source-qualified ID
`<repository-path>::<class-or-module>::<test-name>` and retain lineage across
moves/renames. A moved or rewritten test is processed once; its replacement
path is not counted as a new baseline test. New integration scenarios discovered
after baseline receive a separate `added` row and do not inflate “remaining”.

Each parallel cluster declares an exclusive write set and shared read-only
dependencies. Shared support, `conftest.py`, global config, root integration,
and generated files may belong to only one active writer. A reviewer starts
from the completed cluster snapshot and remains read-only; a finding reopens
that cluster before its slot advances.

## Per-Owner Algorithm

### 1. Inventory every test

Before edits, enumerate every test module and `test_*` function in the owner.
Group tests by canonical production owner and observable seam, not filename.
For every test record one verdict:

- `KEEP defensive`: unique reachable malformed, outage, race, corruption,
  authorization, cleanup, restart, or persistence dimension;
- `REWRITE`: real behavior but construction/auth/parser/wiring is bypassed;
- `REMOVE`: unreachable or fully subsumed by a stronger retained seam test;
- `UNCERTAIN`: evidence missing; preserve and block owner closure.

Trace suspicious tests through:

`test state -> ingress/composition -> parser/type -> auth/tenant gate ->
persistence/restore -> runtime consumer -> observable result/cleanup`.

“Processed” means this verdict and seam evidence exist for the test. Report
processed and remaining counts from this fixed baseline after every cluster.

For every behavioral seam also record an integration-level verdict:

| Level | Required decision |
| --- | --- |
| Static/contract | Is AST/source/schema inspection the correct observable proof? |
| Component | Does the real owner object with only external dependencies faked prove the behavior? |
| In-process integration | Is a real RPC/SDK/servicer/interceptor round-trip required? |
| Live integration | Does correctness depend on Postgres/RLS, Redis, filesystem, process, migration, or restart semantics? |
| Cross-service | Must a producer → strict consumer → persistence/readback path be proven? |

Mark each level `required`, `covered-by:<test>`, or justified `N/A`. A strong
unit/component seam is not sufficient when the contract crosses a transport,
process, persistence, security-interceptor, or cross-service boundary.

Assign each integration test one primary owner: the component that owns the
inbound trigger, authorization decision, workflow, or durable state under test.
Cross-owner dependencies are consumers with `prove unchanged` or a dependent
gate. Edit a root integration test during its primary owner's phase; later
owners re-run it but do not rewrite it unless a new owner-impact row is opened.

### 2. Replace, then delete

For each weak cluster:

1. Identify the strongest existing public/composed seam test.
2. If absent, rewrite one test through the real seam, faking only unavailable
   external systems.
3. Preserve all unique accepted, denied, malformed, tenant, persistence,
   restart, cleanup, concurrency, and alternate-caller dimensions.
4. Delete every older partial/private/mock-only test whose complete observable
   contract is now subsumed.
5. Delete review-specific mutation probes once the current seam contract is
   covered. Do not retain reviewer history as permanent tests.
6. Record `removed test -> retained seam test -> preserved contract`.

Do not replace one weak test with many mutation-specific tests. Prefer one
table/parameterized seam test when dimensions share construction and lifecycle.

### 3. Type and split

- Reuse production Protocols, Pydantic models, TypedDicts, SDK payload helpers,
  and Core narrowing utilities.
- Construct real service/client/store objects and fake only external boundaries.
- Keep assertions and failure semantics local; extract only repeated coherent
  setup used by at least two tests.
- Preserve pytest identity, markers, fixture scope, teardown, collection, and
  package import behavior under root `--import-mode=importlib`.
- When aggregate collection conflicts with local `tests` packages, use an
  explicit owner-safe support namespace; verify both focused and aggregate
  collection before closure.

### 4. Validate and review each cluster

Run from repository root with the required quiet form:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <smallest-target> -q --tb=line
uv run ruff check <touched-paths>
uv run ruff format --check <touched-paths>
uv run basedpyright --project pyrightconfig.json --warnings <touched-python-paths>
git diff --check
```

Then run an independent Terra review for coverage loss, subsumption validity,
import collisions, state leakage, fixture drift, bypassed seams, and weakened
fail-closed assertions. The review must also challenge the integration-level
verdict and identify mocks that should move behind a real RPC/storage/process
boundary. Findings reopen the same owner cluster; do not create a new
historical test when the retained seam can absorb the contract.

After each cluster report:

- tests processed / owner remaining / global remaining;
- tests kept, rewritten, and removed;
- behavioral groups closed / owner groups remaining;
- production seam and replacement map;
- integration matrix and any strengthened integration test;
- focused tests, Ruff, BasedPyright, size, and review result.

### Owner reconciliation

At owner closure prove both equations:

```text
baseline test rows = KEEP + REWRITE + REMOVE
after nodeids = before nodeids - removed/replaced-old nodeids
                + retained-replacement nodeids + added nodeids
```

Every moved/reparameterized test has one lineage row. Duplicate lineage,
unexplained nodeid delta, missing baseline row, or an `UNCERTAIN` row blocks
closure. Parametrization may change nodeid count only with explicit case-level
mapping and no lost unique dimension.

## Root Integration Primary Owners

Foundation verifies this initial assignment from production callers and records
changes before edits:

| Primary owner | Root integration families |
| --- | --- |
| Core | runtime manifest, platform fixtures, service-health projection |
| CLI | local-supervisor process/smoke |
| Forge | document-source roundtrip |
| Brain | BrainCell/Synapse/UDB/blackboard/RLS/SDK-parity suites |
| Router | Router RPC, federated delivery, memory injection, PassByRef, runtime execution/evidence, real-LLM Router suites |
| Shield | Shield in-process gRPC |
| Worker | queue, Task DAG, memory synthesis, outcome observation |
| Root/Foundation | runbook publication; Core owns the cross-service aggregate |

An owner phase may edit only its assigned root integrations. Cross-service
dependencies are re-run as dependent gates; changing their ownership requires
an explicit ledger update and no concurrent writer.

## Exact Owner Gates

All commands run from repository root with `UV_CACHE_DIR=/tmp/contextunity-uv-cache`.
Each phase also runs touched-path Ruff, Ruff format, BasedPyright, size, and
`git diff --check`.

| Owner | Exact collect target | Exact final component target |
| --- | --- | --- |
| Foundation/root | `tests` | `tests` |
| Core | `packages/core/tests` | `packages/core/tests` |
| CLI | `packages/cli/tests` | `packages/cli/tests` |
| Forge | `services/forge/tests` | `services/forge/tests` |
| Brain | `services/brain/tests services/brain/benchmarks` | same |
| Router | `services/router/tests` | `services/router/tests` |
| Commerce | `tests` from `extensions/commerce`, plus the three explicit source `tests.py` paths listed in Phase 6 | `tests src/contextunity/commerce/catalogue/tests.py src/contextunity/commerce/core/tests.py src/contextunity/commerce/harvester/tests.py` from `extensions/commerce` after the entry blocker is closed |
| RAG | `extensions/rag/tests` | `extensions/rag/tests` |
| Spatial | `extensions/spatial/tests` | `extensions/spatial/tests` |
| Shield | `services/shield/tests` | `services/shield/tests` |
| Worker | `services/worker/tests` | `services/worker/tests` |

For a root-workspace row run `uv run --all-packages pytest <target>`. For
Commerce run `uv run --directory extensions/commerce pytest <target>`. Append
`--collect-only -q --strict-markers` for baseline artifacts or
`-q --tb=line --strict-markers` for final component gates.

When a row requires live Postgres/Redis/storage/migration evidence, use the
repository testing procedure and required named live gates from `TESTS.md` as
the final owner receipt. A green default suite with required skips is not an
owner closure.

Deterministic integration targets by owner:

| Owner | Exact integration targets | Live escalation trigger |
| --- | --- | --- |
| Core | `tests/integration_inproc/test_cross_service_inproc_grpc.py`, `tests/integration_inproc/test_platform_surface_fixtures.py`, `tests/integration_inproc/test_runtime_manifest_contract.py`, `tests/integration_inproc/test_service_health_projection.py` | Unconditionally run `python3 scripts/test_gate.py pre-push` at Core closure; add the named live gate from `TESTS.md` when a Core row requires live persistence/Redis/backend evidence |
| CLI | `tests/integration_inproc/test_local_supervisor_brain_smoke.py` | Real child-process/supervisor lifecycle claim |
| Forge | `tests/integration_inproc/test_forge_document_source_roundtrip.py` | Durable job/source persistence or filesystem claim |
| Brain | `tests/integration_inproc/test_brain_blackboard_inproc_grpc.py`, `tests/integration_inproc/test_brain_blackboard_platform_tool_inproc.py`, `tests/integration_inproc/test_braincell_canonical_surface_inproc.py`, `tests/integration_inproc/test_brain_local_postgres_sdk_parity.py`, `tests/integration_inproc/test_brain_read_bulkhead_inproc.py`, `tests/integration_inproc/test_brain_rls_tenant_isolation_live.py`, `tests/integration_inproc/test_brain_synapse_platform_tool_inproc.py`, `tests/integration_inproc/test_brain_synapses_inproc_grpc.py`, `tests/integration_inproc/test_brain_synapses_rls_tenant_isolation_live.py`, `tests/integration_inproc/test_brain_udb_inproc_grpc.py`, and `services/brain/tests/integration` | Any Postgres/RLS/migration/backend-parity row; run the Brain live gate from `TESTS.md` |
| Router | `tests/integration_inproc/test_router_inproc_grpc.py`, `tests/integration_inproc/test_federated_delivery_two_process.py`, `tests/integration_inproc/test_live_router_auto_extract.py`, `tests/integration_inproc/test_live_runtime_execution.py`, `tests/integration_inproc/test_live_runtime_latency.py`, `tests/integration_inproc/test_memory_injection_inproc.py`, `tests/integration_inproc/test_passbyref_platform_tool_inproc.py`, `tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py`, plus `services/router/tests/integration` | Redis checkpoint/registration, cross-process, or real-LLM row |
| Shield | `tests/integration_inproc/test_shield_inproc_grpc.py` | Shared Redis revocation or cross-process PKI row |
| Worker | `tests/integration_inproc/test_queue_inproc.py`, `tests/integration_inproc/test_task_dag_fanout_inproc.py`, `tests/integration_inproc/test_worker_inproc_grpc.py`, `tests/integration_inproc/test_memory_synthesis_observability_inproc.py`, `tests/integration_inproc/test_outcome_observation_roundtrip.py` | Temporal process/durability row |
| Root/Foundation | `tests/integration_inproc/test_phase4_runbook_publication_inproc.py` | Only an explicitly claimed root cross-process/live row |
| Commerce | `extensions/commerce/tests/test_orm_contracts.py`, `extensions/commerce/tests/test_taxonomy_production_boundary.py`, `extensions/commerce/tests/test_taxonomy_migration_postgres_live.py` | Taxonomy migration/Postgres row |
| RAG | `extensions/rag/tests/unit/test_postgres_session_store.py`, `extensions/rag/tests/unit/test_postgres_user_store.py`, `extensions/rag/tests/unit/api/test_settings.py`, `extensions/rag/tests/unit/api/test_settings_resolution.py` | Postgres multi-instance/store row |
| Spatial | `extensions/spatial/tests/test_package_contract.py` | No live lane unless an implemented runtime seam is discovered; otherwise explicit `N/A` |

## Ordered Owner Phases

Wave 1 executes Phase 1 (Core, with deferrals) only. Wave 2 executes Foundation
then Phases 2–9 on the rebased tree. Never start the next owner before the
current owner closes, except the recorded Core deferrals.

Status checklist semantics:

- **Type optimization** includes replace/delete, type hardening, and behavioral
  splitting where the remaining module exceeded the size cap.
- **Pass without Code Map** records the completed source/test refactor pass and
  its ordinary focused gates; it is not seam-closure evidence.
- **Pass with Code Map** requires a fresh Forge MCP Code Map owner/impact/seam
  audit against production callers and remains open for every item below.

### Foundation: Architecture and Cutover Integration Seams

- [x] Type optimization
- [x] Pass without Code Map
- [ ] Pass with Code Map

Wave 2 only, after rebase onto merged `phase5`. Do not start Foundation during
Wave 1. CU-489 and Forge both touch canonical cutover tests; inventory the
tree that actually lands, not the abandoned `5332dc09` splits.

Select placement by the real boundary and owner, not by the current directory
name. The active lanes are:

- `tests/contracts/` for fast static/schema/source contract guards;
- `tests/integration_inproc/` for real `grpc.aio` servers, production
  servicers/interceptors, and real SDK clients with external dependencies faked
  behind the service boundary;
- owner integration paths such as `services/brain/tests/integration/` for
  SQLite/Postgres/storage/migration behavior;
- `tests/integration/` with marker `integration` when a cross-process or
  repository-level integration belongs there and uses production boundaries;
- live lanes for Postgres/RLS, Redis, filesystem, process, restart, and
  deployment semantics.

Refactor these two monoliths first:

- `tests/test_architecture_conformance.py` (1,729 lines, 40 tests),
- `tests/test_canonical_document_cutover.py` (1,406 lines, 40 tests).

These 80 source-defined tests currently collect as **108 pytest nodeids** due
to parametrization. Track both measures: source-qualified functions for
lineage/removal and collected nodeids for runtime gate parity.

Do not mechanically move either whole file. Do not restore stash split files
as a starting point. At Wave 2 entry, measure the monoliths and any split
files that CU-489/Forge actually landed. Name overlap is only a candidate map,
not proof of equivalent construction, markers, negative behavior, persistence,
or cleanup. Use the repository split parity tool plus direct assertion/source
comparison before deleting either copy. Pass `--before` as the Wave 2 rebase
parent SHA, never `5332dc09`.

Run the mechanical parity guard from repository root for each monolith, with
`--before` set to that SHA:

```bash
uv run python .agents/skills/contextunity-acdd/scripts/verify_split_parity.py \
  --before <wave2-parent-sha> \
  --source tests/test_architecture_conformance.py \
  --target tests/contracts \
  --root .
uv run python .agents/skills/contextunity-acdd/scripts/verify_split_parity.py \
  --before <wave2-parent-sha> \
  --source tests/test_canonical_document_cutover.py \
  --target tests/contracts \
  --target tests/integration_inproc \
  --target services/brain/tests/integration \
  --root .
```

The target universe above is fixed. If a test belongs outside those targets,
stop planning that Foundation cluster and amend this plan before edits; do not
silently widen parity scope. Any intentional body/signature/decorator rewrite
uses the verifier's exact `--approved-*` option and one ledger row explaining
why behavioral equivalence is replaced by stronger seam evidence.

For every monolith test:

1. Classify its actual evidence type: static contract, owner component,
   in-process RPC, live storage/process, or cross-service.
2. Map exact observable behavior to an existing replacement test where one
   exists; remove duplicate copies rather than keeping both.
3. Keep AST/source/dependency-direction checks as focused contract modules under
   `tests/contracts/` (or an equally explicit root contract package), not as
   runtime integration evidence.
4. Move direct signing/config/model helper checks to the owning Core/Router
   suites unless they uniquely prove a cross-owner contract.
5. Rewrite real RPC/auth/compiler behavior through
   `tests/integration_inproc/` using production servicers/interceptors and real
   SDK clients.
6. Move SQLite lifecycle/schema behavior to the Brain-owned integration lane;
   add Postgres/RLS/live evidence where the contract claims backend, migration,
   persistence, restart, or tenant parity.
7. Keep Ansible/Compose/credential/source-shape assertions as deployment
   contracts only when the observable is the rendered/configured artifact.
   When a claim concerns process quiescence, writer shutdown, migration order,
   credential rotation, or restart convergence, strengthen it with the
   appropriate process/live integration rather than source-string inspection.
   Do not silently require or execute a production host deployment: a real
   Ansible/Compose/systemd lane needs explicit authorization and isolated
   infrastructure. Until such a lane is authorized, label those checks
   `contract-only` and narrow their claims to rendered/task ordering. Runtime
   convergence is explicitly outside this task's accepted claims, not deferred
   evidence for Foundation closure.
8. Delete both original monoliths only after split parity, replacement maps,
   aggregate collection, integration gates, and Terra review pass.

Before deleting `tests/test_architecture_conformance.py`, update every direct
consumer to the new contract suite paths in the same foundation cluster:

- `.github/workflows/ci.yml` root-test command;
- `scripts/test_gate.py`;
- `packages/core/AGENTS.md` architecture command;
- `docs/architecture/type-boundaries.md`;
- `docs/architecture/code-quality.md`;
- test READMEs and any existing skill/add-on commands that reference the old
  paths.

Search again for both monolith paths after migration. A residual executable or
documented command referencing either deleted file blocks foundation closure.

Foundation closure produces the canonical integration-seam matrix template
used by every later owner and reports the delta from the 80 monolith tests:
retained contracts, rewritten integrations, owner-moved tests, and removed
duplicates.

Real Ansible/Compose/systemd deployment is explicitly out of scope for this
refactor. Do not run against production or shared hosts and do not build a new
deployment harness here. Deployment tests may prove only repository-controlled
rendering, ordering, inventory shape, command construction, redaction, and
fail-closed preconditions. Record rollout/quiescence/restart convergence as
contract-only or deferred live evidence; never present it as runtime proof.

Foundation validation must include, at minimum:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest tests/contracts -q --tb=line --strict-markers
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest tests/integration_inproc -q --tb=line --strict-markers
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <affected-owner-integration-paths> -q --tb=line --strict-markers
uv run ruff check tests tests_support <affected-owner-test-paths>
uv run ruff format --check tests tests_support <affected-owner-test-paths>
uv run basedpyright --project pyrightconfig.json --warnings \
  tests tests_support <affected-owner-test-paths>
git diff --check
```

Run live storage/process lanes only for scenarios marked `required`; skipped,
unavailable, or deferred required evidence blocks owner and final closure.
Contract-only deployment checks never satisfy runtime claims, and this plan
makes no deployment-runtime claim. After deleting monoliths,
run root aggregate collection from CI's exact path set and verify no duplicate
qualified test IDs or stale path references remain.

### Phase 1: Core

- [ ] Post-rebase inventory and ledger reconciliation
- [ ] Post-rebase replace/delete and type refactor
- [ ] Post-rebase full suite, required lanes, and independent review

Wave 1. Scope current `packages/core/tests` except the deferred files listed
in Delivery Waves. Prioritize shared contracts: payload/types, security
(except permission-profile overlap), gRPC metadata/errors/health,
discovery/Redis, service health, SDK/bootstrap/tools, manifest, and
exceptions. Split any module still over 800 lines **after** replace/delete,
by public contract, not by line count.

Do not create the abandoned split filenames unless replace/delete on current
HEAD produces them. First cluster: collect-only on current HEAD, repair
whatever import errors exist now (likely root `tests_support` under
package-local pytest), then freeze the baseline.

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest packages/core/tests --collect-only -q --strict-markers
```

Only after zero collection errors freeze `core-tests.before.txt` and
`core-cases.before.txt`. Unique test count after each cluster must not rise
without justified `added` rows.

Wave 1 may close Core except deferred files and a recorded rebase follow-up
for `cell_source` / `search_cells` / permissions production diffs. Full Core
closure (including deferred files and Core-owned root inproc gates) is Wave 2.

### Phase 2: CLI

- [ ] Type optimization
- [ ] Pass without Code Map
- [ ] Pass with Code Map

Wave 2. Forge rewrites local MCP/supervisor; do not start CLI on pre-merge
HEAD. Scope all 196 tests. Audit command ingress, target/config resolution, local MCP
and supervisor lifecycle, process cleanup, migration orchestration, and SDK
delegation. Keep CLI thin: tests must not encode service business logic. Run the
complete CLI suite and CLI-owned supervisor/process integration seams before
closure.

### Phase 3: Forge

- [ ] Type optimization
- [ ] Pass without Code Map
- [ ] Pass with Code Map

Wave 2. Re-measure sizes at entry; the landing Forge branch rewrites this
suite. Do not split the pre-merge files. Scope the post-rebase Forge tests.
Split and consolidate modules still over 800 lines after replace/delete.
Orientation from the pre-merge tree (re-measure):

- `test_workspace_mcp.py`,
- `test_code_map_parity.py`,
- `test_documentation_jobs.py`.

Use durable job repository, MCP auth, documentation queue, and Code Map
composition seams. Preserve revision fencing, leases, retries, cleanup,
bounded results, and fail-closed source handling. Run Forge-owned source
roundtrip integration tests and the complete Forge suite.

### Phase 4: Brain

- [ ] Type optimization
- [ ] Pass without Code Map
- [ ] Pass with Code Map

Wave 2. CU-489 adds graph-enrichment tests; Forge touches lifecycle/search.
Re-inventory after rebase. Scope 782 tests plus 6 benchmark tests (re-count).
Split:

- `test_backend_contract_parity.py` (2,618 lines),
- `integration/test_cell_source_lifecycle_migration_live.py` (1,140 lines).

Audit RPC handlers, payload parsing, tenant/project authorization, SQLite and
Postgres parity, RLS, lifecycle/migration, trace/evidence, graph/CellEdge,
knowledge, conversation, cleanup, corruption, and benchmark assertions. Direct
source is mandatory for excluded integration scope. Use live Postgres gates for
storage/RLS/migration clusters; do not claim backend parity from SQLite alone.

### Phase 5: Router

- [ ] Type optimization
- [ ] Pass without Code Map
- [ ] Pass with Code Map

Wave 2. Forge touches Router evidence/trace tests; re-inventory after rebase.
Scope all 1,593 tests. Split
`models/test_invocation_gateway.py` (1,169 lines). Audit manifest registration,
RPC ingress, token attenuation, compiler/executor, model gateway/streaming,
tools, evidence/trace, cleanup, and integration paths. Direct-read excluded
integration and `unit/tools` scopes. Preserve project identity and tenant scope
as separate controls. Run complete Router suite.

Entry cluster: repair the six files that import
`services.router.tests...` support/plugins under Router's package-local pytest
root:

- `services/router/tests/unit/cortex/test_auto_extract_gate_and_dedup.py`
- `services/router/tests/unit/cortex/test_auto_extract_policy_and_manifest.py`
- `services/router/tests/unit/cortex/test_auto_extract_runtime.py`
- `services/router/tests/unit/cortex/test_auto_extract_security_and_evidence.py`
- `services/router/tests/unit/test_stream_executors.py`
- `services/router/tests/unit/test_stream_ready_tools_validation.py`

Verify:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/router/tests --collect-only -q --strict-markers
```

Only after zero collection errors freeze `router-nodeids.before.txt`.

### Phase 6: Extensions

- [ ] Post-rebase inventory and separate owner ledgers
- [ ] Post-rebase Commerce, RAG, and Spatial refactor
- [ ] Post-rebase suites, required live lanes, and independent review

Process extension owners separately in this order: Commerce, RAG, Spatial.
Never create cross-extension support modules. For Commerce include Django ORM,
import/runtime typing, harvester/PIM, and transaction seams; direct-read graph
excluded migrations/templates/scripts when a test depends on them. For RAG
cover API auth/CSRF/settings/chat/stream seams. For Spatial classify the small
scaffold honestly and avoid manufacturing coverage for unimplemented behavior.

Commerce entry cluster must run both discovery modes:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --directory extensions/commerce pytest tests --collect-only -q --strict-markers
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --directory extensions/commerce pytest \
  src/contextunity/commerce/catalogue/tests.py \
  src/contextunity/commerce/core/tests.py \
  src/contextunity/commerce/harvester/tests.py \
  --collect-only -q --strict-markers
```

The second command currently collects 10 tests and fails catalogue collection
on a stale Oscar model import. Repair/migrate/remove these 14 source-defined
tests before freezing the Commerce baseline; do not silently exclude them.

### Phase 7: Shield

- [ ] Post-rebase inventory and ledger reconciliation
- [ ] Post-rebase replace/delete and type refactor
- [ ] Post-rebase full suite, required lanes, and independent review

Scope all 295 tests. Audit public interceptor, policy, tenant/project scope,
delegation, PKI/revocation/TTL, middleware, secret, and audit seams. Preserve
every unique fail-closed security contour; remove private/map-shaped tests only
after public RPC/interceptor coverage subsumes them. Run Shield suite and Core
security boundary guards.

### Phase 8: Worker

- [ ] Post-rebase inventory and ledger reconciliation
- [ ] Post-rebase replace/delete and type refactor
- [ ] Post-rebase full suite, required lanes, and independent review

Scope all 150 tests. Audit public job/workflow entry, memory synthesis,
retention/pruning, DLQ/observer evidence, tenant/project authorization,
idempotency, retries, cancellation, and cleanup. Keep Temporal/live boundaries
distinct from in-process Huey/unit evidence. Run complete Worker suite.

### Phase 9: Root Contracts and Architecture

- [x] Type optimization
- [x] Pass without Code Map
- [ ] Pass with Code Map

Scope all remaining root tests after the foundation relocation. Root tests own
cross-package contracts and integration seams only. Delete assertions duplicated
by owner suites unless they uniquely prove architecture, dependency direction,
generated/canonical cutover, aggregate collection, real RPC/process/storage, or
cross-service behavior. Use shared `tests_support` only for genuinely
cross-owner contracts. Review all existing `tests/integration_inproc` tests
against the owner integration matrices, strengthen weak metadata/in-memory
tests, and place any new cross-process/root integration according to its real
boundary and owner. Run the complete root contract/inproc/integration/live
lanes and aggregate collection of all package/service suites.

Do not re-count Foundation baseline rows during Phase 9. Phase 9 re-validates
their aggregate integration relationships but records only newly discovered
gaps as `added` ledger rows.

## Final Repository Gates

After Wave 2 Foundation and all nine owner phases close:

1. Confirm no `UNCERTAIN` verdicts and no test module over 800 lines.
2. Confirm every behavioral seam has an integration-level verdict and every
   required integration path has current evidence.
3. Run global Ruff format/check and full BasedPyright `0/0`.
4. Run aggregate root/package/service/extension suites in the repository's
   required quiet form; use live Postgres lanes where required.
5. Run architecture/type-boundary guards and `git diff --check`.
6. Run one final Terra branch review focused on cross-owner support leakage,
   import-mode collection, lost fail-closed dimensions, and obsolete tests.
7. Run `./scripts/collect-llm-context.sh` and the repository handoff procedure.
8. Report final baseline delta: retained, rewritten, removed, modules, groups,
   owner counts, and test totals.
9. Only then inspect branch/remote status and ask for explicit confirmation of
   the final push and any soft reset. If authorized, define the reset target by
   exact SHA; never infer “all commits” from the branch name.

## Completion Criteria

The task is complete only when Wave 1 and Wave 2 are both closed: every one of
the filename-eligible baseline test functions (re-counted after the Wave 2
rebase) and 14 Commerce non-default-collected tests has a final verdict,
both root
monoliths are deleted after evidence-aware decomposition, every required
integration level is covered, every owner phase passes its full suite/static/
review gates, Foundation passes its contract/integration/static/review gates,
all weak tests subsumed by stronger seams are removed, no changed
test module exceeds 800 lines, aggregate collection succeeds, and final Git
operations are handled separately with explicit authorization.

Wave 1 Core-without-deferrals is a checkpoint, not completion.
