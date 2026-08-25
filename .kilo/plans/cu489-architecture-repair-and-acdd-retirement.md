# CU-489 Architecture Repair and ACDD Retirement Plan

## Purpose

Close CU-489 from a clean `phase5` baseline without reopening or depending on
the legacy ACDD lifecycle. The approved architecture plan is the sole design
boundary. Implementation uses one direct Terra builder that writes production
code and tests, independent read-only Terra reviews, repository gates, and an
evidence-backed handoff.

This plan also retires ACDD as an active ContextUnity and Planner workflow while
preserving reusable engineering guidance, historical audit evidence, and direct
code/review subagents.

## Settled Decisions

1. Delete the complete tracked `contextunity/.acdd/` tree after migrating its
   reusable guidance and tooling to ordinary docs, scripts, tests, and owning
   repository skills.
2. Delete the compatibility skill
   `contextunity/.agents/skills/contextunity-acdd/` after replacing every active
   dependency.
3. Remove ACDD routing from root and all package/service `AGENTS.md` files.
4. Add `"plugin": []` to `contextunity/.kilo/kilo.json` so inherited external
   plugins, including `acdd-kilo`, are disabled for ContextUnity. Kilo's bundled
   default plugins may remain when injected after project configuration. MCP and
   direct agents remain configured separately.
5. Retire ACDD requirements globally in Planner for active/new ContextUnity
   work. Closed historical tasks are not mass-rewritten.
6. Move Planner `.acdd/artifacts/**` to a neutral historical archive marked
   non-authoritative. Delete executable Planner ACDD templates, prompts,
   validators, workflows, and active receipt bindings after migrating reusable
   planning rules.
7. Use one repository-owned Terra `builder` subagent and one read-only Terra
   `reviewer` subagent. Launch the reviewer in three independent sessions with
   architecture/security, runtime/persistence, and tests/operations briefs.
8. The builder owns ordinary Red-Green implementation: production code and its
   regression tests are authored together. There is no separate test-author or
   admission phase.
9. Remove the CU-489 private reader completely. The successor owns the first
   reader, availability result, authenticated subject contract, RLS read policy,
   and production consumer.
10. Replace `GraphUnavailable` with an internal `GraphEnrichmentDisabled`
    outcome used only for configuration-off execution. Only this outcome maps
    to `skipped`.
11. Only accepted-current sources with a concrete owner are graph-eligible.
    Ownerless tenant sources ingest normally and enqueue no graph job. A tenant
    service-principal graph authority is deferred.
12. Publication is one storage-owned atomic command. Storage owns transaction
    open/commit/rollback and all source/lease/currentness fences.
13. Derived-Cell insertion returns a typed transaction receipt containing exact
    persisted endpoint IDs and tenant/source/revision authority. The private
    CellEdge operation validates endpoints only against this receipt. Batch-
    derived allowlists, RLS widening, GUC capabilities, and public bypasses are
    forbidden.
14. A valid one-node/zero-edge graph skips the CellEdge operation and still
    atomically publishes its Cell, batch mapping, head, and `published` job.
15. `POSTGRES_DSN` is the sole external PostgreSQL connection setting for Brain
    runtime, migrations, init, maintenance scripts, deployment, and docs.
    `BRAIN_DATABASE_URL`, generic `DATABASE_URL` fallbacks, and CLI `--dsn`
    overrides are removed without aliases or migration behavior.
16. `CU_BRAIN_SQLITE_PATH` remains the canonical SQLite path setting.
    `BRAIN_TEST_DSN` remains test-fixture input only and is never runtime
    configuration.
17. The PostgreSQL login resolved by `POSTGRES_DSN` owns migrations, graph
    tables, and startup validation. `brain_app` and `brain_admin` remain NOLOGIN
    operational grant roles. Startup requires `current_user == tableowner` and
    exact ACL/RLS/catalog topology; no configured owner alias is introduced.
18. SQLite graph schema is unreleased. Correct the canonical baseline and fail
    closed on malformed development schemas; add no graph compatibility
    migration or table rebuild.
