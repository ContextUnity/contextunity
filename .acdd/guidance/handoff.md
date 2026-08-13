# Verified handoff (ContextUnity)

**Leading word:** honest green. Use at the end of every significant task/session.
Planner DoD and the owning task are the checklist authorities; this reference
owns closure order, status honesty, and stop-the-line behavior.

## 1. Honesty gate

Before `status: done`:

1. Walk every task Checklist, profile execution gates
   (`design/v1`…`handoff/v1`), and DoD checkbox. Checked
   items require command/result/artifact evidence; open required work keeps the
   task `in_progress` or `blocked`.
2. Confirm runtime caller/gate, task matrices, red/compositional proof, exact
   task-appropriate gate receipt, local review, and any required multi-model
   differential are complete.
3. Confirm the review scope covers all matrix `change` and `prove unchanged`
   owners. A source-only reviewer cannot upgrade missing runtime evidence.
4. Set Handoff/blockers to `None` or named blockers; blockers prohibit `done`.
5. Update task timing with finish/checkpoint UTC and elapsed wall-clock duration,
   preserving the original start and pause/resume notes.
6. Update `CURRENT_EXECUTION.md` before changing task status.
7. Confirm the structured release receipt records a zero outer exit on the
   unchanged intended diff. Any failure, hook-modified file, required skip,
   warning, timeout, or background exception must already be resolved through
   [test-failure-recovery.md](test-failure-recovery.md); otherwise closure is
   prohibited.

Do not move required work to “optional” or Out of scope without a named owner and
follow-up task. Do not use an old green suite or review for a changed diff, and do
not close a task or phase from one lucky pass after an intermittent failure.

## 2. Stop-the-line completion

Any new required-test failure, local `Request Changes`, accepted/residual/
regression finding, architecture-matrix gap, or required skipped test invalidates
an earlier completion claim immediately.

1. Return the task to `in_progress` or `blocked`.
2. Mark the prior closure receipt superseded and update `CURRENT_EXECUTION.md`.
3. Publish a correction before further edits.
4. Fix the owning boundary and run the narrow regression.
5. Rerun the exact task-appropriate gate and local review.
6. For high-risk scope, obtain explicit user approval before the coordinator
   launches the adapter's native final-review and synthesis roles, then run their
   targeted differential and required regression gates before a new completion claim.
   If approval is declined, record only a user-accepted residual
   review-mechanism risk; never waive failed tests, missing runtime/security
   evidence, or known blockers.

Contradictory evidence always overrides a previous completion report.

## 3. Derived surfaces

After code/docs stabilize:

- refresh/recheck Code Map as required;
- route Forge documentation refresh through `operations-forge.md` and
  `concurrency-and-queues.md`;
- when source documentation used by the human-readable LLM bundle changed, run
  `./scripts/collect-llm-context.sh`; this is local generation, not memory sync;
- if Planner changed, use the Planner `mempalace` sync procedure; never sync
  ContextUnity source/docs;
- update public docs/indexes and Linear only when their owned surfaces changed.

A required failed/stale refresh is a blocker.

## 4. Durable memory

Use the Planner `mempalace` working-memory procedure before the final response.
Save one distilled durable decision/incident/blocker when its admission gate
passes, otherwise report `working-memory: no durable candidate`. Do not store
routine progress or raw review artifacts.

## 5. Report

Report:

- task/scope and outcome;
- `Started at`, `Finished/checkpoint at` in UTC ISO-8601, and elapsed wall-clock
  duration; preserve pause/resume notes and optionally report active duration
  separately when known;
- tests, static gates, local review, multi-model review when required;
- exact gate mode, structured receipt, and blockers;
- Planner/Linear and derived-surface status;
- durable-memory admission;
- session efficiency signals when available.

After a completed task, resolve the next CU-id/title from
`CURRENT_EXECUTION.md` and print copyable launch instructions. Include both
forms when applicable:

```text
# From the current Pi session
/new <CU-ID>-<short-slug>
Розпочни <CU-ID>: виконай planner/.agents/workflows/start-planner-task.md

# From a new shell
cd <owning-workspace-cwd>
pi --name "<CU-ID>-<short-slug>"
```

Do not print a bare `/new` or invent the next task. If no next task is selected,
show `/new <task-name>` and say that `CURRENT_EXECUTION.md` must be updated first.
If the current task remains open, emit a checkpoint and continue only for that
same task.

## Done

Planner checklist and status match current evidence; no completion claim survives
contradictory findings; required refresh and memory admission are explicit.
