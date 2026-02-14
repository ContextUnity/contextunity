# Auto-Deploy Plan: Public Upstream Sync

## Strategy: "Public Upstream"

Push curated snapshots of monorepo services to individual public GitHub repositories.

### Repositories

| Repository | Monorepo Path | GitHub Destination |
|---|---|---|
| ContextCore | `services/contextcore/` | `github.com/ContextUnity/contextcore` |
| ContextBrain | `services/contextbrain/` | `github.com/ContextUnity/contextbrain` |
| ContextRouter | `services/contextrouter/` | `github.com/ContextUnity/contextrouter` |
| ContextWorker | `services/contextworker/` | `github.com/ContextUnity/contextworker` |

---

## Architecture

```
contextunity (monorepo)                    GitHub (public upstream)
┌────────────────────────┐                 ┌─────────────────────────┐
│ services/contextcore/  │ ──── sync ────► │ ContextUnity/contextcore│
│ services/contextbrain/ │ ──── sync ────► │ ContextUnity/contextbrain│
│ services/contextrouter/│ ──── sync ────► │ ContextUnity/contextrouter│
│ services/contextworker/│ ──── sync ────► │ ContextUnity/contextworker│
└────────────────────────┘                 └─────────────────────────┘
```

### Sync Direction

**Monorepo → GitHub (one-way)**. Public repos are read-only mirrors.
External PRs are accepted on GitHub and manually cherry-picked into monorepo.

---

## Phase 1: Manual Sync (`cicd/scripts/sync_upstream.sh`)

### Script Behavior

For each repository:

1. **Create temp worktree** — isolate service directory
2. **Copy service files** — `services/<name>/` → temp root
3. **Copy shared files** — `LICENSE.md`, root `.github/` templates
4. **Copy contextcore protos** — `services/contextcore/protos/` → `protos/` (for Brain, Router, Worker)
5. **Strip monorepo-specific files** — remove `uv.lock`, `.venv/`, workspace refs
6. **Rewrite pyproject.toml** — remove `[tool.uv.sources]` workspace references, pin `contextcore` to PyPI version
7. **Commit & push** — force-push to `upstream-sync` branch on GitHub
8. **Create PR** — automated PR from `upstream-sync` → `main`

### Script Template

```bash
#!/usr/bin/env bash
set -euo pipefail

MONOREPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SERVICES=("contextcore" "contextbrain" "contextrouter" "contextworker")
GITHUB_ORG="ContextUnity"

for svc in "${SERVICES[@]}"; do
    echo "=== Syncing $svc ==="
    
    SVC_DIR="$MONOREPO_ROOT/services/$svc"
    TEMP_DIR=$(mktemp -d)
    REPO_URL="git@github.com:$GITHUB_ORG/$svc.git"
    
    # Clone target repo
    git clone --depth 1 "$REPO_URL" "$TEMP_DIR/repo" 2>/dev/null || {
        echo "Creating new repository for $svc"
        mkdir -p "$TEMP_DIR/repo"
        cd "$TEMP_DIR/repo"
        git init
        git remote add origin "$REPO_URL"
    }
    
    cd "$TEMP_DIR/repo"
    git checkout -B upstream-sync
    
    # Sync service files (preserve .git)
    rsync -av --delete \
        --exclude='.git' \
        --exclude='.venv' \
        --exclude='uv.lock' \
        --exclude='__pycache__' \
        --exclude='*.pyc' \
        --exclude='.ruff_cache' \
        "$SVC_DIR/" "$TEMP_DIR/repo/"
    
    # Copy shared files from monorepo root
    cp "$MONOREPO_ROOT/LICENSE.md" "$TEMP_DIR/repo/" 2>/dev/null || true
    
    # For non-core services, copy protos
    if [ "$svc" != "contextcore" ]; then
        mkdir -p "$TEMP_DIR/repo/protos"
        cp -r "$MONOREPO_ROOT/services/contextcore/protos/"* "$TEMP_DIR/repo/protos/"
    fi
    
    # Rewrite pyproject.toml: remove workspace sources
    if [ -f "$TEMP_DIR/repo/pyproject.toml" ]; then
        python3 -c "
import re, sys
content = open('$TEMP_DIR/repo/pyproject.toml').read()
# Remove [tool.uv.sources] section
content = re.sub(r'\[tool\.uv\.sources\].*?(?=\n\[|\Z)', '', content, flags=re.DOTALL)
# Remove [tool.uv.workspace] section  
content = re.sub(r'\[tool\.uv\.workspace\].*?(?=\n\[|\Z)', '', content, flags=re.DOTALL)
open('$TEMP_DIR/repo/pyproject.toml', 'w').write(content.strip() + '\n')
"
    fi
    
    # Commit and push
    git add -A
    git commit -m "sync: upstream from monorepo $(date +%Y-%m-%d)" || echo "No changes"
    git push -u origin upstream-sync --force
    
    # Cleanup
    rm -rf "$TEMP_DIR"
    echo "=== Done: $svc ==="
done
```

