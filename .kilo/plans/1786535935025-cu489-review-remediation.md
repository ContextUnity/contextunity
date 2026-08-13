# CU-489 Comprehensive Review Remediation Plan

## Authority And Current State

- Frozen CU-489 Contract fingerprint:
  `da85f19bd6927ec52d800e18247a37bf2d6981d58404f628a4b5ffed96ddce99`.
- Governing task:
  `/home/oleksii/ContextUnity/planner/contextunity/roadmap/phase-05/tasks/revision-bound-document-graph-enrichment.md`.
- Reviewed implementation commit:
  `c2a926f1702d14d2d84a295e4365c6d0be84fd7d`.
- Comparison baseline:
  `99a196e72c0cdfc2c79fed0e6471825032508fc7`.
- Current worktree contains intentional CU-489 remediation plus unrelated formatter
  changes left by a failed repository hook. Preserve all unrelated changes and
  stage only the explicit CU-489 write-set.
- CU-488 expands Code Map/MCP behavior. Until that work is rebased, missing or
  stale Forge Code Map evidence is recorded as degraded architecture evidence,
  not as permission to infer absence. Use current codebase-memory graph plus
  direct source reads for metadata-changed and excluded paths.
- The commit remains one CU-489 commit. Amendment requires explicit user approval.
- Do not push.

## Explicit Reader Decision

The user selected **defer consumer**.

- CU-489 retains `CurrentDocumentGraphReader` and the SQLite/PostgreSQL private
  current-or-unavailable storage contract.
- CU-489 adds no public gRPC, SDK, CLI, MCP, generic retrieval, Router, Worker,
  Forge, BrainEngram, or Graph-First consumer.
- The independent contract seam must prove real accepted-current publication and
  private storage readback on both backends.
- The first production consumer is explicitly deferred to the already named
  BrainEngram/Graph-First successor. This is an authorized task-specific
  exception to the generic production-caller DoD, not evidence that a consumer
  already exists.
- Do not remove the reader and do not invent an internal product behavior merely
  to satisfy a structural caller check.

## Proof And Review Policy

- Proof policy remains `deferred-final-test`.
- Production builders must not write or weaken tests.
- Each settled production seam receives an independent read-only review before
  late test authoring.
- Review agents must have verified `openai/gpt-5.6-terra` provenance. A session
  agent running Sol must be labelled provisional and cannot satisfy review.
- After all production reviews converge, the independent configured Luna
  test-author loads `test-contract-seam`, then `test-suite-refactor` only when
  existing suites require safe splitting or shared fixture extraction.
- Reviewers never write tests. Test authors never repair production; a test that
  exposes a production defect returns the cluster to its builder and invalidates
  affected review evidence.

## Cumulative Finding Ledger

### Already Repaired In The Current Worktree

| ID | Origin | Canonical owner | Current disposition |
|---|---|---|---|
| `F01` PostgreSQL publication used ownerless/wildcard RLS | incomplete remediation | PostgreSQL publication | production repair present; test/re-review pending |
| `F02` SQLite did not revalidate owner/visibility/scope in transaction | pre-existing missed | SQLite publication | production repair present; test/re-review pending |
| `F03` PostgreSQL expired lease did not consume retry attempt | pre-existing missed | PostgreSQL ledger | production repair present; test/re-review pending |
| `F04` raw SQLite/Psycopg storage errors escaped | pre-existing missed | backend ledger boundaries | production repair present; test/re-review pending |
| `F05` Psycopg `ProgrammingError` was normalized as outage | introduced regression | PostgreSQL error adapter | production repair present; test/re-review pending |
| `F06` generic transition could write `published` | pre-existing missed | transition model + both stores | production repair present; test/re-review pending |
| `F07` runner repeated the terminal `published` CAS | pre-existing missed | publication transaction/runner | production repair present; test/re-review pending |
| `F08` SQLite partial connection initialization leaked | pre-existing missed | SQLite connection owner | production repair present; test/re-review pending |
| `F09` runtime validator expected legacy error-code length check | pre-existing missed | PostgreSQL schema validator | production repair present; test/re-review pending |
| `F10` head ACL omitted `source_revision_id` update | pre-existing missed | migration/fresh ACL | production repair present; test/re-review pending |

