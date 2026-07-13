# Git hooks

| Event | Config | Checks |
|-------|--------|--------|
| **commit** | [`.pre-commit-config.yaml`](../../.pre-commit-config.yaml) | protos, **quality-gate** (ruff + basedpyright + staged pytest with Postgres env prep) |
| **push** | [`pre-push`](pre-push) → [`run-pytest-gate.sh`](run-pytest-gate.sh) | full unit/inproc + prod-like Postgres + commerce |

```bash
./scripts/install-hooks.sh
```

**Lane map (PATH L CLI vs Compose Postgres vs full gate):** agent skill
[`.agents/skills/test-suite/SKILL.md`](../../.agents/skills/test-suite/SKILL.md).

## Full gate entry

```bash
./scripts/hooks/pre-push
# equivalent:
bash scripts/hooks/run-pytest-gate.sh
```

[`lib-test-env.sh`](lib-test-env.sh) starts Compose **postgres** when needed, exports
`BRAIN_TEST_DSN` for prod-like storage tests, falls back to
`infrastructure/docker/pytest-network.sh` if host ports are blocked.

No manual `export BRAIN_TEST_DSN=…` for the default gate.

| Variable | Meaning |
|----------|---------|
| `CU_REQUIRE_LIVE=1` | default — fail if Postgres cannot be used |
| `CU_REQUIRE_LIVE=0` | unit/inproc only (offline) |
| `CU_DISABLE_AUTO_BRAIN_TEST_DSN=1` | disable root `conftest.py` auto-DSN |
| `BRAIN_TEST_DSN` | optional override (must be reachable) |

## Quality gate (pre-commit)

[`quality-gate.sh`](quality-gate.sh): ruff fix/format, basedpyright `--warnings`, staged pytest via [`pytest-staged.sh`](pytest-staged.sh).

On failure, [`agent-hints.sh`](agent-hints.sh) uses combined exit bits: +1 ruff check, +2 format, +4 pyright, +8 pytest.

## Pyright

[`pyrightconfig.json`](../../pyrightconfig.json). Canon: [type-boundaries.md](../../docs/architecture/type-boundaries.md).

```bash
uv run basedpyright --project pyrightconfig.json --warnings
```