19. Shutdown is two-stage and bounded: cooperative deadline, cancellation
    deadline, then typed fatal failure while retaining the live task reference.
    gRPC/storage drain must not proceed while the mutator remains live. Repeated
    `stop()` observes the same task.
20. Snapshot, semantic commitment, and batch digests use one private named RFC
    8785 canonical JSON implementation and shared golden vectors.
21. The already merged CU-489 SHA is immutable. New work is append-only from the
    latest `phase5`; no amend, history rewrite, or wholesale application of the
    current dirty repair diff.
22. Delivery uses three commits across two repositories: one Planner authority
    commit, one ContextUnity workflow-retirement commit, and one ContextUnity
    CU-489 product-repair commit.

## Current Repository State

- CU-489 implementation is already merged into `phase5` at `5d9b61d1`.
- The old CU-489 worktree contains an uncommitted diagnostic/repair proposal and
  a pre-existing `.acdd/kilo.yaml` override.
- That dirty worktree is evidence only. Do not clean it, commit it, or use
  `git apply`/stash to move it.
- Create a new branch and worktree from the then-current `phase5` after verifying
  the base SHA and upstream state.
- Review only the new append-only commits against their `phase5` base. Do not use
  `99a196e7..HEAD` as the final repair review range because it includes already
  merged Phase 5 history and unrelated changes.

## Contradictory and Stale Requirements

| ID | Existing requirement/problem | Resolution |
|---|---|---|
| C1 | CU-489 says `bound_pending_design` and cites missing ACDD receipts although implementation is merged. | Remove ACDD metadata and receipt authority. Link the approved repair architecture plan. |
| C2 | Planner DoD and templates require ACDD admission for every reopened task. | Replace global active/new-task rule with approved architecture plan → build/test → independent review → gates → handoff. |
| C3 | ContextUnity root/package instructions require `.acdd` and `contextunity-acdd`. | Remove routing and link direct architecture, type, security, testing, review, commit, and handoff owners. |
| C4 | Task requires a private reader/output but explicitly defers its consumer; root DoD requires a real caller. | Remove the complete reader surface. Successor owns reader plus consumer. |
| C5 | `GraphUnavailable` is both reader result and publication-disabled signal. | Remove it. Add `GraphEnrichmentDisabled`; only config-off becomes `skipped`. |
| C6 | Trigger says every accepted-current source enqueues, while ownerless sources can never publish. | Enqueue only graph-eligible accepted-current sources with concrete owner. Ownerless ingest has zero graph jobs. |
| C7 | Task says publication port invokes domain operations while live code delegates to a storage-owned transaction command. | Make storage-owned atomic command canonical and rewrite task/docs accordingly. |
| C8 | CellEdge owns endpoint validation, but ordinary Cells RLS cannot see newly inserted graph-derived Cells. | Source-lifecycle insertion mints an exact transaction receipt; private CellEdge consumes it. No RLS widening. |
| C9 | Current dirty repair uses caller-built batch endpoint IDs as authority. | Discard that shape; use persisted insert receipt only. |
| C10 | Public `CreateCellEdgesInput` requires a non-empty mutation tuple, but a valid one-member graph has zero edges. | Skip private CellEdge invocation for zero-edge batches; do not weaken the public model. |
| C11 | Task says bounded shutdown and stop-before-drain, but code awaits a cancellation-resistant task indefinitely after timeout. | Add two bounded stages, retain ownership, fail without drain, and make stop retryable. |
| C12 | Migration, runtime, docs, scripts, and CI disagree between `POSTGRES_DSN`, `BRAIN_DATABASE_URL`, `DATABASE_URL`, and `--dsn`. | Keep only `POSTGRES_DSN` for external PostgreSQL. Keep `CU_BRAIN_SQLITE_PATH` for SQLite and `BRAIN_TEST_DSN` for tests. |
| C13 | ACL/RLS contract does not identify a safe graph-table owner. | `POSTGRES_DSN` login is migration/table/startup owner; app/admin are NOLOGIN grant roles. |
| C14 | SQLite parity wording can imply migration from the malformed graph CHECK although the schema is unreleased. | Replace baseline DDL directly and reject old development schema; no migration. |
| C15 | Task allows `skipped` ambiguity and lists error codes without retry/terminal semantics. | Adopt the explicit failure matrix below. |
| C16 | Snapshot/semantic clauses say RFC 8785, while batch prose says sorted-key compact JSON. | One canonical serializer and one contract section; all digest clauses reference it. |
| C17 | Replayed durable jobs trust persisted `semantic_digest`. | Recompute from persisted semantic identity before every standalone or transaction-owned replay. |
| C18 | Task describes head only as reader authority, but reader is removed. | Head is durable publication evidence and future-successor input; CU-489 exposes no read. |
| C19 | Graph maintenance wildcard is mentioned without a named graph caller. | Publication/enqueue/claim never accept wildcard. Generic platform maintenance policy is outside CU-489; no graph wildcard caller is created. |
| C20 | Task open-gaps table still lists repaired snapshot/composition/README gaps and the now-removed reader. | Replace with the actual unresolved repair matrix. |
| C21 | Migration 0034 rejects non-empty graph ledger and then contains unreachable legacy state conversion. | Remove dead conversion; retain clean-ledger-only unreleased migration contract. |
| C22 | Old remediation plan requires amend, deferred test author, ACDD receipts, and reader retention. | Delete it as legacy task-local workflow. The durable Planner architecture plan supersedes it. |
| C23 | The old comparison range contains unrelated Phase 5 changes. | New repair diff is based on latest `phase5`; existing merged history is not reclassified or reverted by this task. |

