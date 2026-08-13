# Test routing (ContextUnity)

**Leading word:** honest green. Load this index only when a test/gate state is
entered, then load exactly one procedure below. The Contract-bound `acdd-flow`
proof policy owns authoring timing and sensitivity requirements.
Under `deferred-final-test`, final test authoring loads global
`test-contract-seam` plus the repository add-on after implementation review
converges. Builders run existing tests only.

**Always-on invocation** (every pytest run unless a procedure below names a
scripted gate): from `contextunity/` use the quiet narrow form in
[`AGENTS.md` → Test invocation](../../AGENTS.md#test-invocation-always) —
`UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest <target> -q --tb=line`.
Escalate to `--lf -q --tb=short` only after a fail. Do not default to `-v`/`-vv`
or a whole-repo suite.

| Current verification state | Load |
|---|---|
| Narrow existing proof, late contract-seam test, changed module, component/static widening | [testing/focused.md](testing/focused.md) |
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
