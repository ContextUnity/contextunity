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
