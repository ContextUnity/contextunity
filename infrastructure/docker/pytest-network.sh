#!/usr/bin/env bash
# Run live-Postgres tests on the Compose network without mutating the checkout.
set -euo pipefail

worker_live_runtime_env=0
if [ "${1:-}" = "--worker-live-runtime-env" ]; then
  worker_live_runtime_env=1
  shift
fi

if [ "$#" -eq 0 ]; then
  echo "usage: bash infrastructure/docker/pytest-network.sh [--worker-live-runtime-env] <pytest path or args>" >&2
  exit 2
fi

if [ "$worker_live_runtime_env" -eq 1 ] \
  && { [ "${CU_COMPOSE_E2E:-}" != "1" ] || [ -z "${CU_PLATFORM_SECRET:-}" ]; }; then
  echo "Worker live runtime requires CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET." >&2
  exit 2
fi

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
network="${CU_DOCKER_NETWORK:-contextunity_default}"
dsn="${BRAIN_TEST_DSN:-postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity}"
image="${CU_DOCKER_PYTEST_IMAGE:-contextunity-pytest:dev}"
source_path="$repo/packages/core/src:$repo/packages/cli/src:$repo/services/router/src:$repo/services/worker/src:$repo/services/brain/src:$repo/services/forge/src:$repo/services/shield/src"

if [ "$worker_live_runtime_env" -eq 1 ]; then
  # PATH T owns its complete service topology. Do not accept a host DSN or a
  # caller-provided network: production clients must resolve Compose aliases.
  if [ -z "${FORGE_DOC_ROOTS:-}" ]; then
    echo "Worker live runtime requires FORGE_DOC_ROOTS for the Forge document preflight." >&2
    exit 2
  fi
  dsn="postgresql://${CU_ISOLATED_POSTGRES_USER:-isolated_test}:${CU_ISOLATED_POSTGRES_PASSWORD:-isolated_test}@cu-postgres:5432/${CU_ISOLATED_POSTGRES_DATABASE:-isolated_test}"
  worker_live_compose=(
    docker compose
    -f "$repo/docker-compose.yml"
    -f "$repo/infrastructure/docker/compose.worker-live-runtime.yml"
  )
  if ! (
    cd "$repo"
    "${worker_live_compose[@]}" config --quiet
    "${worker_live_compose[@]}" up -d --wait brain worker
  ); then
    echo "Worker live runtime topology is unavailable." >&2
    exit 1
  fi
  brain_container="$(cd "$repo" && "${worker_live_compose[@]}" ps -q brain)"
  if [ -z "$brain_container" ]; then
    echo "Worker live runtime Brain container is unavailable after Compose startup." >&2
    exit 1
  fi
  network="$(docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{end}}' "$brain_container")"
  if [ -z "$network" ]; then
    echo "Worker live runtime Compose network is unavailable." >&2
    exit 1
  fi
fi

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

# The platform secret is needed only by the explicit Worker PATH T proof. Keep
# it out of generic network pytest containers, including their command lines.
if [ "$worker_live_runtime_env" -eq 1 ]; then
  docker_env+=(--env CU_COMPOSE_E2E --env CU_PLATFORM_SECRET)
fi

exec docker run --rm \
  --network "$network" \
  --read-only \
  --tmpfs /tmp:exec,mode=1777,size=2g \
  -v "$repo:$repo:ro" \
  "${docker_env[@]}" \
  -w "$repo" \
  "$image" \
  pytest "$@" -o cache_dir=/tmp/pytest-cache
