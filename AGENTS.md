<!-- acdd:start -->
# ContextUnity — Agent Instructions

- Load the shared `acdd` skill (plus [`.agents/skills/acdd/ADDON.md`](.agents/skills/acdd/ADDON.md)) for generic ACDD MCP, CLI, and state lifecycle guidance.
- **ACDD-First navigation**: Start code and docs lookups with ACDD MCP (`code_map_*`, `ast_grep_search`, `acdd_read`, `acdd_search`, `get_doc`) when registered, or exact `acdd` CLI equivalents (`acdd search <pat> [--path <p>]`, `acdd read --selector <Sym> [<path>]`, `acdd docs get <path> [--detail compact|--section <h>]`, `acdd ast grep`, `acdd lint --categories arch,docs`) when MCP is absent (e.g. `swarm` workers). Avoid `cat`/`sed`/`sqlite3` on indexed files; reserve `rg -n` for unadmitted paths, exhaustive rename/removal sweeps, or fallback, and `read_file` for unadmitted files or narrow edit-prep fallback. Omit `-C` when already in the target worktree CWD (or export `ACDD_WORKSPACE_ROOT` / `ACDD_RUN`) and batch read-only CLI queries.
- Load `contract-planning` when authoring, auditing, or revising specs, plans, and task contracts.
- Load `test-suite-rules` before authoring, modifying, or refactoring tests.
- Load `code-quality` (plus [`.agents/skills/code-quality/ADDON.md`](.agents/skills/code-quality/ADDON.md)) before non-trivial code, schema, configuration, or test changes.
- Load `close-review-findings` (plus [`.agents/skills/close-review-findings/ADDON.md`](.agents/skills/close-review-findings/ADDON.md)) before fixing a defect or closing review findings.
- Load `agent-instructions` before revising `AGENTS.md`, `SKILL.md`, ADRs, or documentation.
- Load `commit-workflow` when a Git commit is explicitly authorized.
- Follow the [Blackboard procedure](docs/runbooks/acdd.md) and active `acdd_claim` / `acdd next` `ClaimResp.guidance` for gate sequence, proof contract, role and model selection, review contours, and workflow-specific rules.
- Read [documentation & spec taxonomy](docs/AGENTS.md) for plan collections, milestone admission, and indexing rules; read [`TESTS.md`](TESTS.md) and the owning package/service `AGENTS.md` (`packages/*/AGENTS.md`, `services/*/AGENTS.md`, `tests/AGENTS.md`) before edits.

## Spec and contract planning

When creating or revising domain specs (`docs/specs/<domain>/`), audits (`docs/specs/audit/`), backlog items (`docs/specs/backlog/`), and plans (`docs/plans/`), load `contract-planning` and follow [docs/specs/AGENTS.md](docs/specs/AGENTS.md):
- Read [docs/adr/index.md](docs/adr/index.md) and relevant accepted ADRs before choosing an approach; record their numbers and constraints in the task plan or Contract and recheck them during review.
- Audit architectural viability and essential complexity before drafting tasks; verify target owners, callers, and failure semantics against live source and tests.
- Complete `blueprint_synthesis` (recording architectural decisions on `acdd_blackboard` and populating `proof.tasks`) before claiming tasks.
- Inspect [`docs/specs/audit/`](docs/specs/audit/README.md) (`AUD-*.md`) when planning specs in an owning domain so open findings matching `owner_spec` or `affected_paths` are adopted and closed.

## Documentation scan before handoff

Before final `handoff`, reconcile affected documentation against the final diff and admitted scope using `agent-instructions`, run `./scripts/collect-llm-context.sh`, run `acdd validate && acdd docs check && acdd lint --categories arch,docs`, and write the schema-validated retrospective (`RETRO-*`, `.acdd/specs/retrospective.yaml`) to gitignored `<primary_root>/docs/memories/.retro/<workflow>/<spec_id>.md` (validated explicitly with `acdd validate <retro_rel_path>`). Never write free-form Markdown into tracked `docs/memories/` (`base: memory` collection). Review edits independently before verification.

## Worktrees and Git permissions

Worktrees live at `.worktrees/<run_name>` (or `.worktrees/<milestone-prefix>-<slug>`) for runs and `.worktrees/<run_name>-<task_ref>` for concurrent tasks. Tasks may also execute in-place (`--in-place`) when concurrent isolation is not required.

### Permitted Git operations inside active workflows

- Worktree isolation:
  - Create concurrent task worktrees via `git worktree add .worktrees/<run_name>-<task_ref> -b task/<task_ref>` and pass relative `--worktree .worktrees/<run_name>-<task_ref>` on claim (or let managed worktrees auto-create it).
  - Pass `--db /tmp/acdd-<worktree>.sqlite` consistently across `claim`, `verify`, `lint`, and `submit` when running `acdd lint` or `acdd verify` concurrently across worktrees.
  - Bootstrap each new task worktree with `uv sync --frozen --all-packages` (never symlink parent `.venv`). Run tests and tools via `.venv/bin/pytest` or `uv run`. Never leave dirty files from blocked tasks in the primary workspace root.
  - Concurrent workers share `/tmp`: keep scratch and mutation scripts in a private `mktemp -d` directory and remove only that directory.
