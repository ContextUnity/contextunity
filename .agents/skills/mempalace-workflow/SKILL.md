---
name: mempalace-workflow
description: "Use when prior ContextUnity decisions, rationale, incidents, or cross-phase constraints may affect current work, and when deciding whether a durable MemPalace checkpoint is justified."
---

# MemPalace Evidence Workflow

MemPalace is a recall layer, not current truth. Planner, canonical docs, and
runtime code remain authoritative. For significant-session recall and closeout,
use [`working-memory`](../working-memory/SKILL.md); this skill supplies its
Planner-aware retrieval and structured-checkpoint mechanics.

## Retrieve with intent

Use MemPalace when the answer depends on *why*, prior alternatives, incidents,
user preferences, or constraints spanning plans. Skip it for facts cheaply
available in current code or planner files.

Before implementation, form a compact query from:

```text
<phase/task or active-plan> <subsystem> <decision/invariant/root-cause>
```

Search the `contextunity` wing first with `verify_authority=true`. Default search
must exclude superseded history; use `include_superseded=true` only for decision
archaeology. Use an exact `source_file` filter when known and retrieve few
high-signal results rather than injecting a large wake-up dump.

## Verify before use

Treat every hit as a candidate. Reject `stale` and `superseded`; independently
verify `unverified` against live planner/code. A `current` result means its local
authority token matches, not that the architectural claim passed review. Record
contradictions in the active task rather than silently following memory.

For roadmap work, the order is:

1. current phase/milestone task and `plans/active`;
2. scoped MemPalace recall for rationale and cross-phase constraints;
3. verification in code/tests;
4. planner journal update;
5. one optional durable checkpoint.

## Checkpoint admission

At handoff, call `mempalace_checkpoint` once only if the task produced knowledge
that would be expensive to reconstruct and remains useful beyond the current
plan: an accepted decision, invariant, root cause, unresolved cross-plan
blocker, migration constraint, or execution preference.

Each item must be atomic. Prefer PR #2001 structured fields:

```text
wing: contextunity
room: decisions|findings|preferences
content: <verbatim durable fact including why and validity boundary>
memory_kind: decision|finding|preference|incident
authority_uri: <absolute canonical planner/doc/code path>
authority_version: sha256:<hash>  # preferred; mtime_ns:<value> is acceptable
decision_key: contextunity/<subsystem>/<stable-decision-slug>  # decisions only
```

Compute `authority_version` from the canonical file at write time. If replacing
a prior decision, call `mempalace_supersede_drawer` or checkpoint with the same
`decision_key` and explicit `supersedes_id`. Never infer supersession from
semantic similarity. Preserve the old drawer as history.

Do not store progress, changed files, test counts, completed checklists, code
facts, secrets, or duplicated planner content. Prefer checkpoint deduplication;
use a diary only when a narrative cross-phase explanation is genuinely clearer.

## Invalidate deliberately

When a canonical source is deleted or moved, the changed-set sync handles its
repository drawers. Do not delete decision history merely because it disagrees
with current evidence; use explicit supersession. Use
`mempalace_delete_by_source` only for accidental corpus contamination.
