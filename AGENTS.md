# ContextUnity — Agent Instructions

Keep task scope and completion evidence with the current work. Live source,
contracts, and tests define runtime truth.

## Worktrees and Git permissions

Worktrees live at `.worktrees/<milestone-prefix>-<slug>` for milestones and `.worktrees/<milestone-prefix>-<task-slug>` for concurrent tasks.

### Permitted Git operations inside active milestone workflows

- Worktree isolation:
  - Every concurrent task MUST be claimed and developed inside its own dedicated worktree:
    `git worktree add .worktrees/<milestone-prefix>-<task-slug> -b task/<task-slug>`
  - Pass the explicit worktree path to claim: `acdd claim <node_cursor> --worktree "$PWD/.worktrees/<run_name>-<task_ref>"`.
  - Bootstrap dedicated virtual environment inside the worktree (instant via pre-warmed local uv cache, ~1s):
    `cd .worktrees/<run_name>-<task_ref> && uv sync --frozen --all-packages`
  - Never symlink parent `.venv` into task worktree: workspace editable `.pth` files would point to parent worktree source rather than task worktree code. Always run tests and tools via `.venv/bin/pytest` or `uv run`.
  - Never develop concurrent or multiple tasks directly in the primary workspace root.
  - If a task is blocked, its changes remain isolated in its own worktree; do not leave dirty or uncommitted files in the primary workspace root.
- Task commits:
  - Depending on `git.commit_mode` (`plumbing | cli | manual`), ACDD either creates the delivery commit on `acdd submit` (`save.post: commit`) or verifies `HEAD^{tree}` against the candidate tree; do not create duplicate commits.
  - Snapshot immutability: Never modify files during `deliver` stage or after `review`. Any edit triggers `TASK_CANDIDATE_MISMATCH`. If delivery fails or candidate drift occurs, rebind via `acdd reopen` or `acdd rollback` before resubmitting.
- Milestone landing: In the primary worktree, fast-forward the milestone branch (`git merge --ff-only <milestone-branch>`). Only after the fast-forward succeeds, remove the milestone worktree (`git worktree remove .worktrees/<milestone-prefix>-<slug>`) and delete the milestone branch (`git branch -d <milestone-branch>`).

### Operations requiring explicit user approval

- Commits on primary tracking branches outside ACDD automated delivery.
- Dangerous Git operations: History rewrites (`git reset --hard`, destructive rebases, force pushes), branch deletion outside task/milestone cleanup, and repository-level state clearing require explicit user approval.
- Remote publications: `git push`, tagging, releases, and credential publication require explicit user approval.

## Repository authority

- Apply [docs/architecture/delivery-readiness.md](docs/architecture/delivery-readiness.md)
  and [docs/architecture/code-quality.md](docs/architecture/code-quality.md).
  A completion claim requires a production caller, runtime gate, config
  resolution, fail-closed boundaries, and fail-path tests.
- For architecture design, refactors, or component changes, read
  [docs/adr/index.md](docs/adr/index.md) and the relevant accepted ADRs before
  choosing an approach or making the first edit. Record their numbers and
  concrete constraints in the task plan or Contract. Recheck them when scope
  or ownership changes, and verify the change against them during review.
- Load the `AGENTS.md` owned by every package/service being edited.
- Record task scope, evidence, and blockers in the current work record. Use live
  code, contracts, and tests for runtime truth.
- Update relevant docs with behavior, API, type, config, or workflow changes.
- Commerce catalogue database uses clean-slate authority (`0001_initial`): agents do not maintain backwards migration chains or legacy data preservation for catalogue tables; data is re-imported from adapters.

## Documentation and tasks

Read [docs/AGENTS.md](docs/AGENTS.md) for plan taxonomy, milestone admission, and gate order.
Load `acdd` before code discovery or task operations, then follow the claim's `workflow_guidance`.
Run the commands in [docs/runbooks/acdd.md](docs/runbooks/acdd.md).
Commerce plans and milestones stay under [extensions/commerce/docs/AGENTS.md](extensions/commerce/docs/AGENTS.md).
Traverse keeps its own plans and milestones in that repository (`projects/traverse`).

## Tool routing and code exploration

Agents MUST use ContextUnity ACDD MCP (`contextunity-acdd` MCP server tools or flat `acdd` CLI) for all code discovery, symbol resolution, architecture navigation, and gate lifecycle management:
- Symbol lookup and structural impact: `code_map_*` (`code_map_search`, `code_map_inspect`, `code_map_impact`, `code_map_query`).
- AST code patterns: `ast_grep_search` (or `ast-grep`).
- Run and gate lifecycle: `acdd_*` MCP tools (`acdd_state`, `acdd_claim`, `acdd_verify`, `acdd_submit`, `acdd_blackboard`) or flat `acdd` CLI (`start`, `claim`, `verify`, `submit`, `next`, `status`, `show`, `integrate`, `blackboard`).
- Source reads and execution: `acdd_read` and `lean-ctx` (`ctx_read`, `ctx_shell`).
- Ad-hoc grep/glob scripts for code discovery are prohibited when ACDD MCP is active.

