---
title: Dispatcher & Security
description: gRPC service, token validation, and secure request dispatch.
---

The Dispatcher is ContextRouter's gRPC service layer — it receives incoming requests, validates tokens, and routes them to the appropriate LangGraph agent.

## gRPC Service

```protobuf
service RouterService {
    rpc Route(ContextUnit) returns (ContextUnit);
    rpc StreamRoute(ContextUnit) returns (stream ContextUnit);
    rpc ToolExecutorStream(stream ToolMessage) returns (stream ToolMessage);
}
```

### Route
Synchronous request → response. Dispatches to the appropriate graph and returns the final result.

### StreamRoute
Server-side streaming. Returns intermediate reasoning steps as they happen — ideal for UIs showing progress.

### ToolExecutorStream
Bi-directional streaming for external tool execution. External projects connect to Router via persistent bidi-streams, allowing the agent to invoke tools on the client side (e.g., SQL queries on a local database) without exposing credentials.

## Security Flow

```mermaid
sequenceDiagram
    participant Client
    participant Interceptor as TokenValidationInterceptor
    participant Shield as ContextShield (optional)
    participant Dispatcher as DispatcherService
    participant Agent as LangGraph Agent

    Client->>Interceptor: gRPC call + Bearer token
    Interceptor->>Interceptor: Verify signature (Ed25519)
    Interceptor->>Interceptor: Check expiration
    
    opt Shield enabled
        Interceptor->>Shield: ValidateToken RPC
        Shield-->>Interceptor: Validation result
    end
    
    Interceptor->>Dispatcher: Validated request
    Dispatcher->>Agent: Execute graph
    Agent-->>Dispatcher: Result
    Dispatcher-->>Client: ContextUnit response
```

## Token Validation

Every gRPC call passes through the `TokenValidationInterceptor`:

1. Extract `authorization` header from metadata
2. Verify Ed25519 signature (or delegate to ContextShield)
3. Check token expiration
4. Validate tenant scoping
5. Inject validated token into the request context

```python
# Token is available in service handlers via context
token = context.auth_token
tenant_id = token.allowed_tenants[0]
```

## Shield Client Integration

When ContextShield is configured, Router delegates security checks:

```python
from contextrouter.service.shield_client import ShieldClient

shield = ShieldClient(host="localhost:50054")

# Validate before processing
result = await shield.validate_token(token)
if not result.valid:
    raise PermissionDeniedError(result.reason)

# Scan input for prompt injection
scan_result = await shield.scan(user_input)
if scan_result.blocked:
    raise SecurityError(f"Blocked: {scan_result.reason}")
```
