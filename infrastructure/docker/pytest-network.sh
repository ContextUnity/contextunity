#!/usr/bin/env bash
# Run live-Postgres tests on the Compose network without mutating the checkout.
set -euo pipefail

if [ "$#" -eq 0 ]; then
  echo "usage: bash infrastructure/docker/pytest-network.sh <pytest path or args>" >&2
  exit 2
fi

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
network="${CU_DOCKER_NETWORK:-contextunity_default}"
dsn="${BRAIN_TEST_DSN:-postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity}"
image="${CU_DOCKER_PYTEST_IMAGE:-contextunity-pytest:dev}"
source_path="$repo/packages/core/src:$repo/packages/cli/src:$repo/services/router/src:$repo/services/worker/src:$repo/services/brain/src:$repo/services/forge/src:$repo/services/shield/src"

if ! docker image inspect "$image" >/dev/null 2>&1; then
  echo "Docker pytest image '$image' is missing." >&2
  echo "Build it once: bash infrastructure/docker/build-pytest-image.sh" >&2
  exit 2
fi

docker_env=(
  -e HOME=/tmp
  -e PYTHONDONTWRITEBYTECODE=1
  -e PYTHONPATH="$source_path"
  -e BRAIN_TEST_DSN="$dsn"
  -e POSTGRES_DSN="$dsn"
)

for name in \
  CU_COMPOSE_E2E \
  CU_PLATFORM_SECRET \
  CU_PROJECT_SECRET \
  CU_BRAIN_URL \
  CU_BRAIN_GRPC_URL \
  CU_ROUTER_URL \
  CU_WORKER_URL \
  CU_WORKER_GRPC_URL \
  CU_FORGE_MCP_URL \
  CU_CP3_REAL_LLM \
  CU_ROUTER_DEFAULT_LLM \
  CU_ROUTER_MEMORY_AUTO_EXTRACT_MODEL \
  CU_ROUTER_CONDUCTOR_MODELS_CATALOG_PATH \
  CU_ROUTER_CONDUCTOR_CATALOG_ROOTS \
  OPENAI_API_KEY
do
  if [ -n "${!name:-}" ]; then
    docker_env+=(--env "$name")
  fi
done

exec docker run --rm \
  --network "$network" \
  --read-only \
  --tmpfs /tmp:exec,mode=1777,size=2g \
  -v "$repo:$repo:ro" \
  "${docker_env[@]}" \
  -w "$repo" \
  "$image" \
  pytest "$@" -o cache_dir=/tmp/pytest-cache
