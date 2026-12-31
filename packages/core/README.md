---
title: "ContextUnity Core"
doc_type: guide
---

# ContextUnity Core

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](../../LICENSE)

ContextUnity Core is the **Kernel** of the [ContextUnity](https://github.com/ContextUnity) ecosystem. It provides shared types, gRPC contracts, security tokens, and service SDKs used by every service in the mesh.

> **Canonical architecture & invariants:** [Core contracts](../../docs/architecture/core-contracts.md), [ContextUnit protocol](../../docs/architecture/contextunit-protocol.md), [Type boundaries](../../docs/architecture/type-boundaries.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`ServiceConfig`](src/contextunity/core/config/models.py) / [`load_service_config`](src/contextunity/core/config/factory.py) | Layered network-free C0 service configuration |
| [`to_protobuf`](src/contextunity/core/sdk/contextunit.py) / [`from_protobuf`](src/contextunity/core/sdk/contextunit.py) | Explicit `ContextUnit` domain-to-protobuf conversion |
| [`TokenBuilder`](src/contextunity/core/tokens.py) / [`serialize_token`](src/contextunity/core/token_utils/serialization.py) | `ContextToken` minting, attenuation, and wire signing |
| [`CellSourceRef`](src/contextunity/core/cell_source.py) / [`CellSourceRecord`](src/contextunity/core/cell_source.py) | Open format-agnostic cell-source lifecycle contracts |

---

## What is it for?

- **ContextUnit** — atomic data exchange format with provenance tracking
- **ContextToken** — capability-based security tokens (HMAC or Shield Ed25519)
- **gRPC Contracts** — 6 proto files (`brain`, `router`, `worker`, `shield`, `admin`, `contextunit`) consumed by 5 gRPC servers + Django Admin clients
- **Service SDKs** — BrainClient, RouterClient, WorkerClient
- **Authorization Engine** — unified `authorize()` with permission inheritance
- **Centralized Logging** — structured logs with automatic secret redaction

---

## Quick Start

```bash
# Install
uv add contextunity-core

# Run tests
uv run --package contextunity-core pytest
```

### ContextUnit

```python
from contextunity.core import ContextUnit

unit = ContextUnit(
    payload={"query": "What is RAG?"},
    provenance=["connector:telegram"],
)
```

### ContextToken

```python
from contextunity.core import ContextToken
from contextunity.core.tokens import new_token_id

token = ContextToken(
    token_id=new_token_id(),  # canonical UUIDv4
    user_id="user@example.com",
    permissions=("brain:read", "catalog:read"),
    allowed_tenants=("my_project",),
)

if token.can_read(unit.security):
    print("Access granted!")
```

### BrainClient

```python
from contextunity.core import BrainClient, SearchScope

client = BrainClient(host="localhost:50051")
result = await client.search_cells(
    tenant_id="my_app",
    query_text="How does PostgreSQL work?",
    scope=SearchScope(mode="tenant"),
    limit=5,
)
for cell in result.require_applied():
    print(cell.content)
```

#### Select Engram sources

`BrainClient.select_engram_sources` sends a typed request to Brain and decodes a
typed receipt against that request. The models are defined in
`contextunity.core.engram_sources`; `ProjectEngramAudience` and
`TenantEngramAudience` are defined in `contextunity.core.engram_audience`.

```python
from contextunity.core.engram_sources import (
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
)

# BrainClient method signature
async def select_engram_sources(
    self,
    request: SelectEngramSourcesRequest,
) -> SelectEngramSourcesReceipt: ...
```

The request requires a Project or Tenant audience, a non-empty half-open UTC
acceptance window, and a `max_source_refs` bound from 1 to 64. The receipt binds
to the request audience and window and contains selected CellSource and CellEdge
revisions with their grant and source pins.
Numeric grant and tenant-authority revisions are capped at `2^53 - 1` to stay
exact in protobuf Struct payloads. The Core contract supports Router
consolidation calls authorized by the signed `contextunity.router` service
binding with purpose `engram_consolidation`; this SDK method alone does not
establish the cross-service runtime flow.

#### Select User sources

`BrainClient.select_user_engram_sources` sends the separate strict User request
and decodes a receipt bound to that request. It calls the existing
`SelectEngramSources` RPC and leaves the Project/Tenant method and wire shape
unchanged.

```python
from contextunity.core.engram_sources import (
    SelectUserEngramSourcesReceipt,
    SelectUserEngramSourcesRequest,
)

# BrainClient method signature
async def select_user_engram_sources(
    self,
    request: SelectUserEngramSourcesRequest,
) -> SelectUserEngramSourcesReceipt: ...
```

The request binds one exact `UserEngramAudience` to a non-empty half-open UTC
operation window and a `max_source_refs` bound from 1 to 64; the window does not
filter User evidence by age. The receipt contains sorted unique evidence refs
and current single-ref source hashes. BrainCell entries carry a bounded
excerpt of at most 4096 UTF-8 bytes. CellEdge entries require both endpoint
Cells in the selection. Synapse, verdict, trace, debug-case, and artifact entries
carry the exact owner receipt and a content-free analysis of at most 512 UTF-8
bytes. The decoder checks the request echo, hashes, User owner, cap, ordering, and
endpoint membership. Brain remains responsible for User authorization and
current-source resolution; the SDK method alone does not establish the
cross-service runtime flow or promote execution evidence into memory.

### Federated Toolkits

```python
from contextunity.core.sdk.toolkit import FederatedToolkit, tool

class DatabaseToolkit(FederatedToolkit, stateful=True):
    @tool(timeout=30, retries=2)
    async def run_query(self, query: str):
        # self.ctx is automatically injected by the BiDi stream executor!
        return {"tenant": self.ctx.tenant_id, "query": query}
```

---

## Architecture

```
src/contextunity/core/
├── manifest/               # Declarative project schema + generators
├── sdk/                    # ContextUnit, BrainClient, WorkerClient, bootstrap
├── authz/                  # Unified authorization engine
├── security/               # ServicePermissionInterceptor
├── permissions/            # Permission constants, inheritance, access helpers
├── tokens.py               # ContextToken, TokenBuilder
├── signing.py              # HmacBackend, SessionTokenBackend
├── config.py               # SharedConfig, SharedSecurityConfig
├── logging.py              # Structured logging, secret redaction
├── exceptions.py           # ContextUnityError hierarchy
├── discovery.py            # Redis-based service registration
├── cli/                    # Key minting, admin tools, validation
└── *_pb2.py                # Generated gRPC stubs (8 protos)
```

---

## Configuration

| Variable | Description |
|----------|-------------|
| `LOG_LEVEL` | Logging level (default: INFO) |
| `REDIS_URL` | Redis connection for discovery |
| `CU_PLATFORM_SECRET` | Shared HMAC root when Shield is disabled |
| `CU_PROJECT_SECRET` | Per-project Shield bootstrap secret; temporary no-Shield alias only |
| `CU_SHIELD_GRPC_URL` | Shield endpoint (Enterprise mode) |
| `GRPC_TLS_ENABLED` | gRPC TLS/mTLS toggle; full list in [the environment reference](../../docs/environment.md) |

---

## Security

Security is always enforced — no toggle needed. Backend auto-detected at bootstrap:

| Backend | Mode | Trigger |
|---------|------|---------|
| `HmacBackend` | No Shield | `CU_PLATFORM_SECRET` set |
| `SessionTokenBackend` | Shield | Shield enabled in manifest |

Bootstrap computes prompt versions in both modes. No-Shield mode signs prompt
text with the platform HMAC root; Shield mode publishes canonical prompts to
Shield and registers only prompt references plus versions with Router.

---

## Further Reading

- **Full Documentation**: [ContextUnity Core Docs](https://contextunity.com/docs/architecture/type-boundaries/)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under the Apache License 2.0 — see [LICENSE](../../LICENSE).