## Target Product Architecture

### Trigger and eligibility

```text
IngestDocument
  -> canonical SourceLifecycleUseCase
  -> accepted-current source revision
  -> GraphEnrichmentConfig.enabled?
  -> concrete source owner?
       no  -> source commit succeeds; zero graph job
       yes -> one semantic graph job in the same source transaction
```

Concrete means non-empty, trimmed, non-wildcard, non-system, non-project tenant
and owner identities. Publication repeats the check defensively. The source
owner, not the ingest caller, remains derived graph authority.

### Job identity and failure matrix

Semantic identity is the RFC 8785 SHA-256 commitment over exactly tenant,
source, revision, extractor, and snapshot digest. Operation ID is not semantic
identity. Every loaded existing row is integrity-checked before operation or
semantic replay logic.

| Cause | Retry behavior | Terminal behavior |
|---|---|---|
| Config disabled after claim | no retry | `skipped`, no persisted failure code |
| Snapshot malformed/mismatch | deterministic, no retry | `failed/SNAPSHOT_REJECTED` |
| Source no longer current | deterministic, no retry | `failed/SOURCE_NOT_CURRENT` |
| Extractor reject | deterministic, no retry | `failed/EXTRACTOR_REJECTED` |
| Batch/endpoint/evidence reject | deterministic, no retry | `failed/BATCH_REJECTED` |
| Authority reject | deterministic, no retry | `failed/AUTHORITY_REJECTED` |
| Transient backend/publication failure | bounded retry | `failed/PUBLICATION_FAILED` at exhaustion |
| Lease lost by stale claimant | stale worker writes nothing | active owner/reaper decides |
| Repeated expired lease with no domain cause | bounded requeue | `failed/RETRY_EXHAUSTED` |

No non-disabled cause writes `skipped`. Generic exhaustion does not replace a
known deterministic or publication root cause.

### Atomic publication

```text
runner
  -> publication preflight
       -> CellEdge domain prepares immutable validated edge command
  -> storage.publish_document_graph_atomically(snapshot, batch, lease, prepared_edges)
       -> open backend transaction
       -> lock/revalidate job + lease + source + revision + snapshot
       -> insert derived Cells
       -> receive DerivedCellInsertReceipt
       -> if batch.edges:
            private CellEdge create(request, authority, receipt, transaction)
       -> persist immutable batch + Cell/edge mappings
       -> replace publication head
       -> transition publishing -> published
       -> commit
```

`DerivedCellInsertReceipt` is private, immutable, and contains exact tenant,
source, source revision, transaction-scoped inserted Cell IDs, and enough digest
material to reject substitution. It is returned from actual insertion results,
not reconstructed from expected batch IDs. Any mismatch rolls back every graph
effect and terminal transition.

