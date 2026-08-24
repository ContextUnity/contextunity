# Brain SDK Boundary

`packages/core` owns the client contract and `services/brain` owns RPC behavior.
External projects and extensions normally connect to Router, not directly to
Brain. `BrainClient` is for trusted platform services with a valid ContextToken;
never access the Brain database directly.

Inspect the current public export, authentication, knowledge operations, proto,
and focused tests before changing this boundary:

- `packages/core/src/contextunity/core/sdk/clients/brain/__init__.py`
- `packages/core/src/contextunity/core/sdk/clients/brain/base.py`
- `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py`
- `packages/core/protos/contextunity/brain.proto`
- `packages/core/tests/test_brain_client_local.py`

Use the client as an async context manager with explicit tenant selection. Keep
token forwarding, scope policy, typed error mapping, generated stubs, and one
service-side behavior path under focused verification. Use `proto-change` when
the protobuf contract changes and refresh API documentation after public SDK or
docstring changes.