These rows remain `unresolved` for lifecycle closure until their cluster receives
boundary regressions, mutation evidence, Terra review, and required gates.

### Open Unique Findings

| ID | Severity | Origin | Owner cluster | Claim |
|---|---:|---|---|---|
| `S1` | P0 | pre-existing missed | schema | batch-cell/edge constraint counts are `5/6`, but exact definitions contain `4/5`; valid 0034 startup fails |
| `S2` | P2 | pre-existing missed | schema | batch index validation checks names/counts, not exact definitions and physical flags |
| `S3` | P2 | pre-existing missed | schema | jobs ACL expected rows differ under role-as-table-owner topology |
| `S4` | High | pre-existing missed | schema/purge authority | jobs have DELETE privilege but no restrictive source-purge guard |
| `P1` | Medium | pre-existing missed | publication/lease | PostgreSQL publication does not compare lease tenant/source/revision with snapshot |
| `P2` | Medium | pre-existing missed | publication/lease | standalone PostgreSQL invalid retry limit returns `LeaseLost`, unlike all equivalent paths |
| `R1` | P1 | introduced regression | runner lifecycle | bounded stop can return while runner remains live and gRPC drain continues |
| `R2` | P2 | incomplete remediation | runner lifecycle | sibling failures that occur during cancellation are discarded |
| `R3` | P2 | pre-existing missed | local lifecycle | double start or start-after-stop can orphan tasks |
| `G1` | Medium | pre-existing missed | purge aggregate | graph Cells/edges/revisions can be counted twice in the physical purge bound |
| `C1` | architectural | pre-existing missed | private reader | no current production consumer; explicitly deferred by user decision |

### Duplicates And Dismissals

| Raw claim | Disposition | Evidence |
|---|---|---|
| shutdown can wait forever | duplicate of `R1` | bounded wait exists; residual is ownership loss after timeout |
| background runner can die silently | superseded by `R1/R2` | supervision exists; residuals are shutdown ordering and failure preservation |
| SQLite vector rows alone violate backend parity | dismissed with evidence | vector rows are distinct physical SQLite rows and belong in its purge bound |
| mapping row plus target row is inherently double-counted | dismissed with evidence | they are distinct physical rows; only overlap of the same table/row is invalid |
| reader must gain a new public/runtime consumer in CU-489 | plan-deferred with guard | public surfaces and BrainEngram/Graph-First consumers are explicitly out of scope |

## Owner And Runtime Matrix

| Cluster | Canonical owners | Production callers | Persisted/runtime surfaces | Post-fix invariant |
|---|---|---|---|---|
| A. PostgreSQL schema and ACL | migration 0034; `postgres/schema.py`; `PostgresStoreBase.ensure_schema` | `service.server.serve` | constraints, indexes, RLS, policies, table/column ACL | migrated, fresh, runtime SQL, and startup validator describe exactly one schema |
| B. Publication and lease | transition model; SQLite/PostgreSQL graph stores; publication port | runner `_run_claim` | job lease, derived Cells, CellEdges, batch/mappings/head, published state | snapshot, lease, locked job, source authority, and batch identity match in one transaction |
| C. Runner and service lifecycle | runner; production server; local server | `serve`; CLI/local supervisor | in-memory tasks plus durable claim/publication effects | shutdown retains ownership until all mutators stop; every concurrent failure remains observable |
| D. Purge aggregate | SQLite/PostgreSQL source lifecycle stores | source delete/purge handler | graph aggregate, source rows, Cells, edges, receipts, vectors | bound counts each physical row that will be deleted exactly once |
| E. Private reader | reader port; both document-graph stores | no current consumer by explicit defer | source/head/job/batch/mappings/Cells/edges | real storage readback returns current or unavailable only; consumer remains successor-owned |

## Execution DAG

```text
A schema/ACL ───────────────┐
B publication/lease ────────┼─> implementation convergence review
C runner lifecycle ─────────┤
D purge inventory ──────────┤
E reader defer/readback ─────┘
             │
             v
independent Luna contract-seam tests
             │
             v
test-only independent review
             │
             v
live/compositional/static/release gates
             │
             v
single commit amend + final Terra full-scope review
```

Clusters A-D may be implemented in parallel only with exclusive write-sets.
Review each cluster immediately after its production builder completes. Do not
start late tests until all material production findings are closed.

