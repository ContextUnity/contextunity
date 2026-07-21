#!/usr/bin/env bash
# Shared test environment helpers (source from hooks; do not execute).
# Ensures Compose Postgres for live gates and exports BRAIN_TEST_DSN.
#
# Modes written to CU_TEST_POSTGRES_MODE:
#   host    — host pytest can reach 127.0.0.1:POSTGRES_PORT (protocol, not just TCP)
#   network — host cannot reach published ports; use pytest-network.sh
#   none    — Postgres unavailable (only allowed when CU_REQUIRE_LIVE=0)
#
# Architecture notes:
# - Unit/inproc must not open Redis (root conftest sets REDIS_ENABLED=0 by default).
# - Live Redis is opt-in per suite (REDIS_ENABLED=1 + reachable Redis).
# - Do not start the full app mesh here: registered compose endpoints pollute
#   discovery if Redis is accidentally enabled during unit runs.
# - Protocol probes beat TCP probes: docker-proxy can accept then hang when
#   Tailscale exit-node policy routes docker bridges (172.16/12) via table 52.

cu_default_brain_test_dsn_host() {
  local user pass db port
  user="${POSTGRES_USER:-contextunity}"
  pass="${POSTGRES_PASSWORD:-contextunity_dev}"
  db="${POSTGRES_DB:-contextunity}"
  port="${POSTGRES_PORT:-5432}"
  printf 'postgresql://%s:%s@127.0.0.1:%s/%s' "$user" "$pass" "$port" "$db"
}

cu_default_brain_test_dsn_network() {
  local user pass db
  user="${POSTGRES_USER:-contextunity}"
  pass="${POSTGRES_PASSWORD:-contextunity_dev}"
  db="${POSTGRES_DB:-contextunity}"
  printf 'postgresql://%s:%s@cu-postgres:5432/%s' "$user" "$pass" "$db"
}

cu_default_redis_url_host() {
  local port
  port="${REDIS_PORT:-6379}"
  printf 'redis://127.0.0.1:%s/0' "$port"
}

cu_tcp_probe() {
  local host="$1"
  local port="$2"
  local timeout_s="${3:-2}"
  python3 - "$host" "$port" "$timeout_s" <<'PY'
import socket
import sys

host, port_s, timeout_s = sys.argv[1], sys.argv[2], sys.argv[3]
try:
    with socket.create_connection((host, int(port_s)), timeout=float(timeout_s)):
        raise SystemExit(0)
except OSError:
    raise SystemExit(1)
PY
}

cu_sql_probe_dsn() {
  local dsn="$1"
  local py="${CU_TEST_PYTHON:-python3}"
  if [[ -n "${REPO_ROOT:-}" && -x "${REPO_ROOT}/.venv/bin/python" ]]; then
    py="${REPO_ROOT}/.venv/bin/python"
  fi
  "$py" - "$dsn" <<'PY'
import sys

dsn = sys.argv[1]
try:
    import psycopg
except ImportError:
    # TCP already proved the port; SQL probe optional when psycopg missing.
    raise SystemExit(0)
try:
    with psycopg.connect(dsn, connect_timeout=2) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
except Exception:
    raise SystemExit(1)
raise SystemExit(0)
PY
}

cu_redis_probe_url() {
  local url="$1"
  local py="${CU_TEST_PYTHON:-python3}"
  if [[ -n "${REPO_ROOT:-}" && -x "${REPO_ROOT}/.venv/bin/python" ]]; then
    py="${REPO_ROOT}/.venv/bin/python"
  fi
  "$py" - "$url" <<'PY'
import sys

url = sys.argv[1]
try:
    import redis
except ImportError:
    raise SystemExit(0)
try:
    client = redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
    if client.ping() is not True:
        raise SystemExit(1)
except Exception:
    raise SystemExit(1)
raise SystemExit(0)
PY
}

cu_print_half_open_hint() {
  local what="$1"
  cat >&2 <<EOF
lib-test-env: $what looks half-open (TCP accept OK, protocol probe failed).
  Common cause: Tailscale exit-node policy routing Docker bridges via table 52.
  Check:  ip route get 172.25.0.1
  If it shows 'dev tailscale0 table 52', fix with:
    sudo ip rule add to 172.16.0.0/12 lookup main priority 5205
  Or disable the exit node:  tailscale set --exit-node=
  See docker-compose.yml Tailscale notes.
EOF
}

cu_compose_postgres_ready() {
  local root="$1"
  (
    cd "$root" || exit 1
    docker compose exec -T postgres \
      pg_isready -U "${POSTGRES_USER:-contextunity}" \
      >/dev/null 2>&1
  )
}

cu_ensure_compose_postgres() {
  local root="$1"
  if ! command -v docker >/dev/null 2>&1; then
    echo "lib-test-env: docker not found" >&2
    return 1
  fi
  if ! docker compose version >/dev/null 2>&1; then
    echo "lib-test-env: docker compose not available" >&2
    return 1
  fi

  if ! cu_compose_postgres_ready "$root"; then
    # Postgres only — not redis/app mesh. Unit isolation keeps REDIS_ENABLED=0;
    # live Redis suites opt in explicitly.
    echo "▶ ensuring Compose postgres..."
    (
      cd "$root" || exit 1
      docker compose up -d postgres
    ) || return 1
  fi

  local i
  for i in $(seq 1 45); do
    if cu_compose_postgres_ready "$root"; then
      return 0
    fi
    sleep 1
  done
  echo "lib-test-env: postgres did not become ready in time" >&2
  return 1
}

