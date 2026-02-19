# Token Authentication

ContextUnity uses **ContextToken**-based authentication for all service-to-service
gRPC communication. Every gRPC call must include a valid token.

---

## How Tokens Work

A `ContextToken` is a lightweight JSON-based credential that carries:

| Field | Type | Description |
|---|---|---|
| `token_id` | `str` | Unique identifier (e.g. `router-brain-service`) |
| `permissions` | `tuple[str, ...]` | Granted permissions (e.g. `("brain:read", "trace:write")`) |
| `allowed_tenants` | `tuple[str, ...]` | Tenant IDs this token can access (empty = admin) |
| `expires_at` | `float | None` | Unix timestamp expiry (None = no expiry) |
| `user_id` | `str` | Identity of the caller |
| `metadata` | `dict` | Arbitrary key-value metadata |

### Token Flow

```
1. Client creates ContextToken with required permissions
2. Token is serialized → base64 JSON string
3. Serialized token is attached to gRPC metadata (key: "x-context-token-bin")
4. Server interceptor deserializes and validates token
5. If valid → request proceeds; if not → UNAUTHENTICATED / PERMISSION_DENIED
```

---

## Creating Tokens

### Service-Level Tokens

Each service creates a singleton service token via a `brain_token.py` module:

```python
# <service>/core/brain_token.py
from functools import lru_cache
from contextcore import BrainClient, ContextToken

@lru_cache(maxsize=1)
def get_brain_service_token() -> ContextToken:
    return ContextToken(
        token_id="<service>-brain-service",
        permissions=(
            "brain:read",
            "brain:write",
            "trace:write",
        ),
    )
```

### Using Tokens with BrainClient

```python
from contextcore import BrainClient
from myservice.core.brain_token import get_brain_service_token

client = BrainClient(
    host="brain.host:50051",
    token=get_brain_service_token(),
)
```

### Using Tokens with Raw gRPC

```python
from contextcore.token_utils import create_grpc_metadata_with_token

metadata = create_grpc_metadata_with_token(token)
response = stub.SomeMethod(request, metadata=metadata)
```

---

## Sending Tokens

### SDK Clients (BrainClient, WorkerClient)

Pass `token=` in the constructor:

```python
client = BrainClient(host="...", token=my_token)
```

The SDK automatically attaches the token to every gRPC call.

### Direct gRPC Calls

Use `create_grpc_metadata_with_token`:

```python
from contextcore.token_utils import create_grpc_metadata_with_token

metadata = create_grpc_metadata_with_token(token)
stub.ExecuteAgent(request, metadata=metadata)
```

### Auto-Attach Interceptor

For channels that need token on every call:

```python
from contextcore.token_utils import TokenMetadataInterceptor

interceptor = TokenMetadataInterceptor(token)
channel = grpc.intercept_channel(channel, interceptor)
```

---

## Server-Side Validation

### ServicePermissionInterceptor

Every gRPC server uses a `ServicePermissionInterceptor` that:

1. Extracts the token from gRPC metadata
2. Deserializes the `ContextToken`
3. Checks if the token has the required permission for the called RPC
4. Enforces based on `EnforcementMode`:

| Mode | Behavior |
|---|---|
| `off` | No checks, only caller-identity logging |
| `warn` | Check permissions, log denials, but allow through |
| `enforce` | Check permissions, deny on failure |

### Configuration

Set via environment variable:

```bash
SECURITY_ENFORCEMENT=off      # Fully silent (bypass all checks)
SECURITY_ENFORCEMENT=warn     # Staging / gradual rollout (default)
SECURITY_ENFORCEMENT=enforce  # Production (deny on failure)
```

### Per-Service Interceptor Setup

Each service has a thin wrapper:

```python
# contextworker/interceptors.py
class WorkerPermissionInterceptor(ServicePermissionInterceptor):
    def __init__(self, *, enforcement=None):
        super().__init__(
            RPC_PERMISSION_MAP,
            service_name="Worker",
            enforcement=enforcement,
        )
```

### RPC Permission Maps

Each service defines an RPC → permission mapping:

```python
RPC_PERMISSION_MAP = {
    "StartWorkflow": "worker:execute",
    "GetTaskStatus": "worker:read",
    "ExecuteCode": "worker:execute",
}
```

**Unmapped RPCs are automatically denied** (fail-closed security).

---

## Error Codes

| Scenario | gRPC Status |
|---|---|
| No token present | `UNAUTHENTICATED` |
| Token present, wrong permission | `PERMISSION_DENIED` |
| Unmapped RPC method | `PERMISSION_DENIED` |
| Health check / reflection | Always allowed (skipped) |

---

## CI Guard: Token Compliance

The `tests/test_token_compliance.py` scanner automatically verifies:

1. Every `BrainClient()` call includes `token=`
2. Every `WorkerClient()` call includes `token=`
3. No raw `grpc.insecure_channel()` usage
4. All gRPC services have interceptors
5. All interceptors use `EnforcementMode` (not deprecated `security_enabled`)
6. All Brain-calling services have `brain_token.py`
7. All RPC permission maps cover known RPCs

This runs in CI and fails PRs that introduce unauthenticated calls.
