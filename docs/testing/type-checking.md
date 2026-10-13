---
title: "Type Checking"
doc_type: contract
---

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

The root [`pyrightconfig.json`](../../pyrightconfig.json) configures monorepo checks directly:

- **Included**: `packages/{core,cli,django}/{src,tests}`, service `src` and `tests` trees, Brain benchmarks, `extensions/{commerce,rag,spatial}/{src,tests}`, and root `tests`.
- **Excluded**: generated protobuf stubs, migrations, compiled files, and the two Commerce catalogue model modules named in the root configuration.
- **Mode**: `typeCheckingMode: strict` on every included path. **Python 3.13**. Do not set `typeCheckingMode: off`/`basic` or `report*: none` on test execution environments.
- **Stub path**: `extensions/commerce/stubs` contains Commerce-owned partial stubs. Keep targeted stubs with their consuming package or service.
- **Django SDK typing**: `packages/django` ships the public `contextunity.django` annotations and `py.typed` marker. The installed package resolves this API without a repository-local Django stub path.
- **Missing type stubs**: `reportMissingTypeStubs: false` is set in the root configuration; targeted overrides remain package-owned.

## Pre-Commit Hook

Via [`.pre-commit-config.yaml`](../../.pre-commit-config.yaml): protos, ruff (`check --fix` + `format`), basedpyright (`--warnings`, zero errors/warnings), pytest for staged areas.

```bash
uv run pre-commit run --all-files
```

## Pre-Push Hook

The pre-push hook runs all lightweight owners and path-selected resource lanes.
See [`TESTS.md`](../../TESTS.md) for explicit in-process, process, and live gates.

## Rules

1. Run the direct `--warnings` gate above. It must report **zero errors and zero warnings**; do not use `--level error` or another downgrade as acceptance evidence.
2. **No `type: ignore`**, pyright rule downgrade, or suppression anywhere in first-party non-generated source.
3. **No `Any`** or `cast` anywhere in first-party non-generated source. Model and validate ingress with a concrete type, `TypedDict`, Pydantic model, `Protocol`, or `TypeGuard`; narrow bare `object` with `isinstance` or **`contextunity.core.narrowing`** (`as_str`, `as_json_dict`, …). For L3 payload keys use `sdk.payload.get_*` — see [type-boundaries.md §4.5](../architecture/type-boundaries.md).
4. **Pydantic ingress** uses `model_validate` with a boundary model configured `frozen=True`, `strict=True`, and `extra="forbid"`. Catch `pydantic.ValidationError` concretely and raise a registered domain error with `from exc`.
5. **Application/domain exceptions** inherit `ContextUnityError`; register each code with `@register_error` and map public gRPC errors through `ErrorRegistry`.
6. **No bare `except`**. Catch concrete exceptions. Use `except Exception` only in a gRPC middleware, worker loop, or CLI entrypoint containment boundary; log/measure the cause and re-raise registered `INTERNAL_ERROR` with `from exc`. Graceful degradation requires an optional capability, `# graceful-degrade: <reason>`, and telemetry; never swallow or relabel a bug.

## Error Contract Tests

```bash
uv run pytest packages/core/tests/test_exceptions_contract.py -v
```