The application-level publication module retains pure validation/authority
helpers. The CellEdge domain performs relation, evidence, identity, and command
preflight and returns an immutable prepared command. The storage command combines
that command with the transaction-minted endpoint receipt for final endpoint
validation and persistence. Storage never receives a live `CellEdgeUseCase`
object, callback, commit capability, or caller policy; the publication module
does not own transaction lifecycle.

### Persistence and configuration

- PostgreSQL migrations 0032 → 0033 → 0034 remain the terminal graph chain.
- 0034 is clean-ledger-only and canonicalizes one unreleased graph layout.
- Fresh schema, migrated schema, runtime SQL, and startup validators describe
  exactly one contract: owner, columns, constraints, indexes and physical flags,
  triggers, forced RLS, policies, table ACL, and column ACL.
- `POSTGRES_DSN` is used by runtime config, Alembic env, init/prune/admin scripts,
  CI, Compose/Ansible, examples, service docs, and website docs.
- Remove `BRAIN_DATABASE_URL`, Brain `DATABASE_URL` fallbacks, and script `--dsn`.
- SQLite uses `CU_BRAIN_SQLITE_PATH`; graph baseline DDL is corrected in place.

### No reader in CU-489

Delete:

- `CurrentDocumentGraphReader`;
- `DocumentGraphReaderStoragePort` and `read_current_document_graph`;
- SQLite/PostgreSQL document-graph reader mixins;
- `CurrentDerivedDocumentGraph`;
- `GraphUnavailable`;
- reader exports, tests, and current/unavailable documentation.

Keep jobs, immutable batches, mappings, heads, derived Cells/CellEdges,
currentness hiding, replacement, delete, and purge behavior. The successor plan
must define its own reader contract before consuming these records.

### Shutdown

One shared private shutdown helper should implement:

1. set cooperative stop event and wait bounded time;
2. cancel and wait a second bounded time;
3. if still live, retain the exact task reference, leave lifecycle `stopping`,
   do not stop gRPC/storage, and raise/return a typed lifecycle failure;
4. preserve simultaneous runner/cleanup/cancellation failures;
5. repeated stop observes or completes the same task;
6. no automatic restart and no process-level `os._exit` policy.

## Commit 1 — Planner Authority and Workflow Retirement

Repository: `planner`.

### CU-489 authority

1. Add a dedicated active architecture plan, for example
   `contextunity/plans/active/H-platform-revision-bound-document-graph-repair.md`,
   containing the settled decisions, architecture, write-set, test matrix,
   integration strategy, and completion evidence slots.
2. Update
   `contextunity/roadmap/phase-05/tasks/revision-bound-document-graph-enrichment.md`:
   - remove `delivery_profile`, `proof_policy`, and authority receipt fields;
   - link the approved architecture plan;
   - rewrite trigger, output, publication, authority, failure, persistence,
     config, reader, backend, proof, and handoff clauses;
   - remove stale open gaps and reader coverage;
   - retain `status: in_progress` until repository evidence is complete.
3. Update
   `contextunity/plans/active/H-platform-canonical-memory-ingestion-deletion-lifecycle.md`:
   - remove ACDD bindings/receipts/build prohibition;
   - change CU-489 acceptance to publication-only;
   - move reader plus consumer to the named successor;
   - link the dedicated repair architecture plan.
4. Rename/rewrite
   `H-platform-acdd-contextunity-development-graph.md` as a neutral development-
   graph plan. Preserve valid Forge graph product decisions; remove ACDD as
   middleware, lifecycle authority, or required workflow.

### Global Planner method

1. Rewrite `contextunity/roadmap/TASK_DEFINITION_OF_DONE.md` so active/new work
   requires an approved architecture plan, resolved contradictions, production
   path, config, security, persistence, proof matrix, independent review, gates,
   and handoff—not ACDD admission or receipts.
2. Replace Planner task/plan templates and `start-planner-task` workflow with
   neutral architecture-plan templates under an ordinary Planner-owned path.
