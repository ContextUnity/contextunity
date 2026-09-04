# Repository Test Audit, Metadata Retirement, and History Rewrite

## Goal

Audit every test owner independently, repair verified test and production defects,
replace the incomplete test harness with explicit resource-owned lanes, retire the
obsolete ACDD and generated agent metadata surfaces, measure the complete branch
delta from its real merge base, and reconstruct the branch as reviewable
service-owned commits.

This plan is the execution entry point for a new session. It supersedes the
test-refactor execution state in
`.kilo/plans/1786542031711-owner-seam-test-refactor.md`. That old plan and its
`.acdd` ledgers are historical leads only, not authority.

Commerce is in scope.

## Fixed Scope

- Base: `26c5de9b2b619775c86cf6620abb10b6c1980141`, the merge base of
  `origin/main` and audit HEAD `91fa24b77cdf665151f24cebfb2630ef9d66db7c`.
- Secondary attribution reference: `c9b54f860799e53e56d5dd12bc12e3c73daae837`,
  the ancestor immediately preceding the owner test-refactor sequence. It may
  explain refactor-only churn but must never replace the whole-worktree base in
  required metrics or history reconstruction.
- Audit range: the complete `26c5de9b..target` branch delta, never only
  `HEAD^..HEAD` and never the divergent `origin/test-refactor` range.
- Owners: Core, CLI, Brain, Brain benchmarks, Forge, Router, Shield, Worker,
  Commerce, RAG, Spatial, root cross-service tests, infrastructure, and the test
  harness.
- Parallelism: at most five active agents by default; up to seven only for a
  bounded independent review wave. Parallel agents are read-only reviewers
  unless each writer has an isolated worktree and a disjoint approved path set.
- Evidence: live source, current collection, focused executions, static checks,
  Git history, and independently reproducible failures. Old `.acdd` claims,
  commit subjects, and root defect JSON files are leads, not proof.
- History: no push and no replacement of the current branch until the rewritten
  tree matches the accepted target tree and the commit stack passes review.
- Frozen-input gate: after the execution session's explicit fetch policy,
  record the local branch, configured upstream, upstream object ID, fetch time,
  ahead/behind counts, input HEAD, and the unique merge base. Abort and require
  plan reapproval if the input HEAD is not the intended starting commit, the
  unique computed merge base differs from `26c5de9b`, or either base is not an
  ancestor of input and target.
- Secondary-base gate: prove `c9b54f8` is on the frozen input ancestry and
  record its exact successor/path attribution. Secondary metrics may explain
  churn but may not exclude any base-to-target path or hunk.

## Non-Goals

- Do not reconcile every old ACDD receipt, transcript, or ledger.
- Do not preserve copied source, raw command logs, blackboard packets, reviewer
  scratch files, generated graph indexes, or stale Code Map receipts.
- Do not manufacture tests for Spatial or another owner with no current runtime
  behavior.
- Do not count a refactor, feature, renamed commit, or test rewrite as a fixed
  production bug.
- Do not parallelize live tests against a shared mutable database, schema,
  Redis namespace, Temporal namespace, Compose project, or Forge index.

## Current Orientation

These values are orientation and must be regenerated at execution start.

| Owner | Current collected cases | Current modules | Static test LOC base -> audit HEAD | Static test defs base -> audit HEAD |
| --- | ---: | ---: | ---: | ---: |
| Core | recapture | 68 | 12,479 -> 14,764 | 636 -> 501 |
| CLI | 227 | 40 | 4,701 -> 6,344 | 145 -> 181 |
| Forge | 1,328 | 166 | 9,330 -> 41,075 | 354 -> 788 |
| Brain | 788 | 82 | 14,778 -> 22,972 | 704 -> 604 |
| Brain benchmarks | 6 | 3 | included with Brain | included with Brain |
| Router | 1,482 | 182 | 39,652 -> 40,749 | 1,547 -> 1,246 |
| Shield | 315 | 23 | 4,483 -> 4,195 | 302 -> 246 |
| Worker | 142 | 26 | 3,801 -> 4,371 | 149 -> 127 |
| Commerce | 158 | 23 | 4,102 -> 3,426 | 172 -> 138 |
| RAG | 45 | 12 | 577 -> 933 | 34 -> 45 |
| Spatial | 1 | 1 | record at execution | record at execution |
| Root | 880 | 152 | 17,884 -> 42,985 | 246 -> 583 |

Static test definitions exclude parametrization expansion. Collected nodeids are
the executable test-count authority; static definitions and LOC describe source
shape only.

