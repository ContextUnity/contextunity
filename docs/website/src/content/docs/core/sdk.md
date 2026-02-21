---
title: Core SDK Reference
description: Python API reference for ContextCore's public modules.
---

## ContextUnit

The atomic unit of data exchange. See [ContextUnit Protocol](/concepts/contextunit/) for full specification.

```python
from contextcore import ContextUnit

unit = ContextUnit(
    payload={"key": "value"},
    provenance=["service:action"],
)

# Serialize to protobuf
proto = unit.to_protobuf(pb2_module)

# Deserialize from protobuf
unit = ContextUnit.from_protobuf(proto)

# JSON serialization
json_data = unit.model_dump()
```

## ContextToken & TokenBuilder

```python
from contextcore.tokens import ContextToken, TokenBuilder

# Build a token
token = TokenBuilder(
    allowed_tenants=["my_project"],
    permissions=("brain:read", "brain:write"),
).build()

# Serialize for transmission
serialized = token.serialize()

# Deserialize
token = ContextToken.deserialize(serialized)

# Check permissions
if token.can("brain:read"):
    # proceed
    ...
```

## SharedConfig

All configuration via Pydantic `BaseSettings` with `.env` support:

```python
from contextcore.config import SharedConfig

config = SharedConfig()

# Access validated settings
print(config.brain_host)
print(config.log_level)
```

:::note
Never use `os.environ.get()` directly. Always use `SharedConfig` to ensure validation and documentation.
:::

## Logging

```python
from contextcore.logging import get_context_unit_logger, safe_log_value

logger = get_context_unit_logger(__name__)

# Safe logging of sensitive values
logger.info("API Key: %s", safe_log_value(api_key))
```

The `safe_log_value()` helper automatically masks API keys, tokens, and passwords in log output.

## gRPC Utilities

```python
from contextcore.grpc_utils import create_channel_sync

# Create a gRPC channel with standard configuration
channel = create_channel_sync("localhost:50051")

# Use with service stubs
from contextcore import brain_pb2_grpc
stub = brain_pb2_grpc.BrainServiceStub(channel)
```

## Service Discovery

```python
from contextcore.discovery import ServiceDiscovery

discovery = ServiceDiscovery()

# Find a service by name
brain_address = discovery.resolve("brain")
router_address = discovery.resolve("router")
```

## Exception Types

```python
from contextcore.exceptions import (
    ContextUnitError,          # Base exception
    TokenValidationError,      # Invalid or expired token
    PermissionDeniedError,     # Missing required permission
    TenantIsolationError,      # Tenant boundary violation
)
```
