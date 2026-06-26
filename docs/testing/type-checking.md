# Type Checking

ContextUnity uses [basedpyright](https://docs.basedpyright.com/) for static type analysis across all packages and services.

## Running Locally

```bash
# Full monorepo (same as pre-commit quality gate):
uv run basedpyright --project pyrightconfig.json --warnings

# Stricter warnings on core only:
uv run basedpyright packages/core/src --warnings
```

## Configuration

Single root [`pyrightconfig.json`](../../pyrightconfig.json) extends [`types/django/pyrightconfig.base.json`](../../types/django/pyrightconfig.base.json):

- **Included**: `packages/{core,cli}/src`, all `services/*/src`, `extensions/{commerce,rag,spatial}/src`
- **Excluded**: protobuf stubs, tests, migrations
- **Mode**: `typeCheckingMode: strict`, **Python 3.13**
- **Django stubs**: `types/django/stubs` via `stubPath` + per-package `executionEnvironments` (strict model field checks; no `report*`: `"none"` overrides)
- **Third-party stubs**: `reportMissingTypeStubs: false` in baseline — targeted stubs in `types/django/stubs/` instead of CI noise per PyPI package
- External Django hosts extend the same baseline — see [`types/django/README.md`](../../types/django/README.md)

## Pre-Commit Hook

Via [`.pre-commit-config.yaml`](../../.pre-commit-config.yaml): protos, ruff (`check --fix` + `format`), basedpyright (`--warnings`, zero errors/warnings), pytest for staged areas.

```bash
uv run pre-commit run --all-files
```

## Pre-Push Hook

Full pytest including `tests/integration_inproc` and all extension tests — see [`scripts/hooks/pre-push`](../../scripts/hooks/pre-push).

## Rules

1. **No `type: ignore`** in production code without inline justification.
2. **No `Any`** without an inline comment explaining why stronger typing is not feasible.
3. **No `cast()`** unless dealing with untyped third-party code or generated stubs. Prefer `isinstance` narrowing, `Protocol`, or **`contextunity.core.narrowing`** (`as_str`, `as_json_dict`, …) for bare `object`; use `sdk.payload.get_*` for L3 payload keys — see [type-boundaries.md §4.5](../architecture/type-boundaries.md).
4. **All exception codes** must be registered in `ErrorRegistry` via `@register_error`.
5. **All `except Exception`** handlers in service code must either re-raise as a domain exception or have a `# graceful-degrade: <reason>` comment.

## Error Contract Tests

```bash
uv run pytest packages/core/tests/test_exceptions_contract.py -v
```
