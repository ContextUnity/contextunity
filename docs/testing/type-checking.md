# Type Checking

ContextUnity uses [basedpyright](https://docs.basedpyright.com/) for static type analysis across all packages and services.

## Running Locally

```bash
# Full project check (same as CI/pre-commit):
.venv/bin/basedpyright --level error

# Check a specific service:
.venv/bin/basedpyright --level error services/router/src/

# Check core package:
.venv/bin/basedpyright --level error packages/core/src/
```

## Configuration

Type checking is configured in [`pyrightconfig.json`](../pyrightconfig.json):
- **Included**: `packages/core/src`, `services/{router,brain,worker,shield}/src`
- **Excluded**: Auto-generated protobuf files (`*_pb2.py`, `*_pb2_grpc.py`)
- **Python version**: 3.12
- **Execution environments**: Per-service with correct `extraPaths`

## Pre-Commit Hook

The basedpyright check runs automatically on every commit via pre-commit:

```yaml
# .pre-commit-config.yaml
- id: basedpyright
  name: basedpyright type check
  entry: .venv/bin/basedpyright --level error
  language: system
  pass_filenames: false
  always_run: true
  types: [python]
```

To run all pre-commit hooks manually:

```bash
uv run pre-commit run --all-files
```

## Rules

1. **No `type: ignore`** in production code without inline justification.
2. **No `Any`** without an inline comment explaining why stronger typing is not feasible.
3. **No `cast()`** unless dealing with untyped third-party code or generated stubs. Prefer `isinstance` narrowing or `Protocol`.
4. **All exception codes** must be registered in `ErrorRegistry` via `@register_error`.
5. **All `except Exception`** handlers in service code must either re-raise as a domain exception or have a `# graceful-degrade: <reason>` comment.

## Error Contract Tests

Run the exception hierarchy contract tests:

```bash
uv run pytest packages/core/tests/test_exceptions_contract.py -v
```

These tests validate:
- All exceptions inherit from `ContextUnityError`
- All error codes are registered in `ErrorRegistry`
- No duplicate codes across services
- Service codes follow prefix conventions (`ROUTER_*`, `BRAIN_*`, etc.)
- Default messages are safe for client exposure
