# Forge Test Instructions

Read [`../AGENTS.md`](../AGENTS.md), [`../../../TESTS.md`](../../../TESTS.md),
and [`../../../tests/AGENTS.md`](../../../tests/AGENTS.md) before changing Forge tests.

## Ownership Map

| Path | Owns | Must not contain |
| --- | --- | --- |
| `services/forge/tests/` | Fast dashboard contracts and local composition tests | Real PostgreSQL, real localhost gRPC transport, or production CLI process scenarios |
| `../../../tests/integration_inproc/forge/` | Real `grpc.aio` localhost servers, generated Brain/Router clients, production interceptors, and Forge client seams | Mock-only transport proofs |
| `../../../tests/integration/cli/` | Real `contextunity local` processes and lifecycle behavior | In-process-only client tests or SQLite-only unit cases |
| `../../../tests/integration/brain/postgres/` | Forge-facing Brain trace queries that require migrated PostgreSQL, transactions, or backend parity | SQLite-only dashboard cases |

Mark every in-process Forge module with `integration` and `inproc`. Mark every
CLI/process module with `integration`. Mark every PostgreSQL module with
`integration` and `integration_live`.

## Fixtures And Cleanup

- Use the autouse `forge_revocation_redis` fixture to revoke tokens or to take
  Redis offline. It serves only the default Redis URL. Do not patch
  `is_token_revoked` or the Forge verifier.
- Use package-qualified imports for Forge support modules when a test is outside
  `services/forge/tests`.
- Keep real gRPC servers on `127.0.0.1:0` and stop them in `finally` blocks.
- Restore restrictive permission modes in `finally` blocks so pytest's fresh
  basetemp cleanup emits no `rm_rf` warnings.
- Use the root `brain_test_dsn` fixture and
  `tests.integration.brain.postgres.support` for migrated PostgreSQL tests.
- Preserve direct connections only when the assertion needs independent
  persistence, security, corruption, concurrency, or cleanup evidence.

Use the commands and widening rules in [`../../../TESTS.md`](../../../TESTS.md).
