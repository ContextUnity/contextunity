#!/usr/bin/env bash
# Build the immutable dependency image used by pytest-network.sh.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
image="${CU_DOCKER_PYTEST_IMAGE:-contextunity-pytest:dev}"

exec docker build \
  --quiet \
  --network host \
  --file "$repo/infrastructure/docker/Dockerfile.pytest" \
  --tag "$image" \
  "$repo"
