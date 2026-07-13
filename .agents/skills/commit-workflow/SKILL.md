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

## 3. Normalize the index safely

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

## 4. Format only the staged Python scope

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

## 5. Understand the hooks before splitting history

ContextUnity has two relevant checks:

- the fast staged pre-commit checks (Ruff formatting/lint and protobuf freshness);
- the repo-wide `quality-gate`, which runs strict typing and selected tests against
  the visible snapshot and may invoke the Docker-mounted Postgres runner.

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

Sometimes historical intermediate snapshots cannot pass the repo-wide gate: for
example, the old HEAD has type errors fixed by a later planned commit, or a new hook
requires a runner introduced by a later build commit. Do not destroy meaningful
commit boundaries merely to satisfy that artificial snapshot. Only after the full
integrated worktree has already passed the complete gate, it is acceptable to use:

```bash
SKIP=quality-gate git commit ...
```

This skips only the repo-wide hook; staged Ruff and protobuf checks still run. State
the reason in the work log. The final committed snapshot must run the complete gate
without `SKIP`. Never use `--no-verify` as the normal solution.

## 6. Verify after every commit

After each commit:

```bash
git show --stat --oneline HEAD
git status --short
```

Check that the intended paths were consumed and remaining paths still map to the
planned series. If a hook formats files, stage only those belonging to the current
slice and retry; do not absorb unrelated formatter drift.

## 7. Final integrated gate

After the last `contextunity` commit, require a clean worktree and run:

```bash
git status --short
uv run basedpyright --project pyrightconfig.json --warnings
uv run ruff check .
./scripts/hooks/pre-push
```

If the full gate finds a defect, fix the implementation and add a focused `fix(...)`
commit; do not rewrite assertions or hide the failure. Re-run the failed target and
then the full gate.

For planner changes, run and commit separately:

```bash
python3 roadmap/check_drift.py
python3 roadmap/check_terms.py
python3 roadmap/check_task_shape.py --phase phase-XX --strict
python3 .config/rebuild_index.py
git status --short
```

## 8. Handoff

Report commit hashes and subjects in order, the final validation counts, whether
any intermediate commit used `SKIP=quality-gate` and why, and confirm both repository
worktrees are clean. Do not claim completion while an exec session or temporary
stash created by this workflow is still active.
