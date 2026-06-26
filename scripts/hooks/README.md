# Git hooks

| Event | Config | Checks |
|-------|--------|--------|
| **commit** | [`.pre-commit-config.yaml`](../../.pre-commit-config.yaml) | protos, **quality-gate** (ruff fix+format + basedpyright `--warnings` + pytest staged) |
| **push** | [`pre-push`](pre-push) | root contracts, package/service suites, commerce Django contract guards |

```bash
./scripts/install-hooks.sh
```

## Quality gate (pre-commit)

[`quality-gate.sh`](quality-gate.sh) auto-fixes with `ruff check --fix`, applies `ruff format`, runs `basedpyright --warnings` (0 errors, 0 warnings), and pytest for staged dirs.

On failure, [`agent-hints.sh`](agent-hints.sh) prints hints by **combined exit code** (sum of bits):

| Bit | Code | Tool |
|-----|------|------|
| +1 | ruff check | fix remaining lint (hook already ran `--fix`) |
| +2 | ruff format | re-run `ruff format .` and re-stage |
| +4 | basedpyright | type-boundaries docs, no Any/cast/ignore |
| +8 | pytest staged | re-run failed test dirs |

Example: exit `5` = ruff check (+1) + pyright (+4).

## Pyright — один конфіг

[`pyrightconfig.json`](../../pyrightconfig.json) — усі packages/services/extensions. Extends [`types/django/pyrightconfig.base.json`](../../types/django/pyrightconfig.base.json) (strict, Python 3.13, Django stubs via `stubPath`; без `report*`: `"none"` у конфігу).

Канон: [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md) · skill `contract-boundaries`.

**Заборонено** без обґрунтування в diff: `Any`, `cast()`, `# type: ignore` / `# pyright: ignore`.
На межах — `contextunity.core.narrowing`, `is_json_dict`, `sdk.payload.get_*`, `Protocol`.

```bash
uv run basedpyright --project pyrightconfig.json --warnings
```

## pre-push

CI-сумісний строгий gate:

- `tests/` root contracts + in-process integration
- `packages/*/tests/`
- `services/*/tests/`
- explicit Commerce Django contract guards with test settings

Do not use a blanket `extensions/*/tests/` here: some extension suites require
project-specific Django settings or external fixtures. Add reliable extension
contract guards explicitly.
