---
name: commit-workflow
description: "Create intentional, reviewable Git commits in the ContextUnity workspace. Use when the user asks to stage, split, commit, amend, or prepare multiple commits across contextunity and planner, especially with a dirty worktree or repo-wide hooks."
---

# ContextUnity Commit Workflow

Use this sequence whenever the user explicitly authorizes commits. The goal is
reviewable architecture slices without losing unrelated work or rediscovering how
the repository hooks behave.

## 1. Establish ownership and repository boundaries

1. Read the active `AGENTS.md` files and confirm the real Git root.
2. Treat `contextunity/` and `planner/` as separate repositories. Never combine
   them in one commit or run Git commands from the workspace parent.
3. Inspect before changing the index:

   ```bash
   git status --short
   git diff --stat
   git diff --cached --stat
   git log -10 --format='%h %s'
   ```

4. Assume every existing unstaged/staged/untracked change is intentional. Do not
   restore, reset, delete, amend, or rebase work that the user did not authorize.
5. If the request is “commit all changes”, inventory all paths and assign every
   path to a commit before staging. If scope is narrower, leave unrelated paths
   untouched.

## 2. Design the commit series

Split by architecture outcome, not file extension or arbitrary line count.
For a decomposition-only commit, require behavior-preserving split evidence:
unchanged old AST bodies/signatures/docstrings/comments, public-import parity,
and unchanged test collection. Never label a commit mechanical or
behavior-preserving when it also condenses conditions, renames locals, extracts
new behavioral helpers, changes documentation, or otherwise rewrites old code.
Move those changes to a separately authorized commit.
Typical order for a cross-service ContextUnity change:

1. workflow/build infrastructure required by later snapshots;
2. Core contracts, proto/SDK, manifest and shared types;
3. cross-service auth/security contract;
4. Brain persistence/runtime;
5. Router callers/runtime;
6. Worker PATH L/PATH T runtime;
7. CLI/Forge product surfaces;
8. integration fixtures and evidence;
9. generated and human documentation.

Change the order when dependencies require it. A commit should answer one review
question and include its focused tests. Avoid mixing planner changes into this
series; commit planner milestones/tasks separately.

Good message shape:

```text
<type>(<scope>): <imperative architectural outcome>

Explain why the slice exists, the important ownership/contract decision, and the
runtime or failure behavior it preserves. Do not repeat a file list.
```

Use `feat`, `fix`, `refactor`, `test`, `build`, `docs`, or `chore` according to the
observable change. Keep the subject concise; use the body for design context.

## 3. Decide the end-of-session gate before creating commits

Once implementation and focused verification are complete, but **before**
staging or creating the commit series, decide whether the integrated worktree
needs a pre-push gate. Present the recommended level and its cost/scope to the
user, then ask for approval. Do not start either pre-push mode without that
approval unless the user already explicitly requested the corresponding gate.

Choose among these levels:

| Level | Use when | Command |
|-------|----------|---------|
| **No pre-push** | Docs/Planner/generated-index-only changes; skill or prompt text; repository metadata; a narrowly isolated refactor/config edit already covered by focused tests and static checks; or the same integrated snapshot already has fresh green gate evidence | none |
| **Standard pre-push** | Product source or tests changed across runtime/module boundaries; shared Core contracts; Router/Worker/Shield/Forge/CLI behavior; MCP/plugin executable code; test runners/hooks; or several independently tested slices are about to become one commit series | `./scripts/hooks/pre-push` |
| **Live-Postgres pre-push** | Brain/Postgres persistence, SQL/migrations, RLS or tenant isolation, storage administration, SQLite/Postgres parity, or a task/PR explicitly claims prod-like Postgres evidence | `CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push` |

These are decision boundaries, not filename shortcuts. A Markdown change that
alters an executable agent workflow may need focused workflow tests; a YAML or
config change read by production may need the standard gate. Conversely, a
small implementation change with strong focused contract/integration evidence
does not automatically require repository-wide pre-push. Explain the concrete
risk covered by the recommended level.

The standard gate runs the repository's unit/inproc suites plus Commerce guards
and forcibly disables live Postgres even if Compose is already reachable. It
includes in-process integration tests collected under the normal test roots,
but it does not prove prod-like Postgres, live Redis, Temporal, or a full PATH T
service mesh.

The live mode runs the same gate with live Postgres enabled. It starts only
Compose `postgres`, verifies protocol reachability, and uses either the host DSN
or the Docker-network pytest fallback. It fails if Postgres cannot be used. Do
not select it merely because Docker is available, and do not describe it as a
full-stack or Compose E2E test.

Live Redis, Temporal, provider calls, and full Compose E2E are separate,
explicitly authorized evidence lanes. Run them only when the changed feature or
task DoD claims that surface and the user agrees to the additional environment,
cost, and time.

