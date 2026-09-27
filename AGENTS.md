# ContextUnity — Agent Instructions

Planning, roadmap, and portfolio-state requests load global `planner`, then
[`.agents/skills/planner/ADDON.md`](.agents/skills/planner/ADDON.md). Linear is
enabled only through this repository add-on.

## Repository authority

- Obtain explicit user approval before `git commit`, `git push`,
  `git checkout <file>`, or `git restore`.
- Apply [`../planner/contextunity/roadmap/TASK_DEFINITION_OF_DONE.md`](../planner/contextunity/roadmap/TASK_DEFINITION_OF_DONE.md)
  and [docs/architecture/code-quality.md](docs/architecture/code-quality.md).
  A completion claim requires a production caller, runtime gate, config
  resolution, fail-closed boundaries, and fail-path tests.
- For architecture design, refactors, or component changes, read
  [docs/adr/index.md](docs/adr/index.md) and the relevant accepted ADRs before
  choosing an approach or making the first edit. Record their numbers and
  concrete constraints in the task plan or Contract. Recheck them when scope
  or ownership changes, and verify the change against them during review.
- Load the `AGENTS.md` owned by every package/service being edited.
- Use `../planner/` for roadmap scope, task state, evidence, and blockers. Use
  live code, contracts, and tests for runtime truth.
- Update relevant docs with behavior, API, type, config, or workflow changes.
- Commerce catalogue database uses clean-slate authority (`0001_initial`): agents do not maintain backwards migration chains or legacy data preservation for catalogue tables; data is re-imported from adapters.

## Tests

Read [`TESTS.md`](TESTS.md) before placing, moving, or running tests. It is the
single authority for test taxonomy, markers, commands, and gate routing. The
nearest package/service `AGENTS.md` may add only owner-local invariants.

## Development workflow

For an explicit `/acdd` request, require successful runtime admission before
dispatching work. On activation or admission failure, stop and report the error;
do not substitute ordinary agents or direct edits without explicit user approval.

For multi-owner work or any public-interface, security, persistence,
concurrency, migration, or compatibility change, the primary delivery session
loads `acdd-flow` before the first production edit. Freeze the risk preflight,
unresolved authority questions, production callers/backends, failure semantics,
exact gates, and evidence artifacts in the Contract.
Author executable focused tests alongside production implementation (TDD / Developer testing);
never defer testing to an unverified post-review phase. The implementation and its
tests form a single coherent deliverable.

Start from the approved Planner architecture plan. Use Luna 6 xhigh for coding
and test-authoring agents; use SOL 6 high for independent review agents. The
direct `builder` implements the complete feature slice along with focused tests;
direct read-only `reviewer` sessions inspect the stable diff once the slice is ready.
Avoid micro-cycles: deliver comprehensive slices rather than fragmented 20-line edits.
Use [delivery readiness](docs/architecture/delivery-readiness.md),
[type boundaries](docs/architecture/type-boundaries.md),
[`TESTS.md`](TESTS.md), and
[independent review](docs/testing/independent-review.md) for their owned rules.

Before a non-trivial production, migration, configuration, or test edit, load
`contextunity-forge-mcp-tools`. Require its workspace identity gate and bounded
owner/impact evidence; record a stale or timeout response as a coverage gap.
Reviewers use the same skill for current-source and test evidence. Use a
non-Forge fallback only when the required Forge evidence is unavailable and the
gap is recorded.

Use Forge (`contextunity`) for code discovery in this worktree. Follow
`contextunity-forge-mcp-tools` instead of the global Codebase Memory instructions;
do not initialize or query `codebase-memory-mcp`. Use that skill's workspace,
freshness, coverage, and source-fallback rules.

For a non-trivial code, schema, configuration, or test change, load
global `code-quality`, then
[`.agents/skills/code-quality/ADDON.md`](.agents/skills/code-quality/ADDON.md).

Planner status and gates follow the workspace Planner routine. Do not broad-grep
Planner for orientation. Never mine or sync ContextUnity source/docs into
MemPalace; Planner-only corpus sync uses the Planner `mempalace` skill.
`mempalace-cu` is the repository-local ContextUnity palace view. Use search,
KG queries, diary reads, and concise diary notes only. Treat retrieval as
candidate historical/planning context and validate it against live Planner
authority and source before relying on it. Do not treat it as Contract, review,
or runtime evidence; do not mine, sync, mutate the KG, or add corpus drawers.

For delegated delivery, the primary coordinates Builder and Reviewer sessions,
consolidating findings into a single repair wave. However, when delegation creates
micro-cycles or when a fix is small and bounded, the primary agent MAY edit production
code and tests directly to break deadlocks and converge swiftly. When
staging or committing is explicitly authorized, load the shared
`commit-workflow` skill. Load `close-review-findings` before fixing a defect or
closing review findings, then load
`.agents/skills/close-review-findings/ADDON.md`. Load `agent-instructions`
before changing agent guidance.
For an independently authored contract-seam test, load global
`test-contract-seam`, then
[`.agents/skills/test-contract-seam/ADDON.md`](.agents/skills/test-contract-seam/ADDON.md).
For a typed test-suite split, replacement, deduplication, or removal, load
global `test-suite-refactor`, then
[`.agents/skills/test-suite-refactor/ADDON.md`](.agents/skills/test-suite-refactor/ADDON.md).
Repository-specific additions belong in `.agents/skills/<skill>/ADDON.md`; they
must extend, not shadow, the global base skill.
Run `./scripts/collect-llm-context.sh` after code/docs stabilize and before final
handoff.

## Contract invariants

- Services import shared JSON/gRPC types from `contextunity.core.types` or
  `contextunity.core.sdk.types`. Follow
  [docs/architecture/type-boundaries.md](docs/architecture/type-boundaries.md)
  for payload and typing seams.
- Use `contextunity.core.narrowing` for bare-object narrowing and
  `contextunity.core.sdk.payload` for L3 payload keys. Run the runtime boundary
  guards in type-boundaries §8.1 after typing/security refactors.
- In Shield mode, Router prompt reads use attenuated node tokens. Bootstrap
  writes require `shield:secrets:write`; prompt reads require
  `shield:secrets:read` plus Shield-side project, node, and tenant checks.