The audit-range file delta at `91fa24b7` was 3,273 files and
`+377,978/-144,179`. Of that, `.acdd/artifacts/**` contributed 1,159 generated
files and approximately 123,331 added lines. Regenerate the final delta after
metadata retirement.

## Phase 0 - Freeze the New-Session Target

1. Verify repository identity, branch, HEAD, merge base, upstream divergence,
   Python, uv, Docker/Compose, PostgreSQL, Redis, and Temporal availability.
2. Require a clean tracked/untracked/ignored disposition using porcelain-v2
   status before creating execution worktrees. Preserve the current branch and
   its object ID as read-only input.
3. Create an isolated target worktree from current HEAD for audit fixes. Perform
   final reconstruction in a disposable local clone, not another shared-common-
   directory worktree. Set every remote's push URL to an explicit invalid sink,
   disable push-capable hooks and aliases through clone-local configuration, and
   verify `git remote -v` plus an attempted dry-run push cannot reach the source
   or any network remote. Permit only new `rewrite/*` and `backup/*` refs.
4. With `umask 077`, create the external run root exclusively and symlink-safe:

   `/tmp/kilo/contextunity-test-refactor/<UTC-run-id>/`

   Refuse to reuse an existing path. Verify owner and mode before writing. Keep
   at most 25 MiB per run, retain it through accepted handoff plus seven days,
   then securely remove it unless the user designates a durable archive.
5. Record `base.sha`, `input-head.sha`, upstream/ref state, dirty-state status,
   tool/producer versions, command exit statuses, environment capability names,
   flags, and all exact commands in the external run root. Never record secrets.
   Record `refactor-base.sha` separately and label it secondary/non-authoritative
   for whole-worktree comparisons.
6. Run Codebase Memory/Forge workspace identity and coverage checks where
   available. Record stale/unavailable coverage as a gap; do not block source
   inspection on stale generated indexes.
7. Redact DSNs, credential-bearing URLs, tokens, headers, secrets, and raw
   environment values from every command/output artifact. Validate the external
   manifest schema, relative paths, per-file digests, permissions, and redaction
   before using the bundle.

## Phase 1 - Salvage Only a Minimal External Baseline

### Sampling rule

Do not inspect all 1,159 ACDD files. For each owner, sample at most:

- one `*-cases.before.txt` or `*-tests.before.txt` candidate;
- one corresponding final/count candidate;
- one defect/ledger candidate only when it names a production hunk and a test.

Stop sampling an owner once the candidates are contradictory, unattributed to a
commit, or reproducible more cheaply from Git/current collection.

The bounded pre-plan sample already established wholesale unreliability: Core
artifacts reported incompatible 876/809/857/921 case totals; Worker combined a
failed 152-case collection with a 152-to-152 claim while its after file recorded
151; Commerce mixed 68-to-58, 18-to-18, and 152-pass/2-skip scopes without safe
owner-level attribution. Do not repeat this sampling unless deletion candidates
outside these families require it.

### External baseline bundle

Write only these files below the external run root:

- `manifest.json`: base SHA, input SHA, target SHA when known, commands,
  timestamps, tool versions, secondary refactor-base SHA, and SHA-256 digests;
- `owners/<owner>/base-nodeids.txt`: only when the base revision can collect
  reliably in its own environment;
- `owners/<owner>/target-nodeids.txt`: sorted current unique nodeids;
- `owners/<owner>/metrics.tsv`: modules, collected cases, static test defs, test
  LOC, production LOC changed, and caveats;
- `bugs.tsv`: accepted defect ID, owner, production hunk, regression test,
  pre-fix behavior, post-fix behavior, and verification command;
- `deletion-manifest.txt`: every repository metadata path intentionally absent
  from the target tree.

Mark the bundle historical, non-authoritative, and local to this run. Do not
copy raw ACDD logs, transcripts, sources, receipts, or binary indexes.

### Baseline acceptance

A baseline datum is retained only when it is reproducible from an immutable Git
revision or current collection and its digest is recorded. Contradictory ACDD
data is noted once in `manifest.json` and discarded without reconciliation.

Before deleting root defect JSON files, create `defect-disposition.tsv` with one
row per artifact: tracked blob SHA, accepted/rejected/duplicate/unresolved,
rationale, production/test paths, verification result, Forge status/gap when
present, destination `bugs.tsv` ID or replacement plan, and reviewer. An
unresolved row blocks deletion. Do not preserve operational workspace/job IDs
unless needed to explain a recorded coverage gap.

## Phase 2 - Retire ACDD and Stale Agent Metadata

