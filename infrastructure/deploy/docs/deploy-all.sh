#!/bin/bash
# Deploy all changed documentation sites
# Usage: ./deploy-all.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Check which sites have changes
CHANGED_SITES=$("$SCRIPT_DIR/check-changes.sh" | grep "✅" | awk '{print $1}' | sed 's/:$//' || echo "")

if [ -z "$CHANGED_SITES" ]; then
    echo "ℹ️  No documentation sites have changes, skipping deployment"
    exit 0
fi

echo "🚀 Deploying changed documentation sites..."
echo ""

for SITE in $CHANGED_SITES; do
    echo "📦 Deploying $SITE..."
    "$SCRIPT_DIR/deploy.sh" "$SITE"
    echo ""
done

echo "✅ All deployments complete!"
