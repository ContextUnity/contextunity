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
src/contextcore/
├── sdk.py          # ContextUnit, BrainClient, WorkerClient
├── tokens.py       # ContextToken, TokenBuilder
├── config.py       # SharedConfig, LogLevel
├── logging.py      # setup_logging, get_context_unit_logger
├── exceptions.py   # ContextUnityError hierarchy + gRPC error handlers
├── interfaces.py   # IRead, IWrite abstract interfaces
├── security.py     # SecurityGuard, SecurityConfig
├── signing.py      # SigningBackend (HMAC, Ed25519, KMS)
├── permissions.py  # Permissions, ToolScope, ToolPolicy
├── token_utils.py  # serialize_token, parse_token_string
├── discovery.py    # Service discovery
└── *_pb2.py        # Generated gRPC stubs (DO NOT EDIT)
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
from contextcore import ContextUnit, context_unit_pb2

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

## Golden Paths

### Adding a ContextUnit Field
1. Add field to `ContextUnit` Pydantic model in `sdk.py`
2. Update `context_unit.proto` if it needs to be serialized over gRPC
3. Run `./compile_protos.sh`
4. Add tests to verify round-trip serialization

### Adding a gRPC Method
1. Update proto file (`protos/brain.proto`, etc.)
2. Run `./compile_protos.sh`
3. **Notify downstream services** — they must implement the new method

## Exception Hierarchy (`contextcore.exceptions`)

**Single source of truth** for all ContextUnity exceptions.

### Key exports
```python
from contextcore.exceptions import (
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
# In contextbrain/core/exceptions.py (entire file):
from contextcore.exceptions import ContextUnityError
class ContextbrainError(ContextUnityError): pass

# All shared exceptions import from contextcore directly:
from contextcore.exceptions import StorageError, grpc_error_handler
```

### gRPC handler usage
```python
from contextcore.exceptions import grpc_error_handler

class BrainService:
    @grpc_error_handler  # Auto-maps errors to gRPC status codes
    async def Search(self, request, context):
        ...
```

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