Perform this as one bounded metadata change before owner audits can generate new
legacy artifacts.

### Migrate active consumers

1. Replace `.acdd/artifacts/test-refactor/` references in:
   - `.agents/skills/test-suite-refactor/ADDON.md`;
   - `.agents/skills/test-contract-seam/ADDON.md`;
   - `.kilo/agent/test-writer.md`;
   - `.kilo/agent/test-reviewer.md` where present;
   - `scripts/test_writer_gates.py` help/validation where present.
2. Use the caller-provided external run root or a Git-ignored neutral temporary
   root. No active instruction may recreate `.acdd`.
3. Migrate still-valid Commerce design decisions from
   `.cursor/plans/commerce-channel-adapters.plan.md` into Planner authority.
   Validate every retained decision against current Commerce source first.

### Delete

- `.acdd/**` completely;
- `.kilo/acdd/**`;
- `.kilo/agent/contextunity-contract-verifier.md`;
- ignored `.agents/skills/contextunity-acdd/**` remnants;
- duplicate `.cursor` agents, hooks, scripts, and MCP config by explicit operator
  retirement decision; preserve only the Commerce plan until its migration;
- `.codebase-memory/**` committed generated snapshot;
- generated root `.astro/**`;
- root `*-defect.json` evidence artifacts only after complete accepted/rejected
  disposition and provenance migration;
- an obsolete temporary Kilo plan only after its exact disposition row is
  approved.

### Required metadata inventory

Create `metadata-disposition.tsv` covering every tracked and relevant ignored
item under `.acdd`, `.kilo`, `.agents`, `.cursor`, `.pi`, `.codebase-memory`,
root `.astro`, root scripts such as `.tmp_update_ledgers.py`, root agent/defect
JSON, MCP configs, hooks, and generated indexes. Also search the complete
repository for `.acdd`/ACDD readers, writers, routes, and command examples;
classify every match even when it is outside a metadata directory.
Every row records path, tracked/ignored state, consumer/launcher, owner,
KEEP/MIGRATE/DELETE/BLOCKED, rationale, replacement, validation command, and
reviewer. Zero unclassified rows is a deletion gate.

Initial plan dispositions:

| Path | Initial disposition | Gate |
| --- | --- | --- |
| `.kilo/plans/1786542031711-owner-seam-test-refactor.md` | DELETE after migration | This plan plus external owner baselines cover every open item |
| `.kilo/plans/cu489-architecture-repair-and-acdd-retirement.md` | BLOCKED | Map every open decision/blocker to an exact Planner record before deletion |
| `.kilo/plans/1787811374983-forge-timeout-admission.md` | KEEP by default | Delete only with exact superseding Planner record and equivalence review |
| `.kilo/plans/forge-multi-agent-concurrency-reliability.md` | KEEP by default | Delete only with exact superseding Planner record and equivalence review |
| `.kilo/plans/shield-closure-temporary.md` | BLOCKED | Reconcile every open item with current Shield source/tests and Planner |
| this plan | KEEP through handoff | Migrate final durable state to Planner, then delete explicitly |
| `.cursor/agents/**`, `.cursor/hooks*`, `.cursor/mcp.json` | DELETE WITH ACDD | Explicit operator retirement; no behavior-equivalence blocker |
| `.cursor/plans/commerce-channel-adapters.plan.md` | BLOCKED MIGRATE | Complete cross-repository equivalence matrix first |
| root `.astro/**` | DELETE WITH ACDD | Explicit operator retirement; ignore regenerated root output |

Unlisted plans are retained by default.

### Decide separately

- Keep native Kilo `builder`, `reviewer`, `test-writer`, `test-reviewer`, gate
  script, and `.kilo/kilo.json` after removing ACDD language.
- Keep or delete `grok.md` based on actual provider support, not ACDD history.
- Keep `luna-worker.md` only if a current launcher or this execution selects it.
- Keep active `.agents/skills/**`, `.pi/**`, `.mcp.json`, `.lean-ctx.toml`,
  `.mempalaceignore`, hooks, and CI metadata unless their own consumer audit
  proves them unused.

Delete `.cursor` agents/hooks/scripts/MCP configuration and root `.astro` in the
same retirement slice as `.acdd`; the operator explicitly retired their
behavior and waived equivalence/consumer proof. Add only generated root
`.astro/**` to ignore policy and do not delete `website/.astro` by pattern.

