---
title: "ACDD local execution"
doc_type: guide
---

# ACDD local execution

Run these commands from the ContextUnity checkout or worktree that owns `.acdd/state.sqlite`.
ACDD 0.7.0 (`.acdd/profile.yaml` inheriting `code`) defines task gates (`build`, `review`, `deliver`, plus `rearchitect` on drift)
and run stages (`blueprint_synthesis.synthesize`, `blueprint_synthesis.review`, `tasks`, `run_tests`, `polish`, `integration_review`, `handoff`).
Plan taxonomy and proof rules are in [docs/AGENTS.md](../AGENTS.md).

## Validation and inspection

Validate configuration, profiles, and milestone specs fail-closed:

```sh
acdd validate
acdd validate .acdd/profiles/commerce.yaml
acdd validate .acdd/profiles/hotfix.yaml
acdd status
```

Inspect the active run graph, a specific node, or reload claim authority read-only after session compaction:

```sh
acdd show <node-cursor>
acdd context [<node-cursor>] [--run <run-name>] [--worker <worker-id>]
```

## Run lifecycle and stages

Start an isolated milestone run (Commerce `EC-*` specs automatically inherit `.acdd/profiles/commerce.yaml` via `acdd.yaml`), or start a fast localized hotfix:

```sh
acdd start <spec-path>
acdd start --goal "<summary>" --profile hotfix --scope <path>
```

> [!NOTE]
> When multiple worktrees run `acdd lint` or `acdd verify` concurrently, pass relative `--root .worktrees/<name>` and an isolated `--db /tmp/acdd-<worktree>.sqlite` consistently across `claim`, `verify`, `lint`, and `submit` so workers do not contend on `.acdd/code-map.sqlite`.

### 1. Blueprint synthesis (`blueprint_synthesis`)

The architect synthesizes the architectural blueprint, grounds decisions in repository invariants and canonical owners, records the decision on blackboard, and defines per-task slices (`proof.tasks[<task_ref>]`):

```sh
acdd claim blueprint_synthesis.synthesize --worker <architect-id> --worktree .worktrees/<run-name>
acdd blackboard --action post --topic decisions --payload "<decision-summary>"
acdd submit blueprint_synthesis.synthesize --action pass --worker <architect-id> --evidence '<blueprint-evidence-json>'
```

An independent reviewer reviews and accepts the blueprint:

```sh
acdd claim blueprint_synthesis.review --worker <reviewer-id> --worktree .worktrees/<run-name>
acdd submit blueprint_synthesis.review --action pass --worker <reviewer-id> --evidence '<review-evidence-json>'
```

### 2. Task gates

Workers self-claim their assigned gate inside a dedicated task worktree (`git worktree add .worktrees/<run>-<task_ref> -b task/<task_ref>` and `uv sync --frozen --all-packages`):

1. **`build`** (role: `builder`): Implement the task slice inside admitted scope, author compiling passing seam tests (`code.seam`, `exit_code == 0`), run clone/dead-tail hygiene (`acdd query run duplicates|dead_tails` and `acdd lint`), verify, and submit:
   ```sh
   acdd claim <task_ref>.build --worker <builder-id> --worktree .worktrees/<run>-<task_ref>
   acdd verify <task_ref>.build --worker <builder-id> --test <nodeid-or-path>
   acdd submit <task_ref>.build --action pass --worker <builder-id>
   ```
   Extend scope autonomously within admitted roots when needed:
   ```sh
   acdd extend-scope <task_ref>.build --path <relpath-or-glob> --reason "<justification>"
   ```

2. **`review`** (role: `independent_reviewer`): Audit implementation across all declared contours (`paths`, `claims`, `architecture`, `concurrency`, `project_isolation`, `administration`) and check clone/dead-tail hygiene:
   ```sh
   acdd claim <task_ref>.review --worker <reviewer-id> --worktree .worktrees/<run>-<task_ref>
   acdd submit <task_ref>.review --action pass --worker <reviewer-id> --evidence '<review-evidence-json>'
   ```
   On defect or architectural drift, post structured `findings` to blackboard first and reference the returned message ID in `rejection_findings.blackboard_message_id` (`kind: "defect"` for `fail: build` or `"architectural_drift"` for `fail_drift: rearchitect`):
   ```sh
   acdd blackboard --action post --topic findings --payload "<finding-summary>"
   acdd submit <task_ref>.review --action reject --worker <reviewer-id> --findings '<findings-json>'
   ```

3. **`deliver`** (role: `independent_reviewer`): Create delivery commit and durable task receipt (same independent reviewer session):
   ```sh
   acdd claim <task_ref>.deliver --worker <reviewer-id> --worktree .worktrees/<run>-<task_ref>
   acdd submit <task_ref>.deliver --action pass --worker <reviewer-id>
   ```

Integrate each delivered task branch onto the run branch strictly via linear `rebase-ff`, then remove the temporary task worktree and branch.

### 3. Run verification, integration review, and handoff

After all non-cancelled tasks are delivered and integrated into the run worktree:

1. **`run_tests`**: Claim and execute full workspace verification (`verify_all`: `python3 scripts/test_gate.py pre-push`):
   ```sh
   acdd claim run_tests --worker <verifier-id> --worktree <run-worktree>
   acdd verify run_tests --worker <verifier-id>
   acdd submit run_tests --action pass --worker <verifier-id>
   ```
   *(If candidate drift occurs on an immutable gate, reopen via `acdd reopen <node>`, re-verify, and re-submit with the same `--worker`.)*

2. **`integration_review`**: Independent review of integrated changes against `target_base`, workspace-wide clone/dead-tail hygiene, and test runtime budgets:
   ```sh
   acdd claim integration_review --worker <reviewer-id> --worktree <run-worktree>
   acdd submit integration_review --action pass --worker <reviewer-id> --evidence '<review-evidence-json>'
   ```

3. **`handoff`** (role: `coordinator`): Reconcile docs, run `./scripts/collect-llm-context.sh`, write `docs/memories/<spec.name>.md`, archive completed spec into its collection `archive/` directory (`docs/milestones/archive/` or `extensions/commerce/docs/milestones/archive/`), and prune operational run state into `run_tombstones`:
   ```sh
   acdd claim handoff --worker <coordinator-id> --worktree <run-worktree>
   acdd submit handoff --action pass --worker <coordinator-id>
   ```