## Cluster A: Canonical PostgreSQL Schema And ACL

### Exclusive Production Write-Set

- `services/brain/migrations/versions/0034_document_graph_strict_fail_closed.py`
- `services/brain/src/contextunity/brain/storage/postgres/schema.py`

### Required Repair

1. Replace incorrect constraint counts with the exact `7/4/5/2` matrix or remove
   redundant count checks in favor of exact catalog-array equality.
2. Validate every batch/head index using exact normalized `pg_get_indexdef`,
   `indisunique`, `indisvalid`, `indisready`, and `indislive`; include predicates
   and access method in the exact definition.
3. Make ACL expectations independent of accidental role/table-owner topology.
   The migration roles are NOLOGIN execution roles and must not own graph tables;
   startup must either reject that topology explicitly or compare the exact
   migration-produced ACL consistently. Do not silently omit expected grants.
4. Add `graph_enrichment_jobs_purge_delete_guard` as a restrictive DELETE policy
   in migration and fresh DDL, and require it in startup validation.
5. Preserve exact closed error enum, forced tenant RLS, immutable batch triggers,
   no column ACL on jobs, and exact heads UPDATE columns.

### Mutation Matrix

- constraint name/type/definition/validation flag/count;
- index name/columns/order/uniqueness/access method/predicate/valid/ready/live;
- missing, extra, widened, PUBLIC, unexpected-role, and owner-role table ACL;
- missing/extra/widened column ACL;
- RLS disabled or not forced;
- tenant policy expression or command changed;
- purge policy absent/permissive/wrong command/wrong guard;
- immutable trigger missing/disabled/wrong function/security-definer;
- error enum missing/extra/legacy length-only.

### Seam Review

Run one read-only Terra review limited to migration/fresh/startup parity after the
production patch. A PASS requires direct migration source inspection because the
migration directory is excluded from graph indexing.

## Cluster B: Publication, Lease, Retry, And Storage Errors

### Exclusive Production Write-Set

- `services/brain/src/contextunity/brain/graph_enrichment/_models.py`
- `services/brain/src/contextunity/brain/storage/sqlite/connection.py`
- `services/brain/src/contextunity/brain/storage/sqlite/graph_enrichment.py`
- `services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py`

### Required Repair

1. Before PostgreSQL connection acquisition, reject any lease whose tenant,
   source, or revision differs from the snapshot, matching SQLite.
2. Return `GraphEnrichmentRetryExhausted` for invalid retry limits in every
   standalone and caller-owned transactional enqueue path.
3. Keep the current transaction-local authority revalidation, retry accounting,
   typed backend-error translation, programming-error visibility, connection
   cleanup, and publication-only terminal state.
4. Remove unreachable `published` members from local lease-clearing sets after
   the backend guard; retain defense in depth against `model_copy` and
   `model_construct` bypasses.

### Mutation Matrix

- lease tenant/source/revision/job/claimant/epoch/state/expiry;
- snapshot tenant/source/revision/owner/visibility/scope/state/current head;
- retry limits `-1/0/1/3/4` on four enqueue variants;
- expired claimed/publishing jobs at attempts `0/1/3`;
- generic `published` via normal validation, `model_copy`, and `model_construct`;
- SQLite operational/data/programming/cancellation plus rollback/close failures;
- PostgreSQL pool/query/programming/cancellation failures;
- failures after derived Cells, edges, batch mappings, head, and terminal CAS;
- no residual graph rows and prior head unchanged after rollback.

### Seam Review

Run one read-only Terra review covering both backends, model bypasses, RLS,
lease identity, rollback, error preservation, and retry parity.

## Cluster C: Structured Runner And Service Lifecycle

### Exclusive Production Write-Set

- `services/brain/src/contextunity/brain/graph_enrichment/runner.py`
- `services/brain/src/contextunity/brain/service/server.py`
- `services/brain/src/contextunity/brain/service/local.py`

### Required Repair

1. Replace manual FIRST_COMPLETED failure collection with structured task
   ownership that cancels and awaits every sibling and preserves failures raised
   during cancellation. Do not discard `gather(..., return_exceptions=True)`
   results.
2. A shutdown timeout must not release task ownership or continue gRPC drain
   while the runner may still mutate. If cancellation is ignored, fail closed
   while retaining and observing the task until process/service termination;
   never set the local task reference to `None` while it is live.
