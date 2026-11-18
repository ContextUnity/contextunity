---
title: "ACDD local execution"
doc_type: guide
---

# ACDD local execution

Run these commands from the ContextUnity checkout that owns `.acdd/state.sqlite`.
ACDD 0.6.1 defines 5 task gates (`contract`, `contract_review`, `build`, `review`, `deliver`)
and 6 run stages (`blueprint_synthesis.synthesize`, `blueprint_synthesis.review`, `tasks`, `verify`, `integration_review`, `handoff`).
Plan taxonomy and proof rules are in [docs/AGENTS.md](../AGENTS.md).

## Validation and inspection

Validate configuration, profile, and milestone specs fail-closed:

```sh
acdd validate
acdd status
```

Inspect the active run graph and nodes:

```sh
acdd show <run-id-or-spec>
```

## Run lifecycle and stages

### 1. Blueprint synthesis (`blueprint_synthesis`)

The architect synthesizes the architectural blueprint, grounding decisions in repository invariants and extension seams, records the decision on blackboard, and defines per-task slices:

```sh
acdd claim blueprint_synthesis.synthesize --worker <architect-id>
acdd submit blueprint_synthesis.synthesize --action pass --evidence '<blueprint-evidence-json>'
```

An independent reviewer reviews and accepts the blueprint:

```sh
acdd claim blueprint_synthesis.review --worker <reviewer-id>
acdd submit blueprint_synthesis.review --action pass --evidence '<review-evidence-json>'
```

### 2. Task gates

Each task advances through 5 discrete gates:

1. **`contract`** (role: `contract_author`): Author the failing seam test (runtime-red proof). For code tasks, verify fails with expected exit code (e.g. exit 1 or 2 with Python pytest):
   ```sh
   acdd claim task:<task-ref>:contract --worker <author-id>
   acdd verify task:<task-ref>:contract --test <nodeid-or-path>
   acdd submit task:<task-ref>:contract --action pass
   ```

2. **`contract_review`** (role: `independent_reviewer`): Review contract bounds and proof:
   ```sh
   acdd claim task:<task-ref>:contract_review --worker <reviewer-id>
   acdd submit task:<task-ref>:contract_review --action pass --evidence '<review-evidence-json>'
   ```

3. **`build`** (role: `builder`): Implement the change inside the admitted scope and verify green proof:
   ```sh
   acdd claim task:<task-ref>:build --worker <builder-id>
   acdd verify task:<task-ref>:build --test <nodeid-or-path>
   acdd submit task:<task-ref>:build --action pass
   ```

4. **`review`** (role: `independent_reviewer`): Verify implementation across required contours (`paths`, `claims`, `concurrency`, `project_isolation`, `administration`):
   ```sh
   acdd claim task:<task-ref>:review --worker <reviewer-id>
   acdd submit task:<task-ref>:review --action pass --evidence '<review-evidence-json>'
   ```

5. **`deliver`** (role: `independent_reviewer`): Create delivery snapshot/commit and durable task receipt:
   ```sh
   acdd claim task:<task-ref>:deliver --worker <reviewer-id>
   acdd submit task:<task-ref>:deliver --action pass
   ```

### 3. Run verification, integration review, and handoff

After all tasks complete:

1. **`verify`**: Run full workspace quality gate:
   ```sh
   acdd verify verify
   acdd submit verify --action pass
   ```

2. **`integration_review`**: Independent review of integrated changes:
   ```sh
   acdd claim integration_review --worker <reviewer-id>
   acdd submit integration_review --action pass --evidence '<review-evidence-json>'
   ```

3. **`handoff`**: Archive completed spec into `docs/milestones/archive/` and prune operational run state into `run_tombstones`:
   ```sh
   acdd claim handoff --worker <reviewer-id>
   acdd submit handoff --action pass
   ```