3. Update `PLANNING_DEFINITION.md`, `PORTFOLIO.md`, phase readiness/gate
   templates, Linear planning references, Planner agent guidance, active phase
   prerequisites, and generated indexes.
4. Do not mass-rewrite closed historical plans/tasks solely to replace wording.
   Active/new references must be executable and non-ACDD; historical prose may
   remain explicitly historical and non-authoritative.
5. Move `.acdd/artifacts/**` to `archive/acdd-evidence/**` with an archive README
   stating that records are historical and never active authority.
6. Delete/migrate executable Planner `.acdd` templates, prompts, scripts, tests,
   and validators. Reusable plan-shape and drift checks move to ordinary Planner
   skills/scripts.
7. Rebuild Planner indexes and run shape/link/drift validators.

## Commit 2 — ContextUnity Workflow Retirement

Repository: `contextunity`, based on latest `phase5`.

### Disable plugin and retain direct agents

1. Add `"plugin": []` to `.kilo/kilo.json`, preserving LSP, MCP, and
   experimental config.
2. Add exactly two project subagents:
   - `.kilo/agent/builder.md`: `mode: subagent`,
     `model: openai/gpt-5.6-terra`; implements an approved architecture plan,
     writes code and tests Red-Green, runs focused gates, never changes task
     authority, stages, commits, pushes, or launches lifecycle agents.
   - `.kilo/agent/reviewer.md`: same model, read-only permissions; reports
     severity/path/line/reachable scenario/invariant/proof gap, never edits or
     launches other agents.
3. Validate no external or ACDD plugin resolves, Kilo bundled defaults are the
   only permitted effective plugins, ContextUnity MCP remains enabled, and both
   agents are discoverable.

### Migrate reusable guidance

Use `.acdd/guidance/**` as migration input. Delete duplicate compatibility
copies rather than retaining redirects.

| Source | Canonical destination |
|---|---|
| ACDD runtime-completeness principles | `docs/architecture/delivery-readiness.md` |
| architecture review | `docs/architecture/architecture-review.md` |
| concurrency/queues | `docs/architecture/concurrency-and-indexing-queues.md` |
| contract boundaries | merge unique rules into `docs/architecture/type-boundaries.md` |
| testing index/focused/compositional/release | `docs/testing/verification-lanes.md` |
| diagnosis/test recovery | `docs/testing/test-failure-recovery.md` |
| independent review | `docs/testing/independent-review.md` |
| documentation rules | `docs/README.md` and existing docs policy owners |
| Docker operations | `.agents/skills/docker-compose/SKILL.md` |
| Forge operations/evidence | `.agents/skills/forge-mcp-development` and `contextunity-code-map` evidence reference |
| security | `.agents/skills/security-implementation/SKILL.md` |
| handoff | `.agents/skills/handoff/SKILL.md` |
| commit details | `.agents/skills/commit-workflow/ADDON.md` |
| Brain SDK workflow | `core-contract-change/references/brain-sdk.md` |
| Commerce workflows | one `commerce-operations` skill with owned references |
| Router project workflow | `router-integration/SKILL.md` |

Move split-parity tooling to ordinary owners:

- `.acdd/scripts/verify_split_parity.py` → `scripts/verify_split_parity.py`;
- helpers → `scripts/split_parity/`;
- one test copy → `tests/tooling/test_verify_split_parity*.py`;
- delete the duplicate `.agents/skills/contextunity-acdd` script/test copy.

### Remove active dependencies

1. Update root and all package/service `AGENTS.md` files to direct owners:
   architecture plan, `type-validation`, `security-implementation`,
   `docs/testing/verification-lanes.md`, direct reviewer, commit workflow, and
   handoff.
2. Update dependent repository skills: close-review-findings add-on,
   core-contract-change, docker-compose, forge-mcp-development,
   test-contract-seam, type-validation, security, handoff, code-map, docs.
3. Update CI path filters, architecture conformance roots, hooks/agent hints,
   plugin metadata copies, `.gitignore`, docs/testing readiness documents,
   package READMEs, and active links.
