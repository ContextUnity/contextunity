# Core Test Instructions

Read [`../AGENTS.md`](../AGENTS.md), [`../../../TESTS.md`](../../../TESTS.md),
and [`../../../tests/AGENTS.md`](../../../tests/AGENTS.md) before changing Core tests.

## Test Placement

| Path | Owns | Must not contain |
| --- | --- | --- |
| `packages/core/tests/` (including `sdk/`, `manifest/`, and `discovery/`) | Fast deterministic unit and component tests, parsers, typed contracts, and protocol-faithful unavailable-boundary fakes | Real localhost gRPC transport, generated client/server, interceptor transport, or live infrastructure assertions |
| `tests/integration_inproc/core/` | Real `grpc.aio` localhost server, generated stub, interceptor, and SDK transport seams | Mock-only transport proofs or private service calls |
| `tests/integration/` | Cross-process, real Redis/Postgres, durable persistence, restart, or external integration | Unit-only Core behavior |

- Mark Core package-root tests `unit`.
- Mark real localhost transport tests `integration` and `inproc`, then move them to `tests/integration_inproc/core/`.
- Mark real Redis, Postgres, process, or durable persistence tests `integration_live`; use an existing root live harness and never discover infrastructure during ordinary collection.
- Split a module with mixed unit and transport cases by behavior seam before moving it. Preserve every unique observable assertion and record `old nodeid -> retained nodeid` for deletions or rewrites.
- Do not create or restore `packages/core/tests/unit/`; Core unit tests belong directly under this package tree.

## Test Seams

- Prefer public Core SDK, parser, configuration, registry, service-health, and token seams.
- Fake only unavailable external boundaries. Do not patch Core private facades, mutate private module state, or assert private mock calls when a public observable is available. A named defensive exception is allowed only when no public seam can construct the required threat state; record the production-contract blocker.
- Keep malformed wire, security denial, compatibility, cleanup, and fail-closed tests when current production code consumes the input or defends the boundary.
- Remove history-only export, signature, removed-keyword, or absent-feature tests unless a current public, security, migration, or operational contract requires the surface to remain absent.
- Do not use `sys.path` mutations, `Any`, casts, ignores, `object.__new__`, or signature mutation workarounds.

Use the commands and widening rules in [`../../../TESTS.md`](../../../TESTS.md).
