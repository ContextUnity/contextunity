---
name: handoff
description: "Use when finishing a significant coding task to verify completion evidence, admit durable MemPalace knowledge, and report a concise handoff."
---

# Handoff Skill

Use this skill at the end of every significant task or session before concluding.

## 0. Honesty gate (before claiming done)

Apply [delivery readiness](../../../docs/architecture/delivery-readiness.md):

- [ ] Runtime path + gate exist if the task claimed product behavior
- [ ] Required blockers are resolved before reporting completion
- [ ] Do **not** write “milestone done” if architecture layers are missing
- [ ] Prefer “open: missing X” over “done with optional follow-up that is actually required”

If a required gate fails, report the open blocker in the current work record.

## 1. Prepare the Handoff

- Update the current work record with scope, evidence, and blockers.
- In the final response, state the outcome, verification performed, remaining
  blockers, and next action. Do not create a separate session-state file.

## 2. Refresh derived surfaces

After source/docs stabilize:

1. Check current source and tests for material claims; report inspection gaps.
2. Refresh repository-derived documentation after source and prose stabilize.
   Keep ContextUnity source, tests, generated files, and docs out of MemPalace
   corpus synchronization.

Treat failed checks as handoff warnings; they never alter a verified task or
gate verdict. Live source and tests own current ContextUnity implementation
truth; MemPalace hits never replace those checks.

## 3. Working-memory diary/checkpoint admission

Run [`working-memory`](../working-memory/SKILL.md) before the final response of
every significant session. Handoff is incomplete until it records either one
returned diary/checkpoint receipt for a durable conclusion or the explicit
`working-memory: no durable candidate` outcome. The skill owns recall and
admission; this section supplies the non-negotiable storage boundaries.

MemPalace is history-only durable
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
source or current documentation. Put working review
evidence in the user-visible orchestration report and current work record.
After fixes and differential re-review, admit at most one distilled checkpoint
only for a verified durable invariant, root cause, recurring false-positive
pattern, or rejected alternative, using the format in the `pi-review-agents`
skill.

### Source-first, diary-supported workflow

For significant development, read the current work scope, relevant ADRs, and live source. Record completion evidence and blockers in the current work record. A diary entry supplies historical context after source verification.

Use a diary for a durable reason that helps a later agent interpret an architectural decision: a changed ownership boundary, invariant, rejected alternative, or recurring failure cause. Include the relevant ADR or source path in `authority`.

For a bugfix, incident, investigation, or user-directed task, set `authority` to the canonical issue, documentation, or code path.

When the gate passes, follow `working-memory`'s selection: use one concise
`mempalace_diary_write(agent_name="contextunity")` for a cross-session narrative
or one atomic `mempalace_checkpoint` for a structured decision/finding. Keep
either form concise and use:

```text
wing: contextunity
room: decisions|findings|preferences
content: <verbatim durable fact, why, and validity boundary>
memory_kind: decision|finding|preference|incident
authority_uri: <absolute canonical doc/code path>
authority_version: sha256:<current file hash>
decision_key: contextunity/<subsystem>/<stable-slug>  # decisions only
```

When a decision replaces an earlier one, use the same `decision_key` and an
explicit `supersedes_id`; never rely on semantic dedup to imply replacement.

If the gate does not pass, explicitly report `working-memory: no durable candidate`
and **skip the diary write**. Never write a generic `handoff`/`DONE` entry merely
because a session is ending.
