---
name: mempalace-files-changed
description: MemPalace vector database hygiene. Use this skill immediately after renaming, moving, or deleting any files in the workspace to prevent AI hallucination and sync drift.
---

# MemPalace Files Changed (Hygiene Protocol)

## Why This Matters
MemPalace serves as the global vector and knowledge graph for ContextUnity agents. It relies on the raw source file paths to index and retrieve memory context. 

If you rename, move, or delete a documentation artifact or code file, the old version remains inside MemPalace as an **obsolete "ghost" file**. This leads to:
- **Hallucinations**: Agents will retrieve rules or structures that no longer exist.
- **Stale Context**: Technical roadmaps and plans become desynchronized.

## The Protocol

**EVERY TIME** you perform file restructuring (rename, move, delete), follow these exact steps before concluding your task:

### 1. Purge Obsolete Ghosts
Execute the automated sync script which safely scans the entire MemPalace ChromaDB and purges any records whose `source_file` no longer exists on the local filesystem.

```bash
python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
```

### 2. File New or Moved Content
The sync script strictly **deletes** obsolete files. It does not automatically index new content. 
If you **moved** a file, or if you **created a completely new file** (like a new plan, documentation, or code module), you MUST manually file it into the palace so other agents can discover it.

Use the MemPalace MCP tool `mempalace_add_drawer` to insert the raw verbatim text of the new document immediately after creating or moving it. After boundary-changing work, also append `.agent/lessons.md` or call `mempalace_diary_write` so memos stay aligned with the palace.

## When to Use This Skill
- You completely rewrote and moved an `X-fulldoc.md` into `docs/website/`.
- You refactored a Python module and moved it to a different package.
- You merged or deleted completed plans inside `docs/plans/`.