Commerce migration is decision-by-decision and cross-repository: record source
path/digest, Commerce and Traverse repository SHAs, retained/rejected rationale,
destination Planner ID, and unresolved dependency for every section. Validate
Commerce claims against current Commerce and Traverse claims against an
immutable Traverse revision. Delete the Cursor plan only after independent
content-equivalence review.

### Metadata gates

- zero tracked or untracked `.acdd` and `.kilo/acdd` paths without exceptions;
- zero surviving `.acdd` readers, writers, routes, or command examples anywhere
  in the repository;
- zero tracked `.cursor` and `.codebase-memory` paths except the temporarily
  retained Commerce plan before its separately gated migration;
- zero executable ACDD routes or write paths;
- native Kilo roles resolve;
- test-writer gate accepts an external ledger path;
- generated local directories are ignored;
- `git diff --check` passes.

## Phase 3 - Freeze Branch-Wide Metrics and Defect Candidates

Measure from base `26c5de9b`, not from the last commit.

For every owner record:

1. Base and target test files.
2. Base and target test LOC using the same file classifier.
3. Base and target static `test_*` definitions.
4. Base and target collected unique nodeids where both revisions can execute.
5. Production files and production LOC changed.
6. Test/support files and test LOC changed.
7. Required resource lanes and current skip/xfail inventory.
8. Candidate production defects.

Use one versioned `metrics.v1` classifier recorded in the external manifest:
physical LOC for tracked Python production and Python tests/support/fixtures,
with migrations and shell/harness reported separately. Exclude generated,
vendored, `.acdd`, metadata evidence, caches, lockfiles, and binaries. Record
include/exclude paths, command/version, rename treatment, and reconciliation to
`git diff --numstat`. Deduplicate root tests through their assigned owner/root
category.

The required table compares `26c5de9b..target`. An optional second table may
compare `c9b54f8..target` to isolate owner-refactor churn, but every row and final
report must label the two ranges explicitly.

Accept a production bug only when all are present:

- an externally observable incorrect pre-fix behavior;
- a bounded production hunk that changes that behavior;
- a regression test or independently reproducible pre-fix failure;
- a post-fix verification command;
- one owner and one deduplicated defect contract.

Features, refactors, test-only corrections, generated evidence, and commit names
do not increase the production bug count. Produce exact counts only after this
hunk-level audit. Known initial candidates include Core nested bootstrap secret
sanitization and stream cancellation, plus Router AutoExtract runtime-port
restoration and ExecuteNode authorization order/identity validation.

Track production defects and test/harness defects separately. Every candidate
has owner, severity, accepted/rejected/duplicate/unresolved status, rationale,
reproduction, and disposition. Require
`accepted + rejected + duplicate + unresolved = candidates`; unresolved
critical/high/medium candidates block handoff. Owner bug counts are accepted
production rows only. Report test/harness defect counts separately.

## Phase 4 - Owner-by-Owner Test Health Audit

### Review waves

Use five read-only owner reviewers concurrently. A sixth and seventh reviewer
may be added only for root/harness reconciliation or an independent security
review.

Suggested waves:

- Wave A: Core, CLI, Shield, Worker, Spatial.
- Wave B: Brain plus benchmarks, Forge, Router, Commerce, RAG.
- Wave C: root cross-service tests, harness/CI, and one independent integration
  ownership reviewer.

Each reviewer receives exact SHAs, owner paths, frozen nodeids, marker/skip
inventory, static commands, required resources, and a prohibition on edits.
Each returns findings first, with exact paths/lines, severity, reproduction,
production seam, and required lane.

A reviewer may cover multiple owners, but every owner receives a separate
immutable review record, command/evidence bundle, disposition, reviewed target
SHA, and independent sign-off. Any post-review owner change invalidates that
owner's sign-off.

### Required audit dimensions

- collection/import collisions and assertion-rewrite warnings;
- hidden or unconditional skips/xfails;
- fixture scope, monkeypatch/env leakage, mutable global state;
- fake/private seam bypass and implementation-shaped assertions;
- async task, subprocess, thread, socket, temp-worktree, and container cleanup;
- fixed sleeps, retries masking races, and excessive timeout behavior;
- database/schema/Redis/Temporal/index isolation;
- markers matching actual resource requirements;
- persistence, auth, migration, RLS, queue, and cross-process claims proven at
  the required real boundary;
- type correctness of tests, fixtures, and doubles;
- duplicated tests and retained unique failure/security dimensions.

### Owner audit commands

Run from repository root with `UV_CACHE_DIR=/tmp/contextunity-uv-cache`.
Pytest commands append `-q --tb=line --strict-markers --timeout=60`; heavy
commands use their owned runner or `--timeout=120`. Static means `ruff check`,
`ruff format --check`, and `basedpyright --project pyrightconfig.json --warnings`
over every listed source/test scope.

