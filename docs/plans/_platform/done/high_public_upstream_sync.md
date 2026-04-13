# Auto-Deploy Plan: Public Upstream Sync

> **Status**: ✅ DONE (Implemented directly in `ci.yml`)
> **Implementation Date**: April 2026

## Strategy: "Public Upstream"

Push curated snapshots of monorepo services to individual public GitHub repositories and PyPI automatically.

### Repositories

| Repository | Monorepo Path | GitHub Destination |
|---|---|---|
| ContextCore | `packages/core/` | `github.com/ContextUnity/contextcore` |
| ContextBrain | `services/brain/` | `github.com/ContextUnity/contextbrain` |
| ContextRouter | `services/router/` | `github.com/ContextUnity/contextrouter` |
| ContextWorker | `services/worker/` | `github.com/ContextUnity/contextworker` |

---

## Actual Implementation (As Built)

The original plan drafted complex manual `bash` scripts and individual automated workflows. Instead, the team successfully simplified and integrated this entirely into the main `.github/workflows/ci.yml`.

### 1. Change Detection
The `ci.yml` pipeline uses `dorny/paths-filter` (Stage 1) to determine exactly which service boundaries were modified in the commit. It outputs boolean flags like `contextcore: true` to dynamically trigger downstream build blocks.

### 2. Integration Gate
Upstream sync and PyPI publishing are highly gated. They ONLY execute if:
1. The push is to the `main` branch.
2. The specific service actually had code changes.
3. The systemic **Integration Tests** (Stage 4) passed successfully.

### 3. GitHub Mirroring (`cpina/github-action-push-to-another-repository`)
Stage 5b of `ci.yml` handles the synchronization natively without manual Git temp directories:

```yaml
  mirror-contextrouter:
    needs: [changes, integration]
    if: "always() && !cancelled() && github.ref == 'refs/heads/main' && github.event_name == 'push' && needs.changes.outputs.contextrouter == 'true' && (needs.integration.result == 'success' || needs.integration.result == 'skipped')"
    steps:
      - uses: actions/checkout@v4
      - name: Prepare standalone pyproject.toml
        run: sed -i '/\[tool\.uv\.sources\]/,$d' services/router/pyproject.toml
      - name: Push to ContextUnity/contextrouter
        uses: cpina/github-action-push-to-another-repository@main
        env:
          API_TOKEN_GITHUB: ${{ secrets.GH_PAT_MIRROR }}
        with:
          source-directory: "services/router"
          target-directory: ""
          destination-github-username: "ContextUnity"
          destination-repository-name: "contextrouter"
```
*Note: The monorepo-specific `[tool.uv.sources]` blocks are stripped using `sed` dynamically before the push.*

### 4. PyPI Trusted Publishing
Instead of relying on tags and legacy tokens, Phase 3 was implemented using modern `uv publish` within Stage 5c via GitHub OIDC (`permissions: id-token: write`). 

```yaml
  publish-contextrouter:
    needs: [changes, integration]
    steps:
      - uses: actions/checkout@v4
      - uses: ./.github/actions/setup-env
      - run: uv build --package contextunity-router
      - name: Publish
        run: uv publish
```

---

## Version Sync Protocol

Because the PyPI publishing triggers automatically upon merge to `main`:
1. **Bump version** in the monorepo `services/<svc>/pyproject.toml` safely alongside the PR containing the feature.
2. **Merge PR** to `main`.
3. CI automatically limits publishing errors if the PyPI version already exists, but smoothly releases the new package if the string was incremented.
