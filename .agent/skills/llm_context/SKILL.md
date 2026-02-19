---
name: LLM Context Collection
description: Collect all .md files into docs/contextunity-llm-context/ for LLM context windows
---

# LLM Context Collection

Collects all `.md` documentation files from the ContextUnity monorepo into a single flat directory using symlinks. The output is ready for LLM context consumption (Gemini context caching, Claude project files, etc.).

## Quick Run

// turbo
1. Run the collection script:
```bash
./scripts/collect-llm-context.sh
```

## Options

- **Default (symlinks)**: `./scripts/collect-llm-context.sh`
- **Hard copies**: `./scripts/collect-llm-context.sh --copy`
- **Clean output**: `./scripts/collect-llm-context.sh --clean`

## Output

- **Directory**: `docs/contextunity-llm-context/`
- **Format**: Flat symlinks with path-encoded names (`services-contextrouter-README.md`)
- **Manifest**: `00-MANIFEST.txt` — maps flat names to original paths

## What's Included

All `.md` files from the monorepo except:
- `.git`, `.venv`, `node_modules`, `.gemini`
- `.pytest_cache`, `__pycache__`, `dist`
- The output directory itself (self-reference)

Skills (`.agent/`), workflows, plans, docs, fulldocs, READMEs — all included.

## When to Use

- Before uploading context to an LLM provider
- When updating project files in Claude/Gemini
- After significant documentation changes
