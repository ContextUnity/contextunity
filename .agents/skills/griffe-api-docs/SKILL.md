---
name: griffe-api-docs
description: "Regenerate canonical ContextUnity API reference and compact agent repo map from Python AST/docstrings with Griffe."
---

# Griffe API Docs Skill

Use this skill when `contextunity/docs/reference/api/*` or `contextunity/docs/repo_map.txt` is stale after code/docstring changes.

## Purpose

Generate deterministic code-reference artifacts from source, not from an LLM prompt.

Outputs:

- `contextunity/docs/reference/api/index.md`
- `contextunity/docs/reference/api/{packages-core,packages-cli,services-brain,services-router,services-shield,services-forge,services-worker}.md`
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

## Publication Contract

The generator renders all outputs before publishing. Each Markdown, JSON, and
repo-map file is staged in its target parent, flushed, fsynced where supported,
assigned the target's existing mode (or `0644` for a new file), then replaced
with `os.replace`. On filesystems that support replacement this makes each file
complete old-or-new; API pages are replaced individually.

Before staging, the generator resolves each output parent and fails closed if
it escapes the declared ContextUnity or Planner root. It also refuses a final
target that is a symlink. This is a normal trusted-local generator boundary,
not a hardened defense against concurrent hostile filesystem mutation.

This portable repository-local helper does not provide API-directory swaps,
complete-generation or cross-artifact visibility, rollback, crash recovery,
security hardening, or a source snapshot guarantee. It does not remove obsolete
API pages automatically.

## Quality Rules

- Do not use ad-hoc LLM repo-map output as canonical documentation.
- `repo_map.txt` must stay short enough for agent orientation.
- Exclude generated protobuf files, migrations, caches, static vendor assets, and minified bundles.
- Treat the generated map as an index. Architectural claims still need source-file verification.
- If the source tree changes shape, update the component list in `generate_api_docs.py`.
