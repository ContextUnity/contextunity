# Documentation Site Deployment

Scripts for deploying documentation sites to Cloudflare Pages.

## Sites

- **ContextBrain**: `docs/brain/` → https://contextbrain.dev
- **ContextCommerce**: `docs/commerce/` → https://contextcommerce.dev
- **ContextCore**: `docs/core/` → https://contextcore.dev
- **ContextRouter**: `docs/router/` → https://contextrouter.dev

## Scripts

### `check-changes.sh`

Check which documentation sites have changes between commits:

```bash
./check-changes.sh [commit1] [commit2]
```

Example:
```bash
./check-changes.sh HEAD~1 HEAD
```

### `deploy.sh`

Deploy a specific documentation site:

```bash
./deploy.sh [brain|commerce|core|router]
```

Example:
```bash
./deploy.sh brain
```

### `deploy-all.sh`

Deploy all changed documentation sites:

```bash
./deploy-all.sh
```

## Setup

### 1. Install Dependencies

Each site needs its dependencies installed:

```bash
cd docs/brain
pnpm install
```

### 2. Configure Cloudflare

Create `wrangler.toml` in each site directory (see `wrangler.toml.example`):

```bash
cp wrangler.toml.example docs/brain/wrangler.toml
# Edit with site-specific settings
```

### 3. Authenticate with Cloudflare

```bash
npx wrangler login
```

## GitHub Actions Integration

Add to `.github/workflows/docs-deploy.yml`:

```yaml
name: Deploy Documentation

on:
  push:
    branches: [main]
    paths:
      - 'docs/**'

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - uses: pnpm/action-setup@v2
        with:
          version: 8
      - uses: actions/setup-node@v3
        with:
          node-version: '18'
      - run: pnpm install -g wrangler
      - name: Deploy changed sites
        run: |
          chmod +x deploy/docs/*.sh
          ./deploy/docs/deploy-all.sh
        env:
          CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}
```

## Manual Deployment

If you need to deploy manually:

```bash
cd docs/brain
pnpm install
pnpm build
npx wrangler pages deploy dist --project-name="contextbrain-docs" --branch=main
```

## Troubleshooting

### Build Fails

- Check `pnpm install` completed successfully
- Verify Node.js version (18+)
- Check for syntax errors in Markdown/MDX files

### Deployment Fails

- Verify Cloudflare authentication: `npx wrangler whoami`
- Check `wrangler.toml` configuration
- Ensure project exists in Cloudflare Pages dashboard

### No Changes Detected

The scripts skip deployment if no changes are detected. To force deployment:

```bash
./deploy.sh brain  # Will deploy even if no changes
```