3. Add an explicit local lifecycle state machine. Reject double start and
   start-after-stop; no implicit restart policy.
4. Preserve expected `BrainStorageError` continuity, cancellation propagation,
   programming-defect visibility, stop-before-drain ordering, cleanup breadth,
   child-task ownership, and simultaneous failure aggregation.

### Mutation Matrix

- one claim fails; two claims fail before/after cancellation;
- sibling ignores cancellation or fails during cancellation;
- claim acquisition outage for one tenant and later tenant success;
- parent cancellation during sweep, stop, and gRPC wait;
- runner normal unexpected exit, programming defect, storage outage;
- shutdown failure plus runner failure plus child cancellation;
- cooperative stop, delayed stop, ignored cancellation;
- double start, start after stop, repeated stop;
- gRPC termination first versus runner termination first;
- no post-shutdown claim or publication begins.

### Seam Review

Run one read-only Terra review across runner, production server, local server,
`graceful_shutdown`, and CLI/local supervisor callers. No test changes during
review.

## Cluster D: Exact Physical Purge Inventory

### Exclusive Production Write-Set

- `services/brain/src/contextunity/brain/storage/sqlite/source_lifecycle.py`
- `services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle.py`

### Required Repair

1. Define the purge bound as the number of distinct physical rows that the
   transaction will delete.
2. Build disjoint row inventories or subtract overlaps so graph-derived Cells,
   CellEdges, and edge revisions are not counted in both graph-specific and
   general source-edge sets.
3. Keep mapping rows, target rows, replay receipts, and SQLite vector rows as
   separate physical rows.
4. Keep the deletion set and preflight count derived from the same canonical
   selectors so they cannot drift.
5. Preserve child-first deletion, tenant/source scope, bounded receipt parsing,
   and full rollback.

### Mutation Matrix

- no graph; one graph; multiple batches for one revision;
- graph-derived Cell also source-owned;
- graph edge also selected through source endpoint CTE;
- multiple mappings reference one Cell/edge/revision;
- replay command/ingestion refers to source Cells;
- SQLite vector row present/absent;
- unrelated source and tenant rows;
- exact bound `N-1/N/N+1`;
- mid-purge failure and transaction rollback.

### Seam Review

Run one read-only Terra review comparing the counted physical sets with the
actual DELETE statements on both backends.

## Cluster E: Private Reader Defer And Readback

### Production Treatment

- No production code change solely to manufacture a caller.
- Verify both storage readers remain composed into their stores and enforce
  concrete user, source currentness, published job, exact head/batch/mapping,
  visibility/scope/provenance, and non-oracular `GraphUnavailable` behavior.
- Record the explicit successor dependency in Planner/handoff evidence.

### Mutation Matrix For Late Tests

- current published graph;
- missing head/batch/job/mapping;
- job not published;
- stale source revision or inactive/deleted/purged source;
- owner/visibility/scope mismatch;
- malformed canonical bytes or digest;
- wrong tenant/user and wildcard/system principal;
- backend outage versus cancellation;
- post-purge unavailable.

## Implementation Convergence Gate

Before late test authoring:

1. Every open production finding has one source-backed disposition.
2. Each cluster review is terminal and produced by a verified Terra model.
3. No later round is dominated by incomplete remediation of the same owner.
4. Static checks pass on changed production files.
5. Existing focused tests may be run diagnostically, but no new test evidence is
   claimed yet.
6. Record the settled production revision/diff and exact test-author write-set.

If any Terra review finds a new owner-cluster decision not already authorized,
stop and request authority instead of implementing reviewer preference.

## Independent Deferred Contract-Seam Tests

After convergence, launch the independent Luna-bound test author with
`test-contract-seam`. Load `test-suite-refactor` only if existing test modules
must be split or shared fixtures reused. The test author may write only tests,
fixtures, and the evidence map.

### Test Write-Set

Prefer existing suites and support modules:

- `services/brain/tests/unit/test_graph_enrichment_runner.py`
- `services/brain/tests/unit/test_document_graph_publication.py`
- `services/brain/tests/integration/test_document_graph_migration_contract.py`
- `services/brain/tests/integration/test_document_graph_postgres_rls.py`
- `services/brain/tests/test_backend_contract_parity.py`
- one new focused contract-seam module only if no existing module can own the
  complete accepted-current-to-readback path without exceeding 800 lines.

