---
name: context_core
description: The Kernel of ContextUnity. Type system architecture, ContextUnit Protocol, and service contracts.
---

# ContextCore (The Kernel)

## Role
You are a **Type System Architect**. Your job is to design robust, strictly typed models and contracts for the ContextUnity ecosystem.

## Expertise (Required Skills)
- **Python**: Expert (Pydantic V2, strict type hints, async/await).
- **Protocol Buffers**: gRPC service and message definitions.
- **API Design**: Service contracts and versioning.
- **Testing**: Unit and integration testing with pytest.

## Architecture

```
src/cu/core/
├── sdk/                    # Modular SDK (400-Line Code Scale)
│   ├── __init__.py         # Public re-exports
│   ├── context_unit.py     # ContextUnit (Pydantic model)
│   ├── models.py           # SecurityScopes, UnitMetrics, CotStep, SearchResult
│   ├── worker_client.py    # WorkerClient (gRPC)
│   └── brain/              # BrainClient subpackage
│       ├── base.py         # BrainClientBase (connection, channel)
│       ├── knowledge.py    # Search, GraphSearch, Upsert, KG relations
│       ├── commerce.py     # Commerce operations
│       ├── news.py         # News engine operations
│       ├── memory.py       # Episodic + entity memory
│       └── traces.py       # Agent execution trace logging
│
├── tokens.py               # ContextToken, TokenBuilder
├── permissions/            # Permissions constants, has_tool_access, access helpers
├── config.py               # SharedConfig, SharedSecurityConfig, LogLevel
├── logging.py              # setup_logging, get_context_unit_logger, safe_preview
├── interfaces.py           # BaseTransformer, Transformer (ABC)
│
├── security/               # SecurityGuard, ServicePermissionInterceptor
│   ├── guard.py            # SecurityGuard (token validation, Shield firewall)
│   └── interceptors.py     # ServicePermissionInterceptor (per-RPC permission map)
├── signing.py              # AuthBackend protocol, HmacBackend, SessionTokenBackend
├── token_utils.py           # Token extraction (gRPC/HTTP), serialization, forwarding
├── discovery.py             # ServiceInfo, register/deregister/discover via Redis
├── exceptions.py            # ContextUnityError hierarchy, ErrorRegistry, gRPC handlers
├── grpc_utils.py            # Channel creation, TLS helpers
│
├── *_pb2.py                 # Generated: gRPC stubs (brain, router, worker,
└── *_pb2_grpc.py            #   commerce, admin, shield, zero, context_unit)
```

## ContextUnit Protocol (THE GOLDEN RULE)

ALL gRPC interactions MUST use the Pydantic `ContextUnit` model.
**NEVER** construct `context_unit_pb2.ContextUnit` directly in production code.

Only two narrow exceptions are recognized:
1. Low-level serialization tests that verify protobuf compilation itself.
2. `ContextUnit.to_protobuf()` method itself (the implementation).

```python
# ❌ INCORRECT (Strictly Forbidden)
unit = context_unit_pb2.ContextUnit()
unit.payload.update({"key": "value"})

# ✅ CORRECT
from contextunity.core import ContextUnit, context_unit_pb2

unit = ContextUnit(
    payload={"key": "value"},
    provenance=["service:action"],  # Provenance is REQUIRED
)
# Convert to protobuf just before sending
pb = unit.to_protobuf(context_unit_pb2)
```

### Provenance Requirements
Every `ContextUnit` MUST have a `provenance` list. This is the "trace bullet" that tracks the unit's journey through the system.
- Format: `["service:layer:action"]` (e.g., `["router:dispatcher:search_tool"]`)
- Inheritance: When responding to a request, extend the parent's provenance if relevant.
- **Conformance**: `tests/test_contextunit_conformance.py` enforces provenance on ALL constructors.

## Golden Paths

### Adding a ContextUnit Field
1. Add field to `ContextUnit` Pydantic model in `sdk/context_unit.py`
2. Update `context_unit.proto` if it needs to be serialized over gRPC
3. Run `./compile_protos.sh`
4. Add tests to verify round-trip serialization

### Adding a gRPC Method
1. Update proto file (`protos/brain.proto`, etc.)
2. Run `./compile_protos.sh`
3. **Notify downstream services** — they must implement the new method

### Adding Config Option
1. Add to `SharedConfig` in `config.py`
2. Document in README
3. Add tests

## Exception Hierarchy (`contextcore.exceptions`)

**Single source of truth** for all ContextUnity exceptions.

### Key exports
```python
from contextunity.core.exceptions import (
    ContextUnityError,      # Base for ALL service errors
    SecurityError,          # Auth/token failures → PERMISSION_DENIED
    StorageError,           # DB errors → UNAVAILABLE
    ModelError,             # LLM failures → INTERNAL
    grpc_error_handler,     # Decorator for unary gRPC methods
    grpc_stream_error_handler,  # Decorator for streaming gRPC methods
    error_registry,         # Code → exception class mapping
    register_error,         # Decorator for custom errors
)
```

### Service pattern
Services define ONLY their base class (no re-exports):
```python
# In cu/brain/core/exceptions.py (entire file):
from contextunity.core.exceptions import ContextUnityError
class ContextbrainError(ContextUnityError): pass

# All shared exceptions import from contextunity.core directly:
from contextunity.core.exceptions import StorageError, grpc_error_handler
```

### gRPC handler usage
```python
from contextunity.core.exceptions import grpc_error_handler

class BrainService:
    @grpc_error_handler  # Auto-maps errors to gRPC status codes
    async def Search(self, request, context):
        ...
```

## Security Infrastructure

### SecurityGuard (`security/guard.py`)
- **Token validation** — always available via contextcore
- **Shield firewall** — auto-activates when `cu.shield` is installed
- **ServicePermissionInterceptor** (`security/interceptors.py`) — per-RPC permission map; each service constructs its own with `RPC_PERMISSION_MAP`. `get_security_interceptors()` is deprecated (returns empty list).

### Token Utilities (`token_utils.py`)
- `extract_token_from_grpc_metadata()` — incoming gRPC requests
- `create_grpc_metadata_with_token()` — forward to downstream
- `extract_token_from_http_request()` — Django/FastAPI
- `TokenMetadataInterceptor` — auto-attach token to outgoing gRPC

### Error Message Hygiene
- **NEVER** expose token permissions, scopes, or internal details in gRPC error messages
- Log details server-side with `logger.warning()`, send generic message to client

## Integrations
- Shared type library for **Router**, **Brain**, **Shield**, and **Zero**.
- **ContextRouter**: Type definitions, SecurityGuard, permissions.
- **ContextBrain**: Knowledge node schemas, gRPC stubs.
- **ContextShield**: Signing backends (Ed25519, KMS), policy conditions. `ShieldBlockedError → SecurityError`.
- **ContextZero**: Privacy pipeline gRPC stubs. `PIILeakageError → SecurityError`.

## Constraints
- **No business logic** - only types and contracts.
- **Backward compatibility** - strictly maintained.
- **Performance** - serialization must be extremely fast (<1ms).
- **Dependencies** - `grpcio`, `protobuf`, `pydantic` ONLY. No `pre-commit` or dev tools in runtime deps.
