---
name: mempalace-files-changed
description: "Use only after Planner repository changes to keep plans and roadmaps semantically searchable in MemPalace. Never sync ContextUnity source/docs."
---

# Planner-only MemPalace Repository Sync

MemPalace retains a searchable copy of `planner/` to close semantic retrieval
gaps across plans and roadmaps. It is history-only for everything else.
Code Map, Forge `_doc`, and live source/tests own current ContextUnity
implementation truth.

## Hard boundary

- Allowed repository corpus: `/home/oleksii/ContextUnity/planner` only.
- Forbidden: `contextunity/` source, tests, docs, generated files, architecture
  graph nodes, and arbitrary repositories.
- Outside the Planner corpus, write only admitted decisions/rationale, rejected
  alternatives, incidents/root causes, unresolved cross-plan blockers,
  execution preferences, and concise diary entries.
- Never import MemPalace internals, open Chroma directly, start a sync daemon, or
  run two writers.

## Safe Planner sync

1. Confirm the requested paths resolve inside the Planner repository.
2. While a rebuild, repair, mine, or write job is running, do nothing.
3. From the Planner root, derive the exact changed/deleted paths from
   `git status --porcelain -z`. Do not include unowned working-tree changes.
4. Submit `mempalace_sync` with:

```json
{
  "project_dir": "/home/oleksii/ContextUnity/planner",
  "wing": "planner",
  "changed": ["<planner-relative-path>"],
  "deleted": ["<planner-relative-path>"],
  "apply": false,
  "agent": "contextunity"
}
```

5. Inspect the dry-run report. Repeat the exact object with `apply: true` only
   when every path belongs to the intended Planner change.
6. An accepted sync is fire-and-forget; continue without polling it. Use
   argument-free `mempalace_get_jobs` only to diagnose an enqueue error or a
   suspected stalled writer, then inspect a specific job only when needed.
7. A reported enqueue or worker failure is a handoff blocker. Routine queue
   polling and a post-sync semantic query are not required for every task.

Never invoke this workflow from the `contextunity/` working tree. ContextUnity
document changes go through Forge `_doc`; source changes refresh/query the
Code Map instead.