| Owner | Pytest target | Static scope | Required additional command/decision |
| --- | --- | --- | --- |
| Core | `packages/core/tests` | `packages/core/src packages/core/tests packages/core/tests_support` | explicit N/A or mapped root transport/live tests |
| CLI | `packages/cli/tests tests/integration/cli` | `packages/cli/src packages/cli/tests tests/integration/cli` | complete subprocess/supervisor lifecycle target, serialized with Forge process tests |
| Brain | `services/brain/tests` | `services/brain/src services/brain/tests services/brain/benchmarks` | `python3 scripts/test_gate.py live brain` |
| Brain benchmarks | `services/brain/benchmarks` | included with Brain | dedicated `BRAIN_TEST_DSN`; required mode cannot skip |
| Forge | `services/forge/tests` excluding named heavy/release nodes | `services/forge/src services/forge/tests` | `python3 scripts/test_gate.py mcp`; release mode when required |
| Router | `services/router/tests -m 'not integration_live'` | `services/router/src services/router/tests` | `python3 scripts/test_gate.py live router` |
| Shield | `services/shield/tests` | `services/shield/src services/shield/tests` | explicit N/A unless a real external boundary is claimed |
| Worker | `services/worker/tests` | `services/worker/src services/worker/tests` | `tests/integration/worker/temporal`; owned Docker runtime command separately |
| Commerce | `extensions/commerce/tests -m 'not integration_live'` | `extensions/commerce/src extensions/commerce/tests` | dedicated `COMMERCE_TEST_DSN` migration/cascade command; zero required skips |
| RAG | `extensions/rag/tests` | `extensions/rag/src extensions/rag/tests` | explicit N/A until live persistence is claimed |
| Spatial | `extensions/spatial/tests` | `extensions/spatial/src extensions/spatial/tests` | package/import/version contract is sufficient; runtime/live N/A |
| Root | `tests -m 'not integration_live' --ignore=tests/integration/worker/test_live_runtime_execution.py` | `tests tests_support` | partition live modules among Brain, Router, Worker, Commerce; no duplicate execution |
| Infrastructure | `infrastructure/ansible/tests tests/test_infrastructure_operational_contracts.py` | `infrastructure/ansible/tests tests/test_infrastructure_operational_contracts.py` plus changed Python infrastructure helpers | Docker/Compose or deployment validation only when its owned files changed; non-Python templates use their owning validator |
| Test harness | focused `tests/test_test_gate.py` and installer contracts | `scripts/test_gate.py`, `tests/tooling`, `tests_support`, and focused harness tests | Ruff/BasedPyright and representative routing/resource scenarios; live execution delegated to owner rows |

Freeze exact full and normalized nodeids before edits. After edits, classify
removed/rewritten/added IDs and explain collection changes; do not require a new
framework or preserve old ACDD replacement ledgers.

### Owner execution loop

For each owner independently:

1. Collect and freeze sorted nodeids.
2. Run Ruff format/check and BasedPyright over source plus tests.
3. Run the smallest focused tests for each finding.
4. Run the complete hermetic owner suite.
5. Run required resource lanes with fail-closed environment checks.
6. Fix verified test defects in test-owned paths.
7. Fix verified production defects only in a separate owner production patch and
   add/link the regression test.
8. Rerun focused, owner, static, and required live gates.
9. Obtain independent review of the frozen owner diff.
10. Update external nodeids, metrics, bug table, and caveats.

Writing is sequential in the primary target worktree by default. Parallel
writers require separate disposable worktrees, disjoint approved hunks, and an
explicit merge order. Five active agents is the normal cap; use six or seven
only for disjoint read-only reviews when five slots are already useful.

An owner is not healthy merely because its suite is green. Closure requires no
unresolved high/medium findings, no unexplained collection loss, no required
skip, no static errors/warnings in touched files, and no leaked resources.

Capture lightweight before/after cleanup evidence appropriate to the lane:
owned processes, Docker resources, temporary worktrees, database/schema,
Redis prefix, Temporal namespace/task queue, or Forge runtime root. Unexpected
remaining owned resources fail the lane; do not build a general allocator.

### Resource isolation

- PostgreSQL: unique database per owner/reviewer/run; never share migration or
  RLS-mutating databases.
