---
name: Compile Fulldoc
description: Rebuild docs/contextunity-fulldoc.md from service *-fulldoc.md files when a service changes.
---
# Compile Fulldoc

Whenever you make changes to any service or its documentation (specifically any `*-fulldoc.md` files inside `services/*/`), you MUST rebuild the global `docs/contextunity-fulldoc.md` file.

## Quick Run

// turbo
1. Run the compilation script from the repository root:
```bash
./scripts/build_fulldoc.py
```

2. Add the generated file to version control:
```bash
git add docs/contextunity-fulldoc.md
```

## Details
This script concatenates all `*-fulldoc.md` files from the monorepo services into a single monolithic markdown file: `docs/contextunity-fulldoc.md`. This global file is critical for providing complete context to LLMs and developers about the entire ContextUnity ecosystem.
