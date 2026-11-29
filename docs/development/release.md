---
title: "Release & versioning policy"
doc_type: guide
---

# Release & versioning policy

ContextUnity is developed and released directly from the **open-source monorepo** (`ContextUnity/contextunity`). All workspace packages are published to PyPI **synchronously** under a single lockstep version (`vX.Y.Z`).

## Lockstep versioning rule

Every package in a given `X.Y.*` minor release is guaranteed to be wire- and contract-compatible:

- `contextunity-core 0.6.x` ↔ `contextunity-router 0.6.x` ↔ `contextunity-brain 0.6.x` ↔ `contextunity-worker 0.6.x` ↔ `contextunity-cli 0.6.x` ↔ `contextunity-django 0.6.x` ↔ `contextunity-shield 0.6.x` ↔ `contextunity-forge 0.6.x`

Never bump an individual service or package version independently of the release tag.

## Published packages

| Workspace path | PyPI package |
|---|---|
| `packages/core/` | `contextunity-core` |
| `packages/cli/` | `contextunity-cli` |
| `packages/django/` | `contextunity-django` |
| `services/brain/` | `contextunity-brain` |
| `services/router/` | `contextunity-router` |
| `services/worker/` | `contextunity-worker` |
| `services/shield/` | `contextunity-shield` |
| `services/forge/` | `contextunity-forge` |

## Releasing a new version

1. Align `version = "X.Y.Z"` across the root `pyproject.toml` and every workspace package `pyproject.toml`.
2. Merge to `main` and ensure CI (`lint`, `typecheck`, `integration`) is green.
3. Create and push a single annotated release tag:

```bash
git tag -a v0.6.0 -m "Release v0.6.0"
git push origin v0.6.0
```

4. CI (`.github/workflows/ci.yml`) verifies that `vX.Y.Z` matches `pyproject.toml`, runs the full test matrix, publishes all packages to PyPI via `uv publish` (OIDC Trusted Publishing), and creates a GitHub Release on `ContextUnity/contextunity`.