4. Delete the entire `.acdd/` tree.
5. Delete `.agents/skills/contextunity-acdd/`.
6. Remove active semantic references to `.acdd`, `contextunity-acdd`,
   `acdd-flow`, `acdd-kilo`, Contract admission, and ACDD receipts. Historical
   prose may remain only when explicitly labelled historical and with no active
   links or requirements.

### Workflow-retirement verification

- No `.acdd` or `contextunity-acdd` path exists.
- All Markdown links resolve.
- Split-parity tooling tests pass from new paths.
- Architecture conformance passes.
- `actionlint` passes CI edits.
- `kilo debug config` resolves no external or ACDD plugin, only permitted Kilo
  bundled defaults, ContextUnity MCP, and Terra agents.
- Root/package instruction routing is complete and contains no broken skill.
- `git diff --check` passes.

## Commit 3 — CU-489 Product Repair

Repository: `contextunity`, after Commit 2, on the same clean repair branch.

### Implementation order

1. **Remove reader scope first** so obsolete reader findings/tests do not shape
   later repairs.
2. **Freeze shared models/contracts**: Disabled outcome, concrete-owner
   eligibility, transaction receipt, canonical serializer, exact failure matrix.
3. **Write failing tests** for one cluster, then implement it before proceeding:
   - eligibility/job identity;
   - storage-owned publication/receipt/zero-edge;
   - SQLite schema and replay integrity;
   - PostgreSQL migration/owner/RLS/rollback;
   - runner failure mapping and shutdown;
   - config and documentation cleanup.
4. Run narrow Green after each cluster; do not wait for a late test phase.
5. After implementation settles, launch three independent instances of the
   direct reviewer agent against the same immutable diff:
   - architecture/security/authority;
   - persistence/runtime/concurrency;
   - proof/operations/docs/containment.
6. Primary session synthesizes findings by canonical owner. Builder repairs
   valid findings; rerun only affected reviews, then all final gates.

### Engineering delivery constraints

1. Before adding or materially changing a Python module that exceeds 400 lines,
   split it at an existing ownership seam into cohesive private modules while
   preserving public behavior, imports, error semantics, and test coverage.
   Do not split a file mechanically or introduce a new architectural owner.
2. Work one approved owner/seam cluster at a time. For each cluster, launch
   independent builder and reviewer agents in parallel where their scopes do not
   overlap. The builder may implement only the approved architecture-plan
   behavior and evidence-backed review repairs; it must not make a new
   architectural, authority, persistence, security, or public-contract decision.
3. Each review loop is fixed to the code under repair: builder change, independent
   review, finding attribution against this plan, builder repair, then the same
   reviewer repeats the review until it reports PASS or a finding requires an
   explicit user decision. Preserve the review lineage and do not broaden the
   loop to unrelated code.
4. After all owner clusters pass, integrate their diffs and run one joint
   independent boundary review across publication, source lifecycle, CellEdge,
   storage, RLS, runner, configuration, and shutdown seams. Resolve only
   evidence-backed implementation defects; escalate any architecture question.
5. After joint review convergence, execute the test-contract-seam workflow and
   the verification ladder. New and revised regressions must prove the frozen
   architecture invariants, including deliberate mutation sensitivity.

### Schema and migration baseline decision

1. The Brain schema remains an unreleased development `v1` baseline until the
   end of this development cycle. There are no supported legacy databases or
   data sets to upgrade, preserve, or restore.
2. Replace the historical Brain Alembic chain with one canonical current-schema
   baseline migration. Delete superseded revisions, downgrade paths, conversion
   branches, compatibility shims, and upgrade fallbacks; migration startup must
   reject any non-baseline ledger rather than attempting recovery.
3. Split materially changed SQLite and PostgreSQL schema modules larger than 400
   lines at existing DDL, validation, policy, or catalog ownership seams. Keep
   only a stable facade at the former import path, preserve behavior and public
   imports, and add import/DDL parity tests for each extracted module.
4. Treat migration consolidation as a separate owner cluster. Its builder and
   reviewer must prove one clean database reaches the canonical schema, no old
   revision remains discoverable, and no historical-data compatibility behavior
   survives.

