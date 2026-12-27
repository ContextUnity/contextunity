#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
postgres_port="${CU_EVIDENCE_POSTGRES_PORT:-55432}"
brain_port="${CU_EVIDENCE_BRAIN_PORT:-55051}"
postgres_name="cu-pg-real-llm-evidence-$$"
brain_name="cu-brain-real-llm-evidence-$$"
postgres_password="$(openssl rand -hex 24)"

required=(
  CU_PLATFORM_SECRET
  CU_CP3_REAL_LLM
  CU_ROUTER_DEFAULT_LLM
  CU_ROUTER_MEMORY_AUTO_EXTRACT_MODEL
  CU_ROUTER_CONDUCTOR_MODELS_CATALOG_PATH
  CU_ROUTER_CONDUCTOR_CATALOG_ROOTS
  OPENAI_API_KEY
)

for name in "${required[@]}"; do
  if [ -z "${!name:-}" ]; then
    echo "missing required environment variable: $name" >&2
    exit 2
  fi
done

cleanup() {
  docker rm -f "$brain_name" "$postgres_name" >/dev/null 2>&1 || true
}
trap cleanup EXIT INT TERM

docker run -d --rm \
  --network host \
  --name "$postgres_name" \
  -e POSTGRES_USER=contextunity \
  -e POSTGRES_PASSWORD="$postgres_password" \
  -e POSTGRES_DB=contextunity \
  pgvector/pgvector:0.8.7-pg16 \
  -p "$postgres_port" -c listen_addresses=127.0.0.1 >/dev/null

for _ in $(seq 1 30); do
  if docker exec "$postgres_name" \
    pg_isready -p "$postgres_port" -U contextunity >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
if ! docker exec "$postgres_name" \
  pg_isready -p "$postgres_port" -U contextunity >/dev/null 2>&1; then
  echo "evidence Postgres did not become ready" >&2
  exit 1
fi

postgres_dsn="postgresql://contextunity:${postgres_password}@127.0.0.1:${postgres_port}/contextunity"
docker run -d --rm \
  --network host \
  --name "$brain_name" \
  -e BRAIN_PORT="$brain_port" \
  -e POSTGRES_DSN="$postgres_dsn" \
  -e CU_PLATFORM_SECRET \
  contextunity-brain >/dev/null

for _ in $(seq 1 60); do
  if timeout 1 bash -c "</dev/tcp/127.0.0.1/$brain_port" 2>/dev/null; then
    break
  fi
  if ! docker inspect "$brain_name" >/dev/null 2>&1; then
    echo "evidence Brain exited before becoming ready" >&2
    docker logs --tail=80 "$brain_name" >&2 || true
    exit 1
  fi
  sleep 1
done
if ! timeout 1 bash -c "</dev/tcp/127.0.0.1/$brain_port" 2>/dev/null; then
  echo "evidence Brain did not become ready" >&2
  docker logs --tail=80 "$brain_name" >&2 || true
  exit 1
fi

export CU_COMPOSE_E2E=1
export CU_DOCKER_NETWORK=host
export CU_BRAIN_GRPC_URL="127.0.0.1:${brain_port}"
export BRAIN_TEST_DSN="$postgres_dsn"

cd "$repo"
bash infrastructure/docker/pytest-network.sh \
  tests/integration_inproc/test_live_runtime_roundtrip.py::test_live_router_auto_extract_uses_configured_llm \
  -q -s
