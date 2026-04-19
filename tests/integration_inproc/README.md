# In-process gRPC integration (`@pytest.mark.inproc`)

These tests start a real `grpc.aio.server()` on `127.0.0.1:0` with **production
servicers and permission interceptors**, then drive them with the **real SDK
clients** from `contextunity.core`.

- **Fake or stubbed dependencies** live *behind* the servicer boundary (mocked
  Temporal engine, patched Router graph resolution, Shield config pointing at a
  temp SQLite DB, etc.).
- **No Docker**, no compose, no external microservice processes.

`ShieldPermissionInterceptor` normally resolves **Ed25519** keys from Shield’s
SQLite PKI. For **HMAC open-source tokens**, `conftest.py` installs a small
hybrid on `_build_verifier_backend` so CI can still hit the real `Scan` path
with the same `ServicePermissionInterceptor` HMAC fallback as other services.

## Marker: `inproc`

See root [`pyproject.toml`](../../pyproject.toml).

## Live infra boundary (Postgres / Redis)

Some semantics **cannot** be reproduced faithfully with only in-process gRPC:

| Layer | Where it lives | Why it is “live” |
|-------|----------------|------------------|
| **Brain + pgvector** | `services/brain/tests/integration/` | Storage, SQL, embedding index behaviour |
| **Shield revocation store** | `services/shield/tests/` (Redis-backed paths) | Shared revocation semantics across processes |

Everything else should prefer **contract** (`tests/contracts/`, static guards) or
**in-process** (this directory) before adding new compose-based suites.
