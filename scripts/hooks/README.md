# Git hooks

| Event | Config | Checks |
|-------|--------|--------|
| **commit** | [`.pre-commit-config.yaml`](../../.pre-commit-config.yaml) | protos, **quality-gate** (ruff + basedpyright + staged pytest with Postgres env prep) |
| **push** | [`pre-push`](pre-push) → [`run-pytest-gate.sh`](run-pytest-gate.sh) | **default:** unit/inproc + commerce (serial, **no** live Postgres); **opt-in:** full + live Postgres |

```bash
./scripts/install-hooks.sh
```

**Lane map (PATH L CLI vs Compose Postgres vs full gate):** agent skill
[ContextUnity ACDD testing procedure](../../.agents/skills/contextunity-acdd/references/testing.md).

## Full gate entry

```bash
# Default pre-push path (fast): unit/inproc + commerce, no live Postgres
./scripts/hooks/pre-push
# equivalent:
bash scripts/hooks/run-pytest-gate.sh

# When you touch Brain storage, RLS, Postgres parity, live DB paths:
# Run this directly from a host terminal with Docker socket access. Do not use
# lean-ctx, another sandbox wrapper, or a short external timeout.
CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push
# or on push:
CU_REQUIRE_LIVE=1 git push
```

[`lib-test-env.sh`](lib-test-env.sh) (only when `CU_REQUIRE_LIVE=1`) starts Compose
**postgres** when needed, exports `BRAIN_TEST_DSN` after a **protocol** probe
(not TCP-only), falls back to `infrastructure/docker/pytest-network.sh` if the
host path is blocked/half-open.

Default unit gate **forces** `CU_DISABLE_AUTO_BRAIN_TEST_DSN=1` so a running
Compose Postgres does not silently re-enable live tests via root `conftest.py`.

**Architecture:** unit/inproc does **not** open Redis (root `conftest.py` defaults
`REDIS_ENABLED=0`). Mesh discovery runs at service `serve()`, not on every
`get_core_config()`. Live Redis suites opt in with `REDIS_ENABLED=1` + reachable Redis
(`cu_require_redis_host` helper). Lanes: [`tests/LIVE_INFRA.md`](../../tests/LIVE_INFRA.md).

| var | Meaning |
|-----|---------|
| `CU_REQUIRE_LIVE=0` | **default** for pre-push — unit/inproc only (live tests skip) |
| `CU_REQUIRE_LIVE=1` | ensure Compose Postgres; fail if unreachable; run live tests |
| `CU_DISABLE_AUTO_BRAIN_TEST_DSN=1` | disable root `conftest.py` auto-DSN (set by default unit gate) |
| `BRAIN_TEST_DSN` | opt override when live is on (must be **protocol**-reachable) |
| `--brain-test-dsn` | pytest option that overrides `BRAIN_TEST_DSN` for one invocation; `POSTGRES_DSN` never enables live tests |
| `REDIS_ENABLED` | default `0` under pytest; set `1` only for Redis-required tests |
| `CU_TEST_ALLOW_REDIS=1` | skip root conftest Redis isolation setdefault |

## Quality gate (pre-commit)

[`quality-gate.sh`](quality-gate.sh): ruff fix/format, basedpyright `--warnings`, staged pytest via [`pytest-staged.sh`](pytest-staged.sh).
On failure, [`agent-hints.sh`](agent-hints.sh) uses combined exit bits: +1 ruff check, +2 format, +4 pyright, +8 pytest.

Pre-commit staged pytest still defaults to `CU_REQUIRE_LIVE=1` so Brain/live
paths touched in the commit are not silently skipped.

[`pyrightconfig.json`](../../pyrightconfig.json). Canon: [type-boundaries.md](../../docs/architecture/type-boundaries.md).

```bash
uv run basedpyright --project pyrightconfig.json --warnings
```
