---
name: repo-map
description: "Regenerate ContextUnity docs/repo_map.txt from source after structural, public API, or docstring changes."
---

# Repo Map

Use this skill when `docs/repo_map.txt` is stale, missing, too noisy, or when public modules, package layout, docstrings, tests, or service entrypoints changed.

## Purpose

`docs/repo_map.txt` is a compact navigation index for agents. It is not a proof source. Use it to choose likely files, then verify claims in source.

Generated artifact: `docs/repo_map.txt`.

## Regenerate

Run from the current ContextUnity checkout:

```bash
python .agents/skills/repo-map/scripts/generate_repo_map.py
python .agents/skills/repo-map/scripts/generate_repo_map.py --check
```

## Rules

- Keep `docs/repo_map.txt` short and component-oriented.
- Do not use ad-hoc LLM-generated repo maps as canonical artifacts.
- Do not generate API pages or write into Planner.
- Exclude generated protobuf stubs, migrations, egg-info, caches, static/vendor assets, and minified bundles.
- After regeneration, sanity-check `docs/repo_map.txt` and run `--check` to
  confirm it is current without modifying the checkout.
