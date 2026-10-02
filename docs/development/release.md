---
title: "Release & mirror workflow"
doc_type: guide
---

# Release & mirror workflow

ContextUnity is developed in the **monorepo** (`contextunity`). Open-source packages are mirrored to standalone GitHub repositories and published to PyPI **per service**, with independent versions.

## Two layers

| Layer | Trigger | What happens |
|-------|---------|--------------|
| **Sync** | `push` → `main` | Mirror changed packages to public repos with **path-filtered** commit messages |
| **Release** | per-service tag | Verify version, run CI gate, publish to PyPI, create GitHub Release in mirror repo |

Sync and release are intentionally separate. A merge commit may touch several services; you release only the ones that are ready.

## Mirror mapping

| Monorepo path | Mirror repo | PyPI package | Release tag prefix |
|---------------|-------------|--------------|-------------------|
| `packages/core/` | `ContextUnity/contextcore` | `contextunity-core` | `contextcore-v` |
| `services/brain/` | `ContextUnity/contextbrain` | `contextunity-brain` | `contextbrain-v` |
| `services/router/` | `ContextUnity/contextrouter` | `contextunity-router` | `contextrouter-v` |
| `services/worker/` | `ContextUnity/contextworker` | `contextunity-worker` | `contextworker-v` |
| `packages/cli/` | — (no mirror) | `contextunity-cli` | `contextunity-cli-v` |

Services that depend on core include `packages/core/**` in their path filters. Mirror commit messages list commits that touched **both** the service directory and `packages/core/`.

`contextshield`, `contextview`, and `contextworkshop` are **not** mirrored or published by CI.

## Router public API removal

`contextunity.router.get_dispatcher_service` is no longer a package-root public API.
External callers must use Router gRPC or manifest-driven execution; in-process
callers may use the supported `invoke_dispatcher` or `stream_dispatcher` entry
points. Repository-internal dispatcher code must use the concrete runtime owner,
`contextunity.router.cortex.services.dispatcher.get_dispatcher_service`, which is
not a supported external API.

## Commit messages in mirror repos

On each `main` push, CI builds a per-service message from:

```bash
git log "${BEFORE}..${AFTER}" --format='%s' -- <service-paths...>
```

Example mirror commit in `contextrouter`:

```
Sync contextrouter

- fix(router): structured federated skip payload
- fix(core): token scope validation

Synced from https://github.com/ContextUnity/contextunity/commit/abc123
```

Use **conventional commits with scope** (`fix(router):`, `feat(brain):`, `fix(core):`) so multi-service merges produce readable per-repo history.

## Releasing one service

1. Bump `version` in the package `pyproject.toml`.
2. Merge to `main` (mirror sync runs automatically after CI).
3. Create and push a **service-specific** tag on the release commit:

```bash
# Router only
git tag -a contextrouter-v0.20.1 -m "fix(router): federated skip handling"
git push origin contextrouter-v0.20.1
```

4. CI verifies that `contextrouter-v0.20.1` matches `services/router/pyproject.toml`, runs lint/typecheck/integration, publishes `contextunity-router` to PyPI, and creates `v0.20.1` GitHub Release in `ContextUnity/contextrouter`.

### Multi-service merge, staggered releases

Same merge SHA, different tags when each service is ready:

```bash
git tag -a contextrouter-v0.20.1 -m "fix(router): ..."
git push origin contextrouter-v0.20.1

# later, same commit
git tag -a contextbrain-v0.15.3 -m "feat(brain): ingestion stage"
git push origin contextbrain-v0.15.3
```

## Tag rules

| Rule | Example |
|------|---------|
| Format | `<prefix>-v<semver>` |
| Prefix | `contextcore`, `contextbrain`, `contextrouter`, `contextworker`, `contextunity-cli` |
| Version | Must equal `version` in that package's `pyproject.toml` |
| Annotated tags | Recommended — message becomes PyPI mirror release notes |

Legacy monorepo tag `v*` is **no longer** used for PyPI publish.

## Local publish

```bash
./infrastructure/scripts/publish-pypi.sh router          # services/router
./infrastructure/scripts/publish-pypi.sh core --test   # packages/core via script alias
```

CI publish uses `uv publish` with PyPI trusted publishing (OIDC).

## CI reference

Workflow: [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml)

Scripts:

- [`.github/scripts/mirror-commit-message.sh`](../../.github/scripts/mirror-commit-message.sh)
- [`.github/scripts/verify-release-tag.sh`](../../.github/scripts/verify-release-tag.sh)
- [`.github/scripts/release-notes.sh`](../../.github/scripts/release-notes.sh)
