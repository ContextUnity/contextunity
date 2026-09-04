# Contract smoke tests (`@pytest.mark.contract`)

These tests validate **deterministic, in-process contracts** without requiring any
running microservices:

- Token minting and signing backend wiring (HMAC in CI)
- SDK clients building valid gRPC metadata (`authorization`, trace context)
- `ContextUnit` field invariants (e.g. `trace_id` propagation on plain objects)
- Architecture scanners in `test_architecture_*.py` (Router/Forge/Brain surfaces, getenv, protos, JSON, payload accessors). Signing-factory and removed-kwarg freeze remain in [`../test_architecture_conformance.py`](../test_architecture_conformance.py).

They intentionally **do not** open TCP connections or assert cross-service RPC
semantics. For that, see [`../integration_inproc/README.md`](../integration_inproc/README.md).

## Marker: `contract`

Registered in the repo root [`pyproject.toml`](../../pyproject.toml). Use
`@pytest.mark.contract` on modules under `tests/contracts/`.
