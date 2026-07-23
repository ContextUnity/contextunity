# Test routing (ContextUnity)

**Leading word:** honest green. Load this index only when a test/gate state is
entered, then load exactly one procedure below. generic plugin `tdd` owns red-green-refactor.

| Current verification state | Load |
|---|---|
| First red, changed module, component/static widening | [testing/focused.md](testing/focused.md) |
| Shared wire, strict payload, storage/export, auth/config, cross-service path | [testing/compositional.md](testing/compositional.md) |
| Exact pre-push, live Postgres decision, structured receipt | [testing/release.md](testing/release.md) |
| Required failure, flake, warning, timeout, suite-order/process disagreement | [test-failure-recovery.md](test-failure-recovery.md) |

Do not load all procedures in advance. Move to the next procedure only after the
current narrower gate is green or has a classified blocker.

| Term | Means |
|---|---|
| Unit/inproc | Fakes, SQLite, ephemeral gRPC; Redis off by default |
| PATH L | `contextunity local up`; local SQLite/Huey path |
| PATH T/prod-like | Compose Postgres/Redis/services; Temporal when required |
| Live Postgres | Real DSN, RLS, and durable-storage parity |
| Compose E2E | Opt-in full mesh (`CU_COMPOSE_E2E=1`) |

One public contract spans PATH L and PATH T. Claim only the lane that actually
ran; a unit green does not prove live storage or Compose behavior.
