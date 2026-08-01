# Type Checking

ContextUnity uses [basedpyright](https://docs.basedpyright.com/) for static type analysis across all packages and services.

## Running Locally

```bash
# Full monorepo (same as pre-commit quality gate):
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run basedpyright --project pyrightconfig.json --warnings

# Stricter warnings on core only:
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run basedpyright packages/core/src --warnings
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

1. Run the direct `--warnings` gate above. It must report **zero errors and zero warnings**; do not use `--level error` or another downgrade as acceptance evidence.
2. **No `type: ignore`**, pyright rule downgrade, or suppression anywhere in first-party non-generated source.
3. **No `Any`** or `cast()` anywhere in first-party non-generated source. Model and validate ingress with a concrete type, `TypedDict`, Pydantic model, `Protocol`, or `TypeGuard`; narrow bare `object` with `isinstance` or **`contextunity.core.narrowing`** (`as_str`, `as_json_dict`, …). For L3 payload keys use `sdk.payload.get_*` — see [type-boundaries.md §4.5](../architecture/type-boundaries.md).
4. **Pydantic ingress** uses `model_validate` with a boundary model configured `frozen=True`, `strict=True`, and `extra="forbid"`. Catch `pydantic.ValidationError` concretely and raise a registered domain error with `from exc`.
5. **Application/domain exceptions** inherit `ContextUnityError`; register each code with `@register_error` and map public gRPC errors through `ErrorRegistry`.
6. **No bare `except`**. Catch concrete exceptions. Use `except Exception` only in a gRPC middleware, worker loop, or CLI entrypoint containment boundary; log/measure the cause and re-raise registered `INTERNAL_ERROR` with `from exc`. Graceful degradation requires an optional capability, `# graceful-degrade: <reason>`, and telemetry; never swallow or relabel a bug.

## Error Contract Tests

```bash
uv run pytest packages/core/tests/test_exceptions_contract.py -v
```