cu_ensure_pytest_network_image() {
  local root="$1"
  local image="${CU_DOCKER_PYTEST_IMAGE:-contextunity-pytest:dev}"
  if docker image inspect "$image" >/dev/null 2>&1; then
    return 0
  fi
  echo "▶ building Docker pytest image ($image)..."
  bash "$root/infrastructure/docker/build-pytest-image.sh"
}

# Prepare env for a full (unit + live Postgres) pytest gate.
# Sets: BRAIN_TEST_DSN, POSTGRES_DSN, CU_TEST_POSTGRES_MODE
# CU_REQUIRE_LIVE=1 fails when Postgres cannot be used (opt-in for pre-push;
# pre-commit staged pytest still defaults to live prep).
cu_prepare_test_env() {
  local root="$1"
  REPO_ROOT="$root"
  export REPO_ROOT

  local require_live="${CU_REQUIRE_LIVE:-1}"
  local host_dsn network_dsn
  host_dsn="$(cu_default_brain_test_dsn_host)"
  network_dsn="$(cu_default_brain_test_dsn_network)"

  # Honour explicit caller override (still verify protocol reachability).
  if [[ -n "${BRAIN_TEST_DSN:-}" ]]; then
    if cu_sql_probe_dsn "$BRAIN_TEST_DSN"; then
      export POSTGRES_DSN="${POSTGRES_DSN:-$BRAIN_TEST_DSN}"
      export CU_TEST_POSTGRES_MODE=host
      echo "▶ BRAIN_TEST_DSN (caller override) OK"
      return 0
    fi
    echo "lib-test-env: BRAIN_TEST_DSN is set but not protocol-reachable" >&2
    if [[ "$require_live" == "1" ]]; then
      return 1
    fi
  fi

  if ! cu_ensure_compose_postgres "$root"; then
    export CU_TEST_POSTGRES_MODE=none
    unset BRAIN_TEST_DSN POSTGRES_DSN 2>/dev/null || true
    if [[ "$require_live" == "1" ]]; then
      echo "lib-test-env: live Postgres required but Compose postgres is unavailable" >&2
      return 1
    fi
    echo "▶ live Postgres unavailable — unit/inproc only (CU_REQUIRE_LIVE=0)"
    return 0
  fi

  local port="${POSTGRES_PORT:-5432}"
  local tcp_ok=0
  local sql_ok=0
  if cu_tcp_probe "127.0.0.1" "$port" 2; then
    tcp_ok=1
  fi
  if cu_sql_probe_dsn "$host_dsn"; then
    sql_ok=1
  fi

  if [[ "$tcp_ok" -eq 1 && "$sql_ok" -eq 1 ]]; then
    export BRAIN_TEST_DSN="$host_dsn"
    export POSTGRES_DSN="${POSTGRES_DSN:-$host_dsn}"
    export CU_TEST_POSTGRES_MODE=host
    echo "▶ live Postgres: host DSN ready (protocol probe OK)"
    return 0
  fi

  if [[ "$tcp_ok" -eq 1 && "$sql_ok" -eq 0 ]]; then
    cu_print_half_open_hint "Postgres on 127.0.0.1:${port}"
  fi

  # Host path blocked — run suite inside Compose network when image is available.
  if cu_ensure_pytest_network_image "$root"; then
    unset BRAIN_TEST_DSN
    export POSTGRES_DSN="$network_dsn"
    export CU_TEST_POSTGRES_MODE=network
    echo "▶ live Postgres: host port blocked — will use pytest-network.sh"
    return 0
  fi

  export CU_TEST_POSTGRES_MODE=none
  unset BRAIN_TEST_DSN 2>/dev/null || true
  if [[ "$require_live" == "1" ]]; then
    echo "lib-test-env: cannot reach Postgres on host and pytest image is missing" >&2
    return 1
  fi
  echo "▶ live Postgres unavailable — unit/inproc only (CU_REQUIRE_LIVE=0)"
  return 0
}

# Optional helper for Redis-required suites (not part of default pre-push unit path).
# Usage: cu_require_redis_host || exit 1
cu_require_redis_host() {
  local url port
  url="$(cu_default_redis_url_host)"
  port="${REDIS_PORT:-6379}"
  if cu_redis_probe_url "$url"; then
    export REDIS_URL="${REDIS_URL:-$url}"
    export REDIS_ENABLED="${REDIS_ENABLED:-1}"
    echo "▶ live Redis: host URL ready (PING OK)"
    return 0
  fi
  if cu_tcp_probe "127.0.0.1" "$port" 2; then
    cu_print_half_open_hint "Redis on 127.0.0.1:${port}"
  else
    echo "lib-test-env: Redis not reachable on 127.0.0.1:${port}" >&2
  fi
  return 1
}
