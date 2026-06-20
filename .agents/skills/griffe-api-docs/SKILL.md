---
name: griffe-api-docs
description: "Regenerate canonical ContextUnity API reference and compact agent repo map from Python AST/docstrings with Griffe."
---

# Griffe API Docs Skill

Use this skill when `contextunity/docs/reference/api/*`, `planner/.context-planner/index/api.json`, or `contextunity/docs/repo_map.txt` is stale after code/docstring changes.

## Purpose

Generate deterministic code-reference artifacts from source, not from an LLM prompt.

Outputs:

- `contextunity/docs/reference/api/index.md`
- `contextunity/docs/reference/api/{packages-core,packages-cli,services-brain,services-router,services-shield,services-forge,services-worker}.md`
- `planner/.context-planner/index/api.json`
- `contextunity/docs/repo_map.txt`

## Source Scope

Default scope is the current canonical core/platform Python surface:

- `contextunity/packages/core/src` -> `contextunity.core`
- `contextunity/packages/cli/src` -> `contextunity.cli`
- `contextunity/services/brain/src` -> `contextunity.brain`
- `contextunity/services/router/src` -> `contextunity.router`
- `contextunity/services/shield/src` -> `contextunity.shield`
- `contextunity/services/forge/src` -> `contextunity.forge`
- `contextunity/services/worker/src` -> `contextunity.worker`

Commerce/RAG are extension surfaces and should get a separate extension-map pass if needed.

## Setup

Install Griffe CLI if unavailable:

```bash
uv tool install griffe
```

## Regenerate

Run from `/home/oleksii/ContextUnity`:

```bash
python contextunity/.agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

Optional:

```bash
python contextunity/.agents/skills/griffe-api-docs/scripts/generate_api_docs.py --contextunity-root contextunity --planner-root planner
```

From `/home/oleksii/ContextUnity/contextunity`:

```bash
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

## Quality Rules

- Do not use ad-hoc LLM repo-map output as canonical documentation.
- `repo_map.txt` must stay short enough for agent orientation.
- Exclude generated protobuf files, migrations, caches, static vendor assets, and minified bundles.
- Treat the generated map as an index. Architectural claims still need source-file verification.
- If the source tree changes shape, update the component list in `generate_api_docs.py`.
