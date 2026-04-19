# Monorepo root tests

| Directory / file | Role | Marker |
|------------------|------|--------|
| [`contracts/`](contracts/) | Fast smoke: metadata, tokens, `ContextUnit` invariants | `contract` |
| [`integration_inproc/`](integration_inproc/) | `grpc.aio` localhost:0 + real servicers + SDK round-trips | `inproc` |
| `test_service_mesh_auth.py`, `test_token_compliance.py`, `test_architecture_conformance.py` | Static / interceptor contract guards | `contract` |
| [`LIVE_INFRA.md`](LIVE_INFRA.md) | When to use Postgres / Redis-backed suites | `integration_live` |

Service packages keep their own `tests/` trees; only **semantic storage** and
similar concerns belong in optional live-infra jobs (see `LIVE_INFRA.md`).