- Task delivery:
  - With `save.post: commit`, ACDD creates the atomic delivery commit with `Acdd-Claim`; do not create duplicate commits.
  - With `save.post: none`, create scoped commits manually when authorized.
  - Candidate immutability: Never modify files during `deliver` or after `review` (`save.immutable: true`). Any edit triggers `TASK_CANDIDATE_MISMATCH`; rebind via `acdd reopen`, renew verification, and obtain independent review.
- Integration and cleanup:
  - Integrate delivered task branches into the run branch strictly via linear `rebase-ff` (`git rebase <run-branch>` followed by `git merge --ff-only <task-branch>`); remove temporary task worktrees after integration.
  - Run landing: fast-forward the run branch into `main` (`git merge --ff-only <run-branch>`), then remove the run worktree and delete the run branch.

### Operations requiring explicit user approval

- Commits on primary tracking branches outside ACDD automated delivery.
- Dangerous Git operations: History rewrites (`git reset --hard`, destructive rebases, force pushes), branch deletion outside task/run cleanup, and repository-level state clearing require explicit user approval.
- Remote publications: `git push`, tagging, releases, and credential publication require explicit user approval.

## Worker orchestration

- **Worker self-claim (`mode: subagent`)**: Do not call `acdd_claim` / `acdd claim` on a subagent's behalf or pre-author code recipes / `review_evidence` JSON payloads. Dispatch only `(run, node_cursor, worker_id, worktree)` and require the worker to: (1) claim its own gate first, (2) read `ClaimResp.contract`, `ClaimResp.guidance`, `pre_task_slice`, `unresolved_findings`, and `blackboard` (plus indexed docs/code via ACDD MCP or CLI), and (3) run all edits, `acdd verify`, and `acdd submit` inside `ClaimResp.worktree`. Coordinator calls `acdd_claim` directly only for `mode: inline` gates or dead-worker recovery.
- **Continuity, hygiene & independence**: Reuse the builder session across `review` `defect` rejections (`reuse_on_reject`); claim independent reviews with a distinct `worker_id`. Before rejecting a review, post structured `findings` on `acdd_blackboard` and pass its `blackboard_message_id`. Run `code_map_lint` (`acdd lint --categories arch,docs`) and `code_map_query(duplicates | dead_tails)` before submitting `build` or passing `review` / `integration_review`. Never self-approve `BUDGET_OVERRIDE`; escalate via `acdd_blackboard` (`topic: decisions`), and use `acdd extend-scope` autonomously within admitted roots when needed.
<!-- acdd:end -->

## Repository authority and contracts

- **Active workflows**: `.acdd/workflows/default.yaml` (domain specs in `docs/specs/{platform,router,brain,shield,worker,forge}/`), `.acdd/workflows/audit.yaml` (`--workflow audit`, structured `AUD-NNN` findings in `docs/specs/audit/`), `.acdd/workflows/hotfix.yaml` (`--workflow hotfix`), `.acdd/workflows/memory_optimize.yaml` (`--workflow memory_optimize`), `.acdd/workflows/debloat.yaml` (`--workflow debloat`), and `.acdd/workflows/docs_update.yaml` (`--workflow docs_update`). Explicit `/acdd` requests require successful runtime admission before dispatching work.
- **Readiness & boundaries**: Satisfy [delivery-readiness.md](docs/architecture/delivery-readiness.md) (production caller, runtime gate, fail-closed config/boundaries, fail-path tests) and [code-quality.md](docs/architecture/code-quality.md).
- **Type, module & error seams**: Enforce full static typing (`basedpyright --warnings`), forbid `typing.Any` and `cast()`, create explicit typed contracts/validation models wherever boundary or payload validation is needed instead of untyped dicts, split modules into single-purpose layered units ([code-quality.md](docs/architecture/code-quality.md)), and inherit shared JSON/gRPC types and `ContextUnityError` base classes from `contextunity.core` (`types.py`, `narrowing.py`, `sdk/payload.py`, [type-boundaries.md](docs/architecture/type-boundaries.md)).
- **Shield prompt boundary**: Router prompt reads use attenuated node tokens (`shield:secrets:read` + Shield-side project/node/tenant checks); bootstrap writes require `shield:secrets:write`.
- **Lockstep releases**: All workspace packages (`packages/*`, `services/*`) release synchronously at `vX.Y.Z` per [release.md](docs/development/release.md); never bump a single package independently.
- **Docstrings**: State inputs, effects, return values, and fail-closed errors directly from live implementation in affirmative present tense; do not document absent behavior or uncalled components.
- **MemPalace (`mempalace-cu`)**: Read-only historical context (`search`, KG queries, concise diary notes) verified against current source; never mine, sync, or mutate ContextUnity source/docs into MemPalace.
- **Sibling repositories**: Traverse plans live in `projects/traverse-pim`; Commerce (`EC-*`) lives in `contextunity-ext-commerce`; Knowledge Base (`BS-*`) lives in `contextunity-ext-kb`.