## Docstrings

- MUST describe what the named class or callable actually does: its inputs,
  effects, return value, and failure conditions. Verify each claim against live
  implementation.
- MUST NOT list components it never calls, absent integrations, or hypothetical
  implementations. State a limitation only when it changes the caller contract
  or a security boundary.
- MUST use affirmative, direct wording in documentation and docstrings. Remove
  rhetorical contrasts and explanations of absent behavior. Preserve explicit
  validation failures, denials, and security boundaries where they define the
  current contract.

## Tests

Read [`TESTS.md`](TESTS.md) before placing, moving, or running tests. It is the
single authority for test taxonomy, markers, commands, and gate routing. The
nearest package/service `AGENTS.md` may add only owner-local invariants.

## Development workflow

For an explicit `/acdd` request, require successful runtime admission before
dispatching work. On activation or admission failure, stop and report the error;
do not substitute ordinary agents or direct edits without explicit user approval.

Follow the active `GateProfile` (`.acdd/profile.yaml`, inheriting `code` for
`blueprint_synthesis.synthesize -> blueprint_synthesis.review -> build -> review
-> deliver` with `rearchitect` drift recovery, then `run_tests ->
integration_review -> handoff` and `polish` on terminal failure). Roles and
models come from `.acdd/profile.yaml`.

- **Worker self-claim & thin coordinator prompt**: The coordinator session MUST
  NOT call `acdd_claim` / `acdd claim` on a subagent's behalf or pre-author
  review payloads; launch workers with `(run, node_cursor, worker, worktree)`
  and instruct them to claim their own gate first, read `docs.instructions`,
  `ClaimResp.contract`, `ClaimResp.guidance`, `pre_task_slice`, and `blackboard`,
  and execute edits, `acdd_verify`, and `acdd_submit` inside `ClaimResp.worktree`.
- **Blueprint & build seam proof**: Complete `blueprint_synthesis` (recording
  the architectural decision on `acdd_blackboard` and populating `proof.tasks`)
  before claiming tasks. Author compiling, passing focused seam tests alongside
  production code directly in `build` (`code.seam`, `exit_code == 0`,
  `max_net_loc` budgets) without separate runtime-red `contract` steps.
- **Clone, dead-tail & budget discipline**: Run `code_map_query(operation="duplicates")`
  and `code_map_query(operation="dead_tails")` before submitting `build` or
  passing `review` / `integration_review` (workspace-wide on `integration_review`).
  Builders MUST NEVER self-approve `BUDGET_OVERRIDE`; escalate via
  `acdd_blackboard` (`topic: decisions`) when clean shared logic exceeds
  `max_net_loc`. Use `acdd extend-scope` autonomously within admitted roots when
  implementation or verification requires an adjacent file.
- **Builder continuity & linear integration**: Reuse the builder session when
  routing `review` defects back to `build`. Land completed task branches into
  the run branch strictly via linear `rebase-ff` before `run_tests`.

For multi-owner work or any public-interface, security, persistence,
concurrency, migration, or compatibility change, read the admitted ACDD task,
its `ClaimResp.guidance`, the owner's runbook, and the relevant ADRs before the
first production edit. Record the risk preflight, unresolved authority questions,
production callers/backends, failure semantics, exact gates, and evidence
artifacts in the task slice or blackboard.

Avoid micro-cycles: deliver comprehensive slices with coherent review evidence.
Use [delivery readiness](docs/architecture/delivery-readiness.md),
[type boundaries](docs/architecture/type-boundaries.md),
[`TESTS.md`](TESTS.md), and
[independent review](docs/testing/independent-review.md) for their owned rules.

Before a non-trivial production, configuration, or test edit, identify the
owning module, current callers, configuration resolution, and relevant tests
from live source. Verify material code claims in exact source ranges; record
any inspection gap. Reviewers use the same current-source evidence.

For codebase orientation, symbol lookup, and relationship discovery, load
global `acdd`, then
[`.agents/skills/acdd/ADDON.md`](.agents/skills/acdd/ADDON.md).

For a non-trivial code, schema, configuration, or test change, load
global `code-quality`, then
[`.agents/skills/code-quality/ADDON.md`](.agents/skills/code-quality/ADDON.md).

Never mine or sync ContextUnity source/docs into MemPalace.
`mempalace-cu` is the repository-local ContextUnity palace view. Use search,
KG queries, diary reads, and concise diary notes only. Treat retrieval as
candidate historical context and validate it against current repository
authority and source before relying on it. Do not treat it as Contract, review,
or runtime evidence; do not mine, sync, mutate the KG, or add corpus drawers.

For delegated delivery, the primary coordinates Builder and Reviewer sessions,
consolidating findings into a single repair wave. However, when delegation creates
micro-cycles or when a fix is small and bounded, the primary agent MAY edit production
code and tests directly to break deadlocks and converge swiftly.
When a commit is explicitly authorized, load the shared `commit-workflow` skill. Load `close-review-findings` before fixing a defect or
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
