---
name: LLM Context Collection
description: Assembles key ContextUnity documentation into 5 consolidated markdown files for optimized LLM context injection.
---

# LLM Context Collection

Collects and compiles `.md` documentation files from the ContextUnity monorepo into 5 large monolithic files. The output is highly optimized for LLM context consumption (Gemini context caching, Claude project files, etc.) without hitting file count limits.

## Quick Run

// turbo
1. Run the collection script:
```bash
./scripts/collect-llm-context.sh
```

2. **MANDATORY**: Run MemPalace sync to ensure any moved or deleted documentation files (e.g. plans moved to done) are properly updated in the vector datastore:
```bash
python3 .agent/skills/mempalace_files_changed/scripts/mempalace_sync.py
```

## Output

- **Directory**: `docs/contextunity-llm-context/`
- **Format**: 5 monolithic Markdown files containing concatenated contents.

## What's Included

The script generates exactly these 5 files:
1. `01_docs.md` — All `.md` files in `docs/` (excluding `website/` and output directories).
2. `02_website_docs.md` — All frontend website docs from `docs/website/src/content/docs`.
3. `03_rules_skills_agents.md` — Root `README.md`, `AGENTS.md`, active `rules/`, `.agent/skills/`, and service-specific `AGENTS.md`.
4. `04_plans_active.md` — All `.md` files in `plans/` (excluding `done/` folders).
5. `05_plans_done.md` — All `.md` files in `plans/**/done/`.

## When to Use

- Before uploading context to an LLM provider (e.g. creating a new Claude project or Gemini tuning).
- When updating project files in Claude/Gemini.
- After significant architecture or documentation changes.
