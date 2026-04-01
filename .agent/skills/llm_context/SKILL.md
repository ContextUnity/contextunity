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

## Output

- **Directory**: `docs/contextunity-llm-context/`
- **Format**: 5 monolithic Markdown files containing concatenated contents.

## What's Included

The script generates exactly these 5 files:
1. `01_plans_active.md` — All `.md` files in `plans/` (excluding `done/` folders).
2. `02_plans_done.md` — All `.md` files in `plans/**/done/`.
3. `03_website_docs.md` — All frontend website docs from `docs/website/src/content/docs`.
4. `04_rules_and_skills.md` — All global constraints from `rules/` and operational `.agent/skills/`.
5. `05_fulldoc_and_agents.md` — The global `docs/contextunity-fulldoc.md`, root `README.md`, and all `AGENTS.md` (root and service-specific).

## When to Use

- Before uploading context to an LLM provider (e.g. creating a new Claude project or Gemini tuning).
- When updating project files in Claude/Gemini.
- After significant architecture or documentation changes.
