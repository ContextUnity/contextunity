# Optional live infrastructure tests

Use **`@pytest.mark.integration_live`** (see root `pyproject.toml`) only when a
scenario depends on **real external state** that in-process gRPC cannot model:

| Concern | Typical location | Marker / env |
|--------|------------------|--------------|
| **Postgres + pgvector** (Brain storage, retrieval semantics) | `services/brain/tests/`, `tests/integration_inproc/*_live.py` | `--brain-test-dsn` or `BRAIN_TEST_DSN` (auto from hooks/root conftest when protocol-reachable) |
| **Redis mesh discovery** | process `serve()` only — not unit `get_core_config()` | production / `resolve_runtime_endpoints` |
| **Redis-backed revocation** (shared deny cache) | Shield / security paths that need a real Redis | `REDIS_ENABLED=1` + reachable Redis; not default unit |

## Lanes (do not blur)

| Lane | Redis | Postgres | Discovery |
|------|-------|----------|-----------|
| **Unit / inproc** | off (`REDIS_ENABLED=0` default via root `conftest.py`) | optional live DSN for parity tests only | **no** mesh I/O on config load |
| **Prod-like Postgres (pre-push)** | off for unit path | required (`CU_REQUIRE_LIVE=1`) | no |
| **Live Redis suite** | on + protocol PING | as needed | only tests that assert discovery/revocation |
| **Service process** | as configured | as configured | **once** at `serve()` via `resolve_runtime_endpoints` |

## Why unit does not open Redis

A live Compose stack registers bridge endpoints (`172.x`) in Redis. If unit
config load called discovery, tests would either hang on half-open Docker ports
or silently use container IPs from the host. Config parse is pure; mesh
resolution is a service-startup concern.

Override isolation only when intentional:

```bash
REDIS_ENABLED=1 uv run pytest path/to/redis_required_test.py
# or
CU_TEST_ALLOW_REDIS=1 REDIS_ENABLED=1 …
```

`POSTGRES_DSN` is the Brain runtime setting, not a test selector. Live Brain
tests use only the dedicated pytest config seam: pass `--brain-test-dsn` for a
one-off endpoint or let the gate/root bootstrap provide `BRAIN_TEST_DSN`.

Host Redis probe helper (hooks): `cu_require_redis_host` in
`scripts/hooks/lib-test-env.sh`.

Do **not** add new root-level suites that require Docker Compose for “mesh”
coverage unless both **contract** (`tests/contracts/`) and **in-process**
(`tests/integration_inproc/`) are insufficient.
