---
name: LLM Context Collection
description: Assembles key ContextUnity documentation into 3 consolidated markdown files for optimized LLM context injection.
---

# LLM Context Collection

Collects and compiles ContextUnity docs into 3 large monolithic files. The output is optimized for LLM context consumption without hitting file count limits.

## Quick Run

// turbo
1. Run the collection script:
```bash
./scripts/collect-llm-context.sh
```

2. If source documentation changed, generate changed-set arguments after the
   files stabilize, then call the active `mempalace_sync` MCP tool with them:
```bash
python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py --apply
```
The script only prints arguments; the MCP call performs the write. Never start a
competing daemon writer.

## Output

- **Directory**: `docs/contextunity-llm-context/`
- **Format**: 3 monolithic Markdown files containing concatenated contents.

## What's Included

The script generates exactly these 3 files:
1. `01_docs.md` — All `.md` files in `docs/` (excluding `website/` and output directories).
2. `02_website_docs.md` — All frontend website docs from `website/src/content/docs`.
3. `03_rules_skills_agents.md` — Root `README.md`, `AGENTS.md`, active `rules/`, `.agents/skills/`, and service-specific `AGENTS.md`.

## When to Use

- Before uploading context to an LLM provider (e.g. creating a new Claude project or Gemini tuning).
- When updating project files in Claude/Gemini.
- After significant architecture or documentation changes.
