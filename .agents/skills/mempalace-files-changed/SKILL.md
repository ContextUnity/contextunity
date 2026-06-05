---
name: mempalace-files-changed
description: "Use this skill immediately after adding, renaming, moving, or deleting files in the repository to synchronize the MemPalace vector database indices and prevent stale context and AI hallucination."
---

# MemPalace Files Changed (Hygiene Protocol)

**EVERY TIME** you perform file restructuring (rename, move, delete), follow these exact steps before concluding your task.

## 1. Purge Obsolete Ghosts
Execute the automated sync script which scans MemPalace ChromaDB and purges records whose `source_file` no longer exists on the local filesystem.

```bash
python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
```

## 2. File New or Moved Content
The sync script strictly **deletes** obsolete files. It does not index new content.

If you **moved** or **created** a new file, use the MemPalace MCP tool `mempalace_add_drawer` to insert the raw verbatim text so other agents can discover it.

## 3. Update Repository Map
Regenerate the Griffe-backed API reference and compact repository map to reflect structural changes:
```bash
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```
