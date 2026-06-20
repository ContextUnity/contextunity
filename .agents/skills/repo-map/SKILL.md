---
name: repo-map
description: "Regenerate ContextUnity docs/repo_map.txt and docs/reference/api from source after structural, public API, or docstring changes."
---

# Repo Map

Use this skill when `docs/repo_map.txt` is stale, missing, too noisy, or when public modules, package layout, docstrings, tests, or service entrypoints changed.

## Purpose

`docs/repo_map.txt` is a compact navigation index for agents. It is not a proof source. Use it to choose likely files, then verify claims in source.

Generated companion artifacts:

- `docs/reference/api/index.md`
- `docs/reference/api/{packages-core,packages-cli,services-brain,services-router,services-shield,services-forge,services-worker}.md`
- `../planner/.context-planner/index/api.json`

## Regenerate

Run from `/home/oleksii/ContextUnity/contextunity`:

```bash
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

Run from `/home/oleksii/ContextUnity`:

```bash
python contextunity/.agents/skills/griffe-api-docs/scripts/generate_api_docs.py
```

## Rules

- Keep `docs/repo_map.txt` short and component-oriented.
- Do not use ad-hoc LLM-generated repo maps as canonical artifacts.
- Keep generated API reference in `docs/reference/api`, because it documents this repository.
- Keep `../planner/.context-planner/index/api.json` as machine-readable agent index state.
- Exclude generated protobuf stubs, migrations, egg-info, caches, static/vendor assets, and minified bundles.
- After regeneration, sanity-check `docs/repo_map.txt` and `docs/reference/api/index.md`.
