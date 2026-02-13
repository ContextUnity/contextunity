# Dispatcher Agent gRPC API

The Dispatcher Agent is available via gRPC API using the ContextUnit protocol and SecurityScopes for access control.

## Features

- **ContextUnit Protocol**: All requests and responses use ContextUnit
- **SecurityScopes**: Capability-based access control
- **Provenance Tracking**: Automatic request source tracking
- **Error Handling**: Structured errors via ContextUnit

## Starting the Server

```bash
# Start gRPC server
mise run grpc

# Or with custom port
ROUTER_PORT=50050 mise run grpc

# Or directly
python -m contextrouter.service
```

## Methods

### ExecuteDispatcher

Non-streaming dispatcher agent execution.

**Request:**
```python
from contextcore import ContextUnit, SecurityScopes

unit = ContextUnit(
    payload={
        "tenant_id": "my_tenant",
        "messages": [
            {"role": "user", "content": "What tools are available?"}
        ],
        "session_id": "session_123",
        "platform": "grpc",
        "max_iterations": 10,
    },
    security=SecurityScopes(
        read=["dispatcher:execute"],  # Required scope
    ),
)
```

**Response:**
```python
{
    "messages": [
        {"role": "assistant", "content": "..."}
    ],
    "session_id": "session_123",
    "metadata": {
        "iteration": 1,
        "platform": "grpc",
        ...
    }
}
```

### StreamDispatcher

Streaming dispatcher agent execution.

**Request:** (same as ExecuteDispatcher)

**Response:** Stream ContextUnit events:
```python
{
    "event_type": "agent_start|tool_call|agent_end|error",
    "data": {...},
    "timestamp": "..."
}
```

## Security Scopes

### Required Scopes

- `dispatcher:execute` - allows dispatcher agent execution

### Example Without Permission

```python
unit = ContextUnit(
    payload={...},
    security=SecurityScopes(
        read=["other:scope"],  # Missing dispatcher:execute
    ),
)

# Will raise PermissionError
response = await stub.ExecuteDispatcher(unit.to_protobuf())
```

## Usage Example

```python
import asyncio
import grpc
from contextcore import ContextUnit, SecurityScopes, router_pb2_grpc

async def main():
    channel = grpc.aio.insecure_channel("localhost:50050")
    stub = router_pb2_grpc.RouterServiceStub(channel)
    
    unit = ContextUnit(
        payload={
            "tenant_id": "example",
            "messages": [
                {"role": "user", "content": "Hello, dispatcher!"}
            ],
        },
        security=SecurityScopes(read=["dispatcher:execute"]),
    )
    
    # Execute
    response_pb = await stub.ExecuteDispatcher(unit.to_protobuf())
    response = ContextUnit.from_protobuf(response_pb)
    print(response.payload)
    
    # Stream
    async for event_pb in stub.StreamDispatcher(unit.to_protobuf()):
        event = ContextUnit.from_protobuf(event_pb)
        print(event.payload)
    
    await channel.close()

asyncio.run(main())
```

## Payload Structures

### ExecuteDispatcherPayload

```python
{
    "tenant_id": str,              # Required
    "messages": [                  # Required
        {"role": str, "content": str}
    ],
    "session_id": str,             # Optional (default: "default")
    "platform": str,               # Optional (default: "grpc")
    "max_iterations": int,         # Optional (default: 10, max: 50)
    "metadata": dict,              # Optional
}
```

### DispatcherResponsePayload

```python
{
    "messages": [                  # Response messages
        {"role": str, "content": str}
    ],
    "session_id": str,             # Session ID
    "metadata": {                  # Execution metadata
        "iteration": int,
        "platform": str,
        "tools_used": [...],
        ...
    }
}
```

## Error Handling

All errors are returned as ContextUnit with an `error` field:

```python
{
    "error": str,                  # Error description
    "error_type": str,             # "validation" | "permission_denied" | "internal"
}
```

gRPC status codes:
- `INVALID_ARGUMENT` - invalid payload
- `PERMISSION_DENIED` - missing required scope
- `INTERNAL` - internal server error

## Provenance Tracking

Each request automatically adds to the provenance chain:
- `router:dispatcher:execute` - for ExecuteDispatcher
- `router:dispatcher:stream` - for StreamDispatcher
- `router:dispatcher:error` - on errors

## Integration with ContextUnity

The Dispatcher Agent integrates with other services via ContextUnit:

- **ContextBrain**: Uses Brain for search and memory
- **ContextWorker**: Can trigger workflows via WorkerService
- **ContextCommerce**: Access to product tools via commerce modules

All integrations use ContextUnit for data transfer and SecurityScopes for access control.