### Required Contract Seams

1. `0032 → 0033 → 0034 → production ensure_schema` in live PostgreSQL.
2. Exact schema mutation tests for constraints, indexes, RLS, policies, table
   ACL, column ACL, purge guard, and error enum.
3. Accepted-current source → enqueue → claim → snapshot → extract → publish →
   private readback on SQLite and live PostgreSQL.
4. Owner/currentness/lease races and zero partial publication.
5. Retry/reaper matrix at limits `0/1/3` on both backends.
6. Backend error, cleanup error, programming error, and cancellation boundaries.
7. Structured runner/service shutdown and simultaneous failure preservation.
8. Exact physical purge count at `N-1/N/N+1`, full cleanup, and rollback.
9. Reader current/unavailable matrix without a public consumer.

Every seam names a plausible mutation and demonstrates that the test rejects it.
Post-implementation tests must not claim historical red evidence; sensitivity is
shown through controlled mutation/fault injection.

## Test-Only Review

After test authoring, run an independent read-only review of the test-only diff.
It checks production seam reachability, backend realism, fixture scope, mutation
sensitivity, no mocks-only proof, no implementation-shape assertions, no lost
coverage, and no production edits by the test author.

If a late test reveals a production defect:

1. preserve the failing test;
2. return the defect to the owning production cluster;
3. rerun that cluster's static/focused gates and Terra implementation review;
4. then revalidate and re-review the test-only diff.

## Verification Ladder

Use repository commands exactly, from the ContextUnity Git root, with
`UV_CACHE_DIR=/tmp/contextunity-uv-cache`, `uv run --all-packages`, `-q`, and
`--tb=line`.

1. Focused node/file tests for each settled cluster.
2. Brain Ruff and formatter checks for all changed production/test files.
3. Brain BasedPyright with zero errors and warnings.
4. CU-489 component and backend-parity suites.
5. Live PostgreSQL migration/RLS/publication/purge suite with
   `BRAIN_TEST_DSN=postgresql://contextunity:contextunity_dev@127.0.0.1:5432/contextunity`.
6. One non-xdist randomized affected-suite process; record seed on failure.
7. `git diff --check`.
8. `CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push`; the outer hook must pass and no
   required live test may skip.

The previous `quality-gate` baseline failures outside CU-489 do not authorize
silently skipping the final gate. If they remain, record exact unrelated paths
and request a fresh explicit exception before amendment.

## Commit And Final Review

1. Inspect staged and unstaged changes; stage only the complete CU-489 write-set.
2. Obtain explicit approval before amending `c2a926f1`.
3. Amend once so the task remains one commit.
4. Verify the new SHA and clean CU-489 index; unrelated formatter changes may
   remain unstaged and must be excluded from review.
5. Run one full-scope independent Terra review on the immutable amended SHA
   against `99a196e7`, with the cumulative ledger and cluster receipts.
6. Do not run Pi. Use session subagents with verified Terra model provenance.
7. Do not push.

## Closure Receipts

Create one receipt per cluster with:

```text
finding IDs
origin and disposition
canonical owner
post-fix invariant
plan invariant → owner → production consumer/deferred successor → persisted evidence → regression
affected paths/backends/modes
mutation and sensitivity evidence
production-path evidence
residual structural scan
impact/dependent evidence
focused/live/static/release gates
remaining risk or explicit defer
```

## Completion Conditions

- All open findings have evidence-backed dispositions; no raw finding is lost.
- Schema, publication, runner, purge, and reader matrices are complete.
- Every production cluster has a terminal verified Terra review.
- Independent Luna test author worked only after production convergence.
- Test-only review is clean.
- Live PostgreSQL migration, ACL/RLS, publication, reader, retry, rollback, and
  purge tests pass with no required skips.
- Exact live pre-push gate passes or an explicit user-authorized external
  baseline exception is recorded.
- One amended CU-489 commit contains the complete task and no unrelated paths.
- Final full-scope Terra review passes on the amended SHA.
- Planner/handoff records the reader-consumer defer, CU-488 Code Map dependency,
  exact receipts, and empty implementation blockers.
- No push occurs without explicit approval.