### Product write-set

Expected owners include:

- `services/brain/src/contextunity/brain/graph_enrichment/**`;
- `services/brain/src/contextunity/brain/source_lifecycle/**`;
- private CellEdge contracts/use case only where the transaction receipt crosses;
- `services/brain/src/contextunity/brain/storage/{protocols,sqlite,postgres}/**`;
- `services/brain/migrations/env.py` and migrations 0032–0034;
- Brain config/composition/server/local lifecycle;
- Brain scripts using PostgreSQL DSN;
- infrastructure/CI/examples/docs that own Brain DB configuration;
- focused Brain tests and directly affected architecture/runbook docs.

Forbidden expansion:

- no graph reader, RPC, SDK, CLI, MCP, Router, Worker, Forge, BrainEngram, or
  Graph-First consumer;
- no public graph mutation/read API;
- no stale/last-good path;
- no tenant service principal;
- no wildcard publication authority;
- no RLS broadening, security-definer function, transaction GUC capability, or
  caller-built endpoint authority;
- no model/provider/network/filesystem extraction;
- no SQLite graph compatibility migration;
- no migration/runtime DSN alias;
- no auto-restart or forced process exit policy.

## Regression and Live-Proof Matrix

| Invariant | Primary test owner | Proof/mutation |
|---|---|---|
| Concrete-owner eligibility | source lifecycle/publication tests, backend parity | ownerless source commits with zero job; malformed/wildcard owner rejects; concrete owner gets one job |
| Semantic replay integrity | SQLite publication tests + live PostgreSQL RLS suite | corrupt persisted digest/component in standalone and caller-owned enqueue → `SemanticConflict` |
| Only disabled skips | runner tests | parameterize every typed cause; only Disabled writes `skipped` |
| Exact failure matrix | runner + backend job tests | deterministic immediate fail; transient publication bounded retry; lease expiry owns generic exhaustion |
| Canonical JSON | model golden-vector tests | non-ASCII UTF-16 key order, escaping, integer, `-0`, decimal/exponent boundaries, exact bytes/digests |
| Transaction receipt | publication + CellEdge use-case tests | missing, extra, foreign tenant/source/revision IDs reject; expected batch ID alone cannot authorize |
| Two-node publication | SQLite and live PostgreSQL | exact two Cells + one edge + mappings + head + published job under concrete RLS |
| Zero-edge publication | both backends | one Cell, zero edges, complete batch/head, published job; no empty public CellEdge input |
| Atomic rollback | both backends | fault after Cell, edge, mapping, head, terminal CAS → no partial effects, prior head preserved |
| SQLite lease baseline | SQLite schema tests | valid active/non-active rows; malformed lease rows/CHECK rejected; no rewrite/migration |
| PostgreSQL 0032→0034 | live migration contract | clean-ledger-only; migrated/fresh/startup catalogs identical; dead legacy conversion absent |
| PostgreSQL owner/ACL/RLS | live migration/RLS tests | `POSTGRES_DSN` login owns all graph tables; changed owner/login/ACL/column ACL/policy/RLS/index/trigger fails startup |
| No wildcard graph authority | live PostgreSQL publication | wildcard tenant/user and cross-tenant/source authority cannot enqueue/publish |
| Bounded shutdown | server/local async tests | cancellation-resistant task: two deadlines, retained ref, no drain; repeated stop; simultaneous failures preserved |
| Reader hard removal | residual scan + architecture tests | zero reader/protocol/model/error/test/doc symbols; successor link exists |
| DB config cleanup | config/script/docs tests and residual scan | only `POSTGRES_DSN`; only `CU_BRAIN_SQLITE_PATH`; `BRAIN_TEST_DSN` test-only; no aliases/`--dsn` |
| Existing invariants | current parity/purge/currentness suites | replacement, delete, purge, lease CAS, snapshot lock, evidence cleanup remain Green |

## Verification Ladder