### Usage

```bash
# Manual sync
./cicd/scripts/sync_upstream.sh

# Sync single service
./cicd/scripts/sync_upstream.sh contextcore
```

---

## Phase 2: GitHub Actions Automation

### Trigger

```yaml
# .github/workflows/upstream-sync.yml
name: Upstream Sync
on:
  push:
    branches: [main]
    paths:
      - 'services/contextcore/**'
      - 'services/contextbrain/**'
      - 'services/contextrouter/**'
      - 'services/contextworker/**'
  workflow_dispatch:
    inputs:
      service:
        description: 'Service to sync (or "all")'
        required: true
        default: 'all'
        type: choice
        options: [all, contextcore, contextbrain, contextrouter, contextworker]
```

### Jobs

```yaml
jobs:
  detect-changes:
    runs-on: ubuntu-latest
    outputs:
      services: ${{ steps.detect.outputs.services }}
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 2
      - id: detect
        run: |
          CHANGED=()
          for svc in contextcore contextbrain contextrouter contextworker; do
            if git diff --name-only HEAD~1 HEAD | grep -q "services/$svc/"; then
              CHANGED+=("$svc")
            fi
          done
          echo "services=${CHANGED[*]}" >> "$GITHUB_OUTPUT"

  sync:
    needs: detect-changes
    runs-on: ubuntu-latest
    strategy:
      matrix:
        service: ${{ fromJson(needs.detect-changes.outputs.services) }}
    steps:
      - uses: actions/checkout@v4
      - name: Sync to upstream
        env:
          DEPLOY_KEY: ${{ secrets[format('DEPLOY_KEY_{0}', matrix.service)] }}
        run: |
          ./cicd/scripts/sync_upstream.sh ${{ matrix.service }}
```

### Secrets Required

| Secret | Description |
|---|---|
| `DEPLOY_KEY_contextcore` | SSH deploy key for ContextUnity/contextcore |
| `DEPLOY_KEY_contextbrain` | SSH deploy key for ContextUnity/contextbrain |
| `DEPLOY_KEY_contextrouter` | SSH deploy key for ContextUnity/contextrouter |
| `DEPLOY_KEY_contextworker` | SSH deploy key for ContextUnity/contextworker |

---

## Phase 3: PyPI Publishing

### Trigger

On tag push matching `<service>-v*.*.*`:

```yaml
on:
  push:
    tags:
      - 'contextcore-v*'
      - 'contextbrain-v*'
      - 'contextrouter-v*'
      - 'contextworker-v*'
```

### Build & Publish

```yaml
jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
      - name: Build & publish
        env:
          PYPI_TOKEN: ${{ secrets.PYPI_TOKEN }}
        run: |
          SERVICE=$(echo "${{ github.ref_name }}" | sed 's/-v.*//')
          cd services/$SERVICE
          uv build
          uv publish --token "$PYPI_TOKEN"
```

---

## File Matrix: What Gets Synced

| File/Dir | Core | Brain | Router | Worker | Notes |
|---|---|---|---|---|---|
| `src/` | ✅ | ✅ | ✅ | ✅ | Package source |
| `tests/` | ✅ | ✅ | ✅ | ✅ | Tests |
| `pyproject.toml` | ✅ | ✅ | ✅ | ✅ | Rewritten (no workspace refs) |
| `README.md` | ✅ | ✅ | ✅ | ✅ | — |
| `*-fulldoc.md` | ✅ | ✅ | ✅ | ✅ | Technical reference |
| `CONTRIBUTING.md` | ✅ | ✅ | ✅ | ✅ | — |
| `LICENSE.md` | ✅ | ✅ | ✅ | ✅ | Copied from root |
| `protos/` | ✅ | ✅ | ✅ | ✅ | Core has originals; others get copies |
| `.github/workflows/` | — | — | — | — | Each repo gets its own CI |
| `uv.lock` | ❌ | ❌ | ❌ | ❌ | Excluded |
| `.venv/` | ❌ | ❌ | ❌ | ❌ | Excluded |
| `__pycache__/` | ❌ | ❌ | ❌ | ❌ | Excluded |

---

## Version Sync

Ensure versions in monorepo and upstream repos stay in sync:

1. Bump version in monorepo `services/<svc>/pyproject.toml`
2. Commit to monorepo `main`
3. Auto-sync pushes to upstream repo
4. Tag in monorepo: `git tag contextcore-v0.4.0`
5. Tag triggers PyPI publish

---

## Rollout Plan

1. **Week 1**: Set up deploy keys for all 4 repos, test manual sync script
2. **Week 2**: Run manual sync for all 4 services, verify upstream repos
3. **Week 3**: Add GitHub Actions workflow, test with workflow_dispatch
4. **Week 4**: Enable automatic sync on push to main
5. **Week 5**: Add PyPI publishing workflow, test with pre-release tags
