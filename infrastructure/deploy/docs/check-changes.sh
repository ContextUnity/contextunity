#!/bin/bash
# Check which documentation sites have changes
# Usage: ./check-changes.sh [commit1] [commit2]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

COMMIT1="${1:-HEAD~1}"
COMMIT2="${2:-HEAD}"

cd "$REPO_ROOT"

echo "🔍 Checking for changes in documentation sites..."
echo "Comparing: $COMMIT1..$COMMIT2"
echo ""

CHANGED_SITES=()

for SITE in brain commerce core router; do
    SITE_DIR="docs/$SITE"
    CHANGED=$(git diff --name-only "$COMMIT1" "$COMMIT2" -- "$SITE_DIR/" || echo "")
    
    if [ -n "$CHANGED" ]; then
        echo "✅ $SITE: Changes detected"
        CHANGED_SITES+=("$SITE")
    else
        echo "⏭️  $SITE: No changes"
    fi
done

echo ""
if [ ${#CHANGED_SITES[@]} -eq 0 ]; then
    echo "ℹ️  No documentation sites have changes"
    exit 0
else
    echo "📦 Sites to deploy: ${CHANGED_SITES[*]}"
    exit 0
fi
