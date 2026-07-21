---
name: working-memory
description: "Use at ContextUnity task orientation and significant-session handoff to recall only durable cross-session decisions, blockers, incidents, and user preferences from MemPalace, then record one distilled durable outcome when the admission gate passes."
---

# ContextUnity Working Memory

MemPalace is the agent's **durable working memory**, not a source mirror or
runtime authority. Live code/tests answer what runs, ADRs answer accepted
architecture, and Planner tasks answer scope/status. This skill supplies the
small set of conclusions, decisions, and constraints that would otherwise be
lost between sessions.

## 1. Read when it can change the work

At task orientation, decide whether prior context could affect the plan:

- an active phase/plan has prior decisions, rejected alternatives, or an
  unresolved cross-plan blocker;
- a security, tenant, migration, storage, or ownership invariant may have been
  decided previously;
- the user gave an execution preference that should persist across sessions;
- a previous incident/root cause could make the obvious implementation unsafe.

If yes, retrieve narrowly before planning or code:

1. Read current Planner authority and live source first.
2. Search the `contextunity` wing with `verify_authority=true` using
   `<phase/task> <subsystem> <decision|invariant|blocker|incident>`.
3. Read this agent's recent diary with
   `mempalace_diary_read(agent_name="contextunity", last_n=<small bound>)` only
   when an earlier session's context is relevant.
4. Treat every hit as a candidate: reject stale/superseded entries and verify
   current/unverified claims in Planner, ADRs, and live code before acting.

The non-trivial pre-code evidence gate still requires Planner MemPalace
rationale. This skill adds cross-session recall and deliberate closeout; it
never replaces that gate.

## 2. Admission: what is worth retaining

At the end of a **significant session** (implementation, investigation,
architecture/planning decision, incident, or user-directed policy change),
identify durable candidates. Retain only a fact likely to matter after the diff
and conversation disappear:

- accepted decision, invariant, ownership boundary, or security constraint;
- rejected alternative and the reason it must not return;
- incident/root cause and prevention rule;
- unresolved cross-plan blocker or migration constraint without a stronger
  owner record yet;
- user preference that changes future execution;
- a material phase/task status correction whose reason is not evident from the
  final task state alone.

Never retain routine progress, changed-file lists, test counts, raw source/docs,
tool traces, reviewer reports, generated index nodes, temporary code details,
credentials, or claims that are already cheaply recoverable from current
Planner/code/Forge. A diary is a concise conclusion, not a work log.

## 3. Write one distilled end-of-session memory

For every significant session, finish with one explicit working-memory outcome:

- **candidate exists:** write exactly one concise diary entry using
  `mempalace_diary_write(agent_name="contextunity", topic=<subsystem>)` when a
  narrative connects the conclusion across phases/sessions; otherwise use one
  atomic `mempalace_checkpoint` for a structured decision/finding.
- **no candidate:** state `working-memory: no durable candidate` in the handoff;
  do not manufacture a generic `DONE` diary entry.

Prefer this diary shape (AAAK is compact, but clarity wins):

```text
CTX:<phase/task or subsystem>|DEC|FACT|BLOCKER:<durable conclusion>; WHY:<reason>;
AUTH:<canonical planner/ADR/code path>; VALID:<scope or expiry>; NEXT:<required action>
```

For a structured checkpoint, use `wing=contextunity`, room
`decisions|findings|preferences`, the canonical authority URI/version, and a
stable `decision_key` for decisions. If replacing a prior decision, explicitly
supersede it; never rely on semantic similarity.

Record the returned diary/checkpoint receipt in the handoff and the owning
Planner task when it is a cross-plan decision or blocker. Do not write raw
review output to MemPalace.

## 4. Handoff and conflict rules

Run this skill before the final response of every significant session and before
claiming a significant task handoff complete. The
[`handoff`](../handoff/SKILL.md) skill owns the release/Planner/derived-surface
checks; this skill owns recall and memory admission.

When diary memory conflicts with current Planner, ADR, Forge `_doc`, Architecture
Index, or live source, current authority wins. Mark the diary candidate stale or
supersede it only after verification; do not alter code because of an
unverified memory hit.
