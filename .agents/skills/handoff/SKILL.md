---
name: handoff
description: "Use when finishing a significant coding task to verify planner honesty, sync changed files, admit only durable MemPalace knowledge, and report a concise handoff."
---

# Handoff Skill

Use this skill at the end of every significant task or session before concluding.

## 0. Honesty gate (before claiming done)

Against [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md):

- [ ] Runtime path + gate exist if the task claimed product behavior
- [ ] Planner task blockers are empty **or** status stays open/`todo`
- [ ] Do **not** write “milestone done” if architecture layers are missing
- [ ] Prefer “open: missing X” over “done with optional follow-up that is actually required”

If DoD fails, handoff must state **not done** and list blockers in the planner task file.

## 1. Prepare the Handoff

- Update the relevant planner task/plan when it is the authority for scope,
  evidence, or blockers.
- In the final response, state the outcome, verification performed, remaining
  blockers, and next action. Do not create a separate session-state file.

## 2. Refresh derived surfaces

After source/docs stabilize:

These queue-backed refreshes are mandatory routine handoff writes. Run them
automatically in the primary session without asking for separate permission.
Read-only constraints on independent reviewers do not apply here. Skip only when
the user explicitly forbids refresh, the tool is unavailable, or enqueue fails;
report either exception as a non-blocking handoff warning and continue.

1. Run the code-map task query or `doctor` from `contextunity/`.
2. Enqueue the smallest changed roots with `enqueue_doc_refresh` and continue
   when accepted. Use `get_doc_job_status` only after a reported error or
   suspected stall. If diagnosis proves the supervisor is absent, run the
   lock-aware CLI worker once; never start a competing worker.
3. If `planner/` changed, invoke the Planner-owned MemPalace changed-set
   workflow, submit the exact changed/deleted set through `mempalace_sync` with
   `project_dir` set to the Planner root, then continue when accepted. Use
   argument-free `mempalace_get_jobs` only for error/stall diagnosis. Planner
   plans and roadmaps remain indexed for
   semantic retrieval. Never mine or changed-set sync the `contextunity/`
   source repository, tests, generated files, or docs into MemPalace.

Treat failed freshness gates as fail-open handoff warnings; they never alter a
verified task or gate verdict. Queue-backed writers serialize their own work, so
no handoff step starts a competing direct writer. Architecture
Index, Forge `_doc`, and live source own current ContextUnity implementation
truth; MemPalace hits never replace those gates.

## 3. Working-memory diary/checkpoint admission

Run [`working-memory`](../working-memory/SKILL.md) before the final response of
every significant session. Handoff is incomplete until it records either one
returned diary/checkpoint receipt for a durable conclusion or the explicit
`working-memory: no durable candidate` outcome. The skill owns recall and
admission; this section supplies the non-negotiable storage boundaries.

Outside its searchable Planner corpus, MemPalace is history-only durable
retrieval, not a source/document mirror or append-only activity log. Write a
diary entry only when the task produced at least one fact that is likely to
matter after the source diff and task conversation are gone:

- an accepted architecture or security decision, including its reason and boundary;
- a rejected alternative whose rationale prevents expensive repetition;
- an invariant, failure mode, incident, or root cause that future work could regress;
- an active blocker, uncertainty, or migration constraint that has no stronger authority yet;
- a user preference that changes future execution.

**Do not write** an entry for routine progress, files changed, test/pass counts,
a closed checklist, graph nodes, source/document chunks, raw multi-review
transcripts or complete orchestration reports, tool traces, transient line-level
defects, a temporary implementation detail, model scorecard telemetry, or an
unverified model claim. The metadata-only XDG review journal is operational
recovery/quality state and is never copied into MemPalace. Do
not duplicate claims recoverable from current code, canonical docs,
Code Map, Forge `_doc`, or the Planner corpus. Put working review
evidence in the user-visible orchestration report and owning Planner task.
After fixes and differential re-review, admit at most one distilled checkpoint
only for a verified durable invariant, root cause, recurring false-positive
pattern, or rejected alternative, using the format in the `pi-review-agents`
skill.

### Planner-first, diary-supported workflow

For roadmap-driven development, read and update the active planner authority first: the relevant phase/milestone task and `planner/plans/active/` plan. The planner owns scope, current task state, checklist evidence, blockers, and phase readiness; never use a diary entry to replace or contradict it.

Use a diary only for the durable connective tissue that helps a later agent interpret planner work without replaying the whole history: why scope moved between phases, a cross-phase invariant, a rejected alternative, a dependency not obvious from the task, or a blocker whose cause spans several plans. Include the phase/task or active-plan path in `authority` when one exists.

For a legitimate bugfix, operational incident, research spike, or user-directed task outside an active plan, the same admission gate applies. Set `authority` to the canonical issue/doc/code path, or `open blocker`; do not invent a phase merely to make the diary look roadmap-shaped.

When the gate passes, follow `working-memory`'s selection: use one concise
`mempalace_diary_write(agent_name="contextunity")` for a cross-session narrative
or one atomic `mempalace_checkpoint` for a structured decision/finding. Keep
either form concise and use:

```text
wing: contextunity
room: decisions|findings|preferences
content: <verbatim durable fact, why, and validity boundary>
memory_kind: decision|finding|preference|incident
authority_uri: <absolute canonical planner/doc/code path>
authority_version: sha256:<current file hash>
decision_key: contextunity/<subsystem>/<stable-slug>  # decisions only
```

When a decision replaces an earlier one, use the same `decision_key` and an
explicit `supersedes_id`; never rely on semantic dedup to imply replacement.

If the gate does not pass, explicitly report `working-memory: no durable candidate`
and **skip the diary write**. Never write a generic `handoff`/`DONE` entry merely
because a session is ending.
