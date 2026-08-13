# Brain SDK boundary

**Owner:** `packages/core` for the client contract and `services/brain` for RPC
behavior. This reference prevents obsolete direct-integration guidance from
becoming a second API specification.

## Choose the boundary first

External projects and extensions normally connect to Router, not directly to
Brain. Use [connect-project-to-router.md](connect-project-to-router.md) for that
path. `BrainClient` is intended for trusted platform services that hold or
forward a valid ContextToken. `BrainClientBase._get_metadata()` is the authority
for authentication and rejects clients without a token/token factory/backend.

Never use direct Brain database access.

## Current client surface

The public client is exported as:

```python
from contextunity.core import BrainClient
```

Use it as an async context manager and pass the explicit tenant selection
required by the selected RPC. For retrieval, construct one validated
`SearchScope` and call `search_cells(...)`; it returns the full
`SearchCellsResult`, and application callers must handle the terminal summary or
call `require_applied()`. There is no policy façade, cells-only return, or scope
fallback. `ingest_document(...)` invokes Brain's document
enrichment/ingestion pipeline.

Do not copy a method list into agent guidance. Inspect these live authorities:

- composition/export: `packages/core/src/contextunity/core/sdk/clients/brain/__init__.py`
- connection/auth: `packages/core/src/contextunity/core/sdk/clients/brain/base.py`
- knowledge operations: `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py`
- generated RPC contract: `packages/core/protos/contextunity/brain.proto`
- focused client tests: `packages/core/tests/test_brain_client_local.py`

The constructor accepts `host`, `token`, `tenant_id`, and `auth_backend`; there
is no `mode="local"` contract. Host/config defaults are owned by
`BaseServiceClient` and platform settings, so verify them in live code rather
than repeating environment defaults here.

## Changes and verification

For SDK/RPC changes, use `core-contract-change`; when a proto changes, also use
`proto-change`. Verify token forwarding and local signing, tenant/scope policy,
typed error mapping, generated stubs, and at least one service-side behavior
path. Regenerate API docs through the repo-map/doc procedure after public API or
docstring changes.
