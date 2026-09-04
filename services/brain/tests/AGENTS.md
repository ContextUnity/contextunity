# Brain Test Instructions

Read [`../AGENTS.md`](../AGENTS.md),
[`../../../TESTS.md`](../../../TESTS.md), and
[`../../../tests/AGENTS.md`](../../../tests/AGENTS.md) before changing Brain tests.

## Ownership Map

| Path | Owns | Must not contain |
| --- | --- | --- |
| Root test modules | Fast SQLite, parsing, local composition, and deterministic storage behavior | Postgres/RLS/migration scenarios |
| `integration/` | Remaining local composition tests pending reclassification | New external or Postgres integration tests |
| `../../../tests/integration_inproc/brain/` | Real localhost gRPC, generated SDK, interceptor, and handler seams | Mock-only transport proofs |
| `../../../tests/integration/brain/postgres/` | Postgres, RLS, migration, concurrency, restart, and durable parity behavior | SQLite-only cases |

Mark every root in-process module with `integration` and `inproc`. Mark every
root Postgres module with `integration` and `integration_live`. Split mixed
SQLite/Postgres modules by backend before moving them; preserve each unique
observable assertion and record every deleted nodeid's stronger replacement.

## Fixtures And Imports

- Use `tests/conftest.py::brain_test_dsn` and
  `tests.integration.brain.postgres.support` for migrated disposable Postgres
  schemas.
- Keep direct owner connections only when the assertion needs corruption, RLS,
  concurrency, catalog, or independent durable readback evidence.
- Use package-qualified test-support imports. Do not mutate `sys.path`, probe
  Postgres during ordinary pytest startup, or derive a test DSN from
  `POSTGRES_DSN`.

Use the commands and widening rules in [`../../../TESTS.md`](../../../TESTS.md).