- Commerce: dedicated `COMMERCE_TEST_DSN` database.
- Brain/root: separate `BRAIN_TEST_DSN` databases.
- Redis: unique run prefix or database; never global-flush another lane.
- Temporal: unique namespace and task queue.
- Compose: unique `COMPOSE_PROJECT_NAME` and ports/network.
- Forge: unique runtime/index/temp roots.
- Process-heavy Forge and CLI lanes run serially per machine when they can
  interfere through signals, ports, Git configuration, or shared runtime roots.

## Phase 5 - Harness and CI Redesign

Do not build a new test framework, coverage manifest, lane DAG, allocator service,
or performance telemetry system. Keep one small shell-owned change selector used
by pre-push and CI. It maps changed paths to existing commands, prints its
selection, and supports explicit `--all-fast`, `--owner <name>`, and `--heavy
<name>` overrides.

### Change-to-command table

All pytest commands use
`UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest -q
--tb=line --strict-markers`. Commerce may run from its package root when its uv
environment requires that.

| Owner/path trigger | Fast command target | Heavy command, only when relevant paths changed or explicitly requested |
| --- | --- | --- |
| `packages/core/**` | `packages/core/tests` | none unless changed root integration ownership requires Redis/live proof |
| `packages/cli/**` | `packages/cli/tests` excluding `CLI_PROCESS_TARGETS` | run `CLI_PROCESS_TARGETS` plus `tests/integration/cli` once; serialize with Forge process tests |
| `services/brain/**` | `services/brain/tests` | `python3 scripts/test_gate.py live brain`; benchmarks only for benchmark/storage/performance paths or release |
| `services/forge/**` | `services/forge/tests` excluding named heavy/release nodes | existing Forge MCP-heavy runner for MCP/process/index paths; release storage test only for Code Map/storage/release paths |
| `services/router/**` | `services/router/tests -m 'not integration_live'` | Router Redis gate only for Redis/checkpoint/registration/durability paths |
| `services/shield/**` | `services/shield/tests` | only a separately proven external boundary; otherwise none |
| `services/worker/**` | `services/worker/tests` | Temporal directory for Temporal/orchestrator paths; Docker runtime for runtime/Compose paths |
| `extensions/commerce/**` | full `extensions/commerce/tests -m 'not integration_live'` | dedicated Commerce PostgreSQL migration/cascade command for migration/model/Postgres paths |
| `extensions/rag/**` | `extensions/rag/tests` | none until a real external persistence claim is admitted |
| `extensions/spatial/**` | `extensions/spatial/tests` | none; package-contract evidence is sufficient while no runtime exists |
| `tests/**`, shared test config/support | smallest mapped owner/root targets; unknown ownership selects all fast suites | mapped resource command only when changed path owns that resource |
| `packages/core` shared API/proto/type changes | Core, CLI, Brain, Forge, Router, Shield, Worker, Commerce, and RAG fast targets | no automatic heavy run without a changed resource contract |
| root `pyproject.toml`, pytest config/conftest, shared test support, or dependency lock | every owner fast target, including Spatial and root non-live | no automatic heavy run |
| documentation-only changes anywhere (`*.md`, `*.rst`, service docs, `AGENTS.md`, website content) | no pytest; this rule has precedence over owner globs | none |
| agent metadata only | no owner pytest unless a changed executable script/config affects tests | none |

Use a single path list/function for Forge heavy selection; pre-push, the normal
gate, and the explicit runner must not maintain separate copies.

`CLI_PROCESS_TARGETS` is one list in that selector and contains the current
process/supervisor files discovered during audit: package tests matching
`test_forge_docs_worker_*`, `test_local_supervisor_shutdown.py`,
`test_mcp_brain_process.py`, `test_mcp_brain_runtime_processes.py`, and
`test_tui_restart.py`, plus all `tests/integration/cli`. The fast command passes
explicit `--ignore` arguments for these package files; the process command runs
the same list exactly once. Audit the remaining package subprocess users before
finalizing the list, but never maintain a second copy.

The Commerce PostgreSQL command is explicit and fail-closed:

```bash
test -n "${COMMERCE_TEST_DSN:-}" || exit 2
report="$(mktemp)"
trap 'rm -f "$report"' EXIT
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest \
  extensions/commerce/tests/test_taxonomy_migration_postgres_live.py \
  extensions/commerce/tests/harvester/test_currency.py::DealerSourceCurrencyRateTest::test_dealer_delete_cascades \
  -q --tb=line --strict-markers --timeout=120 --junitxml="$report" || exit $?
python - "$report" <<'PY'
import sys
import xml.etree.ElementTree as ET

root = ET.parse(sys.argv[1]).getroot()
skipped = sum(int(suite.get("skipped", "0")) for suite in root.iter("testsuite"))
raise SystemExit(1 if skipped else 0)
PY
```