Use the repository standard invocation from the clean repair worktree:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <smallest-target> -q --tb=line
```

### Focused product lanes

1. Publication and CellEdge:
   `services/brain/tests/unit/test_document_graph_publication.py`,
   `test_cell_edges_use_case.py`.
2. Runner/shutdown:
   `test_graph_enrichment_runner.py`, `services/brain/tests/test_local_factory.py`.
3. SQLite schema/job replay focused nodes.
4. Migration static and live contract:
   `test_document_graph_migration_contract.py`.
5. Live PostgreSQL publication/RLS:
   `test_document_graph_postgres_rls.py`.
6. Existing backend currentness, purge, retry, and publication parity nodes.

### Workflow-retirement lanes

1. Moved split-parity tooling tests.
2. `tests/test_architecture_conformance.py`.
3. Kilo resolved config/agent inspection.
4. CI YAML validation.
5. Offline Markdown link validation.
6. ACDD active-reference residual scan excluding the historical Planner archive.

### Static and release gates

1. Ruff check and format-check for every changed Python path.
2. BasedPyright with zero errors and warnings for affected Brain modules.
3. `git diff --check` in Planner and ContextUnity.
4. ContextUnity affected component/parity suites.
5. Live PostgreSQL migration/RLS/publication tests with `BRAIN_TEST_DSN` and no
   required skips.
6. `CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push`; outer exit code is authoritative.
7. Planner shape/link/drift/index rebuild gates after Planner changes.

## Safe Branch and Integration Strategy

1. Preserve the old dirty CU-489 worktree unchanged as forensic evidence.
2. Fetch/inspect `phase5`; record the current local/upstream SHA and worktree
   status.
3. With explicit user approval, create a new repair branch/worktree from the
   current `phase5`, not from the old CU-489 branch.
4. Implement and review the Planner commit in the Planner repository first.
5. Implement ContextUnity workflow retirement as one reviewable commit.
6. Implement CU-489 product repair as a second ContextUnity commit.
7. Stage only declared files. Never stage the old dirty worktree or generated
   caches. Inspect `git status`, staged diff, and recent log before each commit.
8. If `phase5` advances, rebase or merge the repair branch onto the new tip only
   after inspecting intervening commits; rerun all affected and live gates.
9. Integrate the two ContextUnity commits into `phase5` in order. Prefer
   fast-forward when possible; otherwise use a normal reviewed merge. Do not
   amend `5d9b61d1` or force-push.
10. Commit, merge, push, and Planner status changes each require explicit user
    approval under repository policy.

## Review Protocol

No ACDD tools, candidate status, verifier, admission, receipts, coordinator, or
session recovery participate.

For each ContextUnity commit:

1. Freeze base/head SHA and changed paths.
2. Launch direct `reviewer` subagent sessions with exact diff scope.
3. Workflow-retirement review checks broken links, missing guidance, agent/Kilo
   config, CI/tool relocation, and active ACDD residuals.
4. Product reviews check authority/security, persistence/runtime, and proof/
   operations independently.
5. Synthesize once by canonical owner; no voting and no patch-per-finding loop.
6. Valid findings return to the builder with the approved architecture plan;
   architectural changes return for explicit user decision.

## Completion Criteria

- Planner uses architecture-plan authority for active/new ContextUnity work and
  contains no active ACDD admission requirement.
- Historical Planner ACDD evidence is archived and explicitly non-authoritative.
- ContextUnity has no `.acdd/` or `contextunity-acdd` tree, no active broken
  references, no external or ACDD resolved plugin, and direct Terra agents
  available.
- Reusable technical guidance and split-parity tooling remain available under
  ordinary owners with passing tests and links.
- CU-489 task and active memory plan contain the settled, contradiction-free
  publication-only contract.
- The new ContextUnity product diff contains no reader surface or legacy DB
  config and implements every architecture invariant above.
- All focused, static, live PostgreSQL, parity, residual, link, and pre-push
  gates are Green with no required skips.
- Three independent product review briefs and the workflow-retirement review
  have no unresolved findings.
- Planner task status changes to `done` only after both ContextUnity commits are
  integrated into `phase5`, evidence is recorded, and blockers are empty.
- No existing merged SHA is amended; the old dirty repair worktree remains
  untouched until the user separately authorizes cleanup.
