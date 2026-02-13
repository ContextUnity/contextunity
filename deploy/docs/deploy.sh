#!/bin/bash
# Deploy documentation sites to Cloudflare Pages
# Usage: ./deploy.sh [brain|commerce|core|router]

set -e

SITE="${1:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

if [ -z "$SITE" ]; then
    echo "Usage: $0 [brain|commerce|core|router]"
    exit 1
fi

SITE_DIR="$REPO_ROOT/docs/$SITE"
WRANGLER_CONFIG="$SITE_DIR/wrangler.toml"

if [ ! -d "$SITE_DIR" ]; then
    echo "Error: Site directory not found: $SITE_DIR"
    exit 1
fi

echo "🚀 Deploying $SITE documentation site..."

# Check if there are changes
cd "$REPO_ROOT"
CHANGED_FILES=$(git diff --name-only HEAD~1 HEAD -- "docs/$SITE/" || echo "")

if [ -z "$CHANGED_FILES" ] && [ "$CI" != "true" ]; then
    echo "ℹ️  No changes detected in docs/$SITE/, skipping deployment"
    exit 0
fi

# Build the site
cd "$SITE_DIR"
echo "📦 Building site..."
pnpm install --frozen-lockfile
pnpm build

# Check if build succeeded
if [ ! -d "dist" ]; then
    echo "❌ Build failed: dist/ directory not found"
    exit 1
fi

# Deploy to Cloudflare Pages
if [ -f "$WRANGLER_CONFIG" ]; then
    echo "🌐 Deploying to Cloudflare Pages..."
    npx wrangler pages deploy dist --project-name="context$SITE-docs" --branch=main
else
    echo "⚠️  wrangler.toml not found, skipping Cloudflare deployment"
    echo "💡 Create wrangler.toml in $SITE_DIR to enable deployment"
fi

echo "✅ Deployment complete!"