Move/remove the unconditional skip before admitting the cascade nodeid. A skip
from either required Commerce nodeid fails this command.

### Simple runner rules

- no changed test-relevant path means no pytest;
- one changed owner runs only that owner's fast suite plus directly mapped root
  contract tests;
- shared Core/API changes run dependent owners' fast suites;
- heavy commands never run because an unrelated service changed;
- missing merge base or unknown test-relevant path selects all fast suites, not
  every live environment;
- an explicitly selected heavy command fails before pytest when required env is
  missing, fails on zero selected tests, and treats required skips as failure;
- ordinary in-process commands always exclude `integration_live`;
- process-heavy CLI and Forge commands run serially;
- live commands run serially by default. Parallel live execution is allowed only
  when the caller already provides distinct databases/namespaces/projects;
- print selected owners, reasons, skipped owners, and heavy commands before run;
- preserve the first failure and perform bounded cleanup.

### Lightweight optimization acceptance

On the same machine, record one before/after timing for: docs-only change, one
ordinary owner change, one Forge-heavy change, and one live-owner change. Accept
the runner when docs-only performs no pytest, ordinary owner selection does not
start Docker/live services, heavy work is selected only for its owning paths,
and no scenario runs duplicate pytest targets. Timing is orientation only; do
not add a metrics service or hard-coded machine-independent budget.

### Known routing fixes

- add first-class full Commerce, RAG, and Spatial owner jobs;
- add Brain benchmark and capability routing;
- replace Router directory-wide ignores with explicit resource ownership;
- route Router Redis, Worker runtime, and Temporal independently;
- unify Forge heavy/release selection between local and CI;
- include tests in every owner static job;
- fix Commerce `.mise.toml` test target and quiet-first package defaults;
- resolve the root early-import `PytestAssertRewriteWarning`;
- classify the permanently skipped Commerce cascade test as PostgreSQL live;
- remove stale dynamic skips that only preserve deleted implementation history.

Add small selector tests for representative path inputs: docs-only, each owner,
shared Core/API, Forge-heavy, Router-Redis, Worker-Temporal/runtime,
Commerce-Postgres, unknown path, and missing merge base. CI calls the same
selector or its shared path function so an extension-only change cannot bypass
its owner suite.

Run `./scripts/collect-llm-context.sh` after code/docs stabilize.

## Phase 6 - Reconstruct the Commit History

Do not preserve `.acdd`, generated graph/index state, root defect ledgers, or
other approved deletion-manifest paths in an evidence commit.

### Target checkpoint

1. Complete metadata retirement, owner fixes, harness changes, metrics, and all
   review gates in the isolated target worktree.
2. Produce machine-readable `base-to-input`, `input-to-target`, and
   `base-to-target` path inventories. Every deletion records owner, reason,
   replacement/consumer decision, approval, and explicit old/new rename pair.
   An unclassified deletion blocks reconstruction.
3. Inspect porcelain-v2 status including untracked/ignored candidates, stage the
   complete intended target tree, and reconcile the index with deletion and
   metadata dispositions.
4. Stop for explicit authorization naming the target checkpoint commit and
   backup ref. Create the checkpoint, record its commit and tree object IDs, and
   create a namespaced backup ref.
5. Write and verify an external `git bundle` in an operator-approved durable
   path outside `/tmp` and outside the shared Git common directory.
6. Create a disposable clone with no valid push URL and no push-capable hooks or
   aliases. Record protected branch/ref object IDs.
7. In the disposable clone, use the checkpoint Git tree directly to populate
   index/worktree, then reset only the index to base so binary files, modes,
   symlinks, deletes, and renames are preserved. Do not rely on an unspecified
   textual patch or accept three-way-resolved hunks.
8. Stop for explicit authorization naming the reconstructed commit stack and
   new `rewrite/*` ref before creating commits.

### Commit allocation

Use this dependency order, omitting an empty category:

1. `chore(agents): retire ACDD and stale generated metadata`
2. Core feature/refactor production commit(s)
3. `test(core): reshape and strengthen Core coverage`
4. `fix(core): <verified defect summary>` including its regression tests
5. Brain feature/refactor, `test(brain)`, then verified `fix(brain)` with tests
6. Shield feature/refactor, `test(shield)`, then verified `fix(shield)` with tests
7. Router feature/refactor, `test(router)`, then verified `fix(router)` with tests
8. Worker feature/refactor, `test(worker)`, then verified `fix(worker)` with tests
9. Forge feature/refactor, `test(forge)`, then verified `fix(forge)` with tests
10. Commerce feature/refactor, `test(commerce)`, then verified `fix(commerce)` with tests
11. RAG feature/refactor, `test(rag)`, then verified `fix(rag)` with tests
12. CLI feature/refactor, `test(cli)`, then verified `fix(cli)` with tests
13. Spatial test commit only if its retained package contract changed
14. `test(integration): cover cross-service runtime contracts`
15. `chore(test-harness): add change-aware owner test selection`
16. `chore(infra): align test and service operations`
17. `docs: align current architecture and verification guidance`

Derive the final order from actual imports/config consumers. A prerequisite must
precede its consumer even when that changes the list above. Every intermediate
commit must collect and pass its stated focused/static checks.

Root integration tests are allocated by exercised runtime boundary. Tests that
prove multiple services remain in `test(integration)`. Files mixing feature and
bugfix hunks require patch-level staging. Generated API/repo maps land after the
source they describe.

### Bugfix commit bodies

Every `fix(<owner>)` body contains one bullet per accepted defect. Each bullet
uses one to three sentences describing pre-fix behavior, correction, and the
regression boundary. The number of bullets must equal that owner's accepted
`bugs.tsv` rows. Do not infer bullets from historical commit subjects.

Every fix commit includes the minimal regression test for every body bullet.
Record that the regression test fails against the fix commit's first parent for
the expected reason and passes on the fix commit. Move prerequisite refactors to
an earlier commit; no separate test-refactor commit may be required to prove a
fix already claimed.

### Rewrite gates

- every `base..target` hunk or whole-blob transition is allocated exactly once;
  paths may span commits, and a compact allocation ledger records commit, path,
  hunk/range or blob transition, and resulting intermediate blob;
- every commit passes `git diff --check` and its focused tests;
- commit messages match repository style and describe actual hunks;
- no evidence/generated metadata commit exists;
- final rewritten tree object ID and `git ls-tree -r -z --full-tree` output
  exactly match the accepted target checkpoint, including modes, symlinks,
  binaries, deletes, and zero unintended gitlinks;
- `git range-diff` and path-allocation report are reviewed independently;
- full default/live/release gates required by changed owners pass on rewritten
  HEAD;
- current branch is not replaced and nothing is pushed before final approval.

Stop separately for explicit authorization before updating/replacing any
existing branch ref. Fetch the upstream again first and require its object ID to
match the frozen value; any future push uses a separately authorized lease, not
the reconstruction authorization. The approved command must name destination
remote/ref and use `--force-with-lease=<destination-ref>:<approved-oid>`; implicit
leases, plain `--force-with-lease`, and `--force` are forbidden.

## Phase 7 - Final Independent Review and Handoff

Run up to seven read-only reviewers in parallel with disjoint briefs:

1. Core/CLI and shared type boundaries.
2. Brain and PostgreSQL lifecycle.
3. Forge process/index/durable jobs.
4. Router execution/security/Redis.
5. Shield and Worker security/runtime.
6. Commerce, RAG, and Spatial.
7. Root harness, CI, metadata deletion, metrics, and history allocation.

Then run one synthesis pass that deduplicates findings and blocks completion on
any unresolved critical/high/medium issue, unexplained test-count loss,
required skip, missing bug evidence, metadata residue, or tree mismatch.

The handoff reports:

- base, input, target, and rewritten SHAs;
- owner test cases/modules/LOC before and after, with counting caveats;
- accepted production bug count and linked fix commit per owner;
- owner/static/live/release results and skips;
- deleted metadata manifest and residual metadata decisions;
- final ordered commit list;
- independent review findings and resolutions;
- push status. Push remains a separate explicitly authorized action.

## Completion Criteria

- Every owner, including Commerce, has independent collection, static, full
  hermetic, and required real-resource evidence; Spatial may record runtime/live
  as N/A while its package/import/version contract passes.
- No required test is skipped, silently deselected, or omitted by path drift.
- Verified test and production defects are fixed and independently reviewed.
- Metrics cover the whole merge-base range and do not count generated evidence.
- `.acdd` and obsolete adapter surfaces are absent and cannot be recreated by
  active instructions.
- The harness has one small change selector, no duplicated heavy path lists, and
  fail-closed explicit heavy commands.
- Final history is service-owned, bugfix bodies are evidence-backed, and the
  rewritten tree matches the accepted target exactly.
- No push occurred without separate authorization.
