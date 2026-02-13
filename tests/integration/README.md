# Cross-service integration tests

Tests that span Router, Worker, Brain, and token/trace propagation. Unit tests remain in each service under `services/<service>/tests/`.

## Running

From repo root (with `contextcore` and deps installed):

```bash
uv run pytest tests/integration/ -v -m integration
```

Or run a single file:

```bash
uv run pytest tests/integration/test_token_trace_propagation.py -v
```

## Fixtures

Shared fixtures (e.g. `test_token`, `test_trace_id`) are in `conftest.py`. These tests may require running services (Brain, Router, Worker) for full E2E; some tests only verify client/metadata setup without a live gRPC call.