Treat the approved gate as a barrier before staging and commit creation. If it
fails, fix the integrated worktree first and fold those fixes into the planned
thematic commits; do not create the series and append a final `fix` commit for
failures the gate was intended to catch. Rerun the failed target. Before
repeating the whole gate, ask again unless the user explicitly asked to take
that gate to green. If the approved gate passes, preserve that evidence and do
not repeat it during or after commit creation unless the source snapshot changes
materially.

## 4. Normalize the index safely

- Prefer explicit `git add -- <paths>`; do not default to `git add .`.
- If mixed staging must be rebuilt, first inspect both index and worktree. Use
  `git restore --staged :/` only when the user authorized committing the entire
  current scope and no staged ownership must be preserved. This changes the index,
  not the worktree.
- Never use `git reset --hard`, `git checkout --`, or worktree `git restore` for
  commit preparation.
- After staging each slice:

  ```bash
  git diff --cached --stat
  git diff --cached --check
  git diff --cached --name-status
  git diff --cached -- <critical-paths>
  ```

Confirm no unrelated path entered the commit.

## 5. Format only the staged Python scope

Do not run a formatter blindly over the dirty repository. Format the staged Python
paths, then restage only files that were already in the slice:

```bash
git diff --cached --name-only --diff-filter=ACMR -- '*.py' \
  | xargs -r uv run ruff format --force-exclude

comm -12 \
  <(git diff --cached --name-only | sort) \
  <(git diff --name-only | sort)
```

Restage the listed intersections explicitly, then rerun `git diff --cached
--check`. Exact-content Python fixtures and generated files must be covered by
Ruff `exclude`, and explicit staged-path commands must pass `--force-exclude`;
otherwise formatting can silently corrupt fixture evidence.

## 6. Understand the hooks before splitting history

ContextUnity has two relevant checks:

- the fast staged pre-commit checks (Ruff formatting/lint and protobuf freshness);
- the pre-commit `quality-gate`, which runs repository-wide Ruff and strict typing
  plus pytest for the staged areas. `pytest-staged.sh` defaults to
  `CU_REQUIRE_LIVE=1`, so it may start Compose Postgres or use the Docker-network
  runner. Staging `scripts/hooks/*`, `conftest.py`, or Docker test-runner files
  deliberately widens its pytest selection and can make an otherwise small commit
  expensive.

Untracked future files remain visible to many tools even when tracked unstaged
changes are temporarily hidden. This can make an intermediate commit see new tests
without their later dependencies.

Preferred resolution: make the commit self-contained. When the rest of a dirty
worktree interferes with hooks, temporarily isolate it:

```bash
git stash push --keep-index --include-untracked -m 'commit-split-<scope>'
git status --short                 # staged slice only
git commit ...
git stash list | head             # verify the exact named stash
git stash pop 'stash@{0}'          # only when that exact entry is yours
```

Before stashing, ensure the staged slice has no unstaged hunks that still belong to
it. Never pop an arbitrary pre-existing stash, and never finish the task with the
temporary stash still holding the user's work.

Do not wait for a duplicate expensive `quality-gate` when the same integrated
snapshot already has fresh relevant green evidence. This commonly applies when a
commit-only request follows a completed test session, or when staging hook/runner
files widens `pytest-staged.sh` far beyond the behavioral change. It also applies
to historical intermediate snapshots that cannot pass until a later planned
commit. Do not destroy meaningful commit boundaries merely to satisfy an
artificial or already-proven snapshot. In those cases use:

```bash
SKIP=quality-gate git commit ...
```

This skips only `quality-gate`; staged Ruff and protobuf checks still run. State
the existing evidence or scope-expansion reason in the work log. Do not require an
unskipped duplicate gate merely to create the commit; follow the pre-commit
session-gate decision in section 3. Never use `--no-verify` as the normal
solution.

## 7. Verify after every commit

After each commit:

```bash
git show --stat --oneline HEAD
git status --short
```

Check that the intended paths were consumed and remaining paths still map to the
planned series. If a hook formats files, stage only those belonging to the current
slice and retry; do not absorb unrelated formatter drift.

## 8. Planner repository checks

For Planner changes, validate and commit separately:

```bash
python3 roadmap/check_drift.py
python3 roadmap/check_task_shape.py --phase phase-XX --strict
python3 .config/rebuild_index.py
git status --short
```

Run `roadmap/check_terms.py` only if that repository actually contains it; it is
not present in every Planner checkout.

## 9. Handoff

Report commit hashes and subjects in order, the final validation counts, whether
any intermediate commit used `SKIP=quality-gate` and why, and confirm both repository
worktrees are clean. Also report which pre-commit session-gate level the user
accepted or declined; do not silently run one. Do not claim completion while an
exec session or temporary stash created by this workflow is still active.
