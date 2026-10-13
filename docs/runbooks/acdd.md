---
title: "ACDD local execution"
doc_type: guide
---

# ACDD local execution

Run these commands from the ContextUnity checkout that owns `.forge/tasks.sqlite`.
Gate identifiers are `contract`, `build`, `review`, and `deliver`.
Plan taxonomy and proof rules are in [docs/AGENTS.md](../AGENTS.md).

## Sync and list

```sh
contextunity-forge-mcp task sync
contextunity-forge-mcp milestone list --status all
contextunity-forge-mcp task list --milestone <milestone-id> --milestone-status all --status all
```

`task list` without filters returns ready tasks in active milestones.
A planned milestone stays out of that default list until its first accepted claim.

## Claim and submit

`<task-id>` has the form `{project}/{milestone-id}:{task-ref}` (e.g. `contextunity/R-001:router-domains`).
`--evidence` is one JSON object. `proof` contains exactly one of `contract_proof`, `command_proof`, `review_proof`, or `delivery_proof`.

# For concurrent tasks, create a dedicated worktree and pass its absolute path:
# git worktree add .worktrees/<milestone-prefix>-<task-slug> -b task/<task-slug>
# WORKTREE="$PWD/.worktrees/<milestone-prefix>-<task-slug>"
contextunity-forge-mcp task claim <task-id> \
  --stage contract \
  --worker <worker-id> \
  --worktree "${WORKTREE:-$PWD}"
```

```sh
contextunity-forge-mcp task submit <task-id> \
  --stage contract \
  --action pass \
  --evidence '{"task_id":"<task-id>","stage":"contract","claim_revision":1,"contract_revision":1,"worker_id":"<worker-id>","worktree":"<abs-path>","proof":{"contract_proof":{"seam_test_ref":"<nodeid>","red_exit_code":1}}}'
```

Use `red_exit_code` greater than zero for `seam-test-first`.
Use `0` only when the task's `proof_policy` is `direct-proof` or `deferred-final-test`.

```sh
contextunity-forge-mcp task claim <task-id> --stage build --worker <builder-id> --worktree "$PWD"
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest <path> -q --tb=line
contextunity-forge-mcp task submit <task-id> \
  --stage build \
  --action pass \
  --evidence '{"task_id":"<task-id>","stage":"build","claim_revision":1,"contract_revision":1,"worker_id":"<builder-id>","worktree":"<abs-path>","proof":{"command_proof":{"command":"uv run --all-packages pytest <path> -q --tb=line","exit_code":0,"tests_passed":1,"tests_failed":0}}}'
```

The `command` string must be the profile command `uv run --all-packages pytest` or that command plus arguments.
`tests_passed` must be greater than zero and `tests_failed` must be zero.

Review and deliver use a different `--worker` from the accepted builder.

```sh
contextunity-forge-mcp task claim <task-id> --stage review --worker <reviewer-id> --worktree "$PWD"
contextunity-forge-mcp task submit <task-id> \
  --stage review \
  --action pass \
  --evidence '{"task_id":"<task-id>","stage":"review","claim_revision":1,"contract_revision":1,"worker_id":"<reviewer-id>","worktree":"<abs-path>","proof":{"review_proof":{"decision":"pass","contours":{"paths":{"applicable":true,"evidence":"<what was checked>"},"claims":{"applicable":true,"evidence":"<what was checked>"},"concurrency":{"applicable":true,"evidence":"<what was checked>"},"project_isolation":{"applicable":true,"evidence":"<what was checked>"},"administration":{"applicable":true,"evidence":"<what was checked>"}}}}}'
```

Set `applicable` to false and put the reason in `evidence` when a contour does not apply.
A rejection uses `--action reject`, `decision` `reject`, and `--findings`.

```sh
contextunity-forge-mcp task claim <task-id> --stage deliver --worker <deliverer-id> --worktree "$PWD"
contextunity-forge-mcp task submit <task-id> \
  --stage deliver \
  --action pass \
  --evidence '{"task_id":"<task-id>","stage":"deliver","claim_revision":1,"contract_revision":1,"worker_id":"<deliverer-id>","worktree":"<abs-path>","proof":{"delivery_proof":{}}}'
```

With `auto_commit: true`, this submit creates the task commit. Do not create another commit for the same receipt.

## Handoff

After every task is completed:

```sh
python3 scripts/test_gate.py pre-push
contextunity-forge-mcp milestone handoff <milestone-id> \
  --verification-command "python3 scripts/test_gate.py pre-push" \
  --tests-passed <N> \
  --tests-failed 0
```

Handoff checks commit ancestry, rewrites landed SHAs, and archives the milestone file.
