#!/bin/bash
# Build wheel and sdist for one or all workspace services.
# Usage: ./build-wheel.sh [service_name]
#   service_name: contextcore, contextbrain, contextrouter, contextworker, contextcommerce, contextshield (default: all)

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
SERVICE="${1:-}"

cd "$REPO_ROOT"

if [ -n "$SERVICE" ]; then
  if [ ! -d "services/$SERVICE" ]; then
    echo "Service not found: services/$SERVICE"
    exit 1
  fi
  echo "Building $SERVICE..."
  cd "services/$SERVICE"
  uv build
  echo "Done: dist/ in $(pwd)"
else
  for dir in services/contextcore services/contextbrain services/contextrouter services/contextworker services/contextcommerce services/contextshield; do
    if [ -f "$dir/pyproject.toml" ]; then
      echo "Building $dir..."
      (cd "$dir" && uv build) || true
    fi
  done
  echo "Done: check dist/ in each service directory"
fi
