---
title: ContextToken Security
description: Capability-based authorization tokens for zero-trust inter-service communication.
---

**ContextToken** is the authorization mechanism for the entire ContextUnity ecosystem. It implements a **capability-based** security model where each token carries specific permissions, tenant scoping, and cryptographic signatures.

## Token Structure

```mermaid
graph TB
    subgraph "ContextToken"
        ID["token_id (UUID)"]
        Tenant["allowed_tenants: [tenant_a, tenant_b]"]
        Perms["permissions: (brain:read, brain:write, router:dispatch)"]
        Sig["signature: Ed25519 / KMS"]
        Exp["expires_at: timestamp"]
    end
    
    subgraph "Validation Flow"
        V1["1. Verify signature"]
        V2["2. Check expiration"]
        V3["3. Match tenant_id"]
        V4["4. Check permissions"]
    end
    
    ID --> V1
    Sig --> V1
    Exp --> V2
    Tenant --> V3
    Perms --> V4
```

## Creating Tokens

```python
from contextcore.tokens import ContextToken, TokenBuilder

# Build a token with specific capabilities
token = TokenBuilder(
    allowed_tenants=["my_project"],
    permissions=("brain:read", "brain:write", "router:dispatch"),
).build()

# Token is now signed and ready for use
print(token.token_id)        # UUID
print(token.allowed_tenants)  # ["my_project"]
print(token.permissions)      # ("brain:read", "brain:write", "router:dispatch")
```

## Permission Model

Permissions follow the `service:action` or `service:domain:action` format:

| Permission | Description |
|-----------|-------------|
| `brain:read` | Query knowledge, memory, taxonomy |
| `brain:write` | Upsert knowledge, add episodes |
| `router:dispatch` | Send requests to Router dispatcher |
| `commerce:read` | Read product catalog |
| `commerce:write` | Modify product data |
| `worker:trigger` | Trigger Temporal workflows |
| `admin:*` | Full administrative access |

## Three-Layer Security Model

ContextUnity enforces security at three independent layers:

```mermaid
graph TD
    Request["Incoming gRPC Request"]
    
    L1["Layer 1: Token Validation Interceptor<br/>Signature verification (Ed25519)"]
    L2["Layer 2: Permission Interceptor<br/>Service-specific permission checks"]
    L3["Layer 3: Database RLS<br/>PostgreSQL Row-Level Security"]
    
    Request --> L1
    L1 -->|Valid signature| L2
    L1 -->|Invalid| Reject1["❌ UNAUTHENTICATED"]
    L2 -->|Has permission| L3
    L2 -->|Missing permission| Reject2["❌ PERMISSION_DENIED"]
    L3 -->|Tenant match| Success["✅ Data returned"]
    L3 -->|No match| Empty["⚠️ Empty result set"]
```

### Layer 1 — Token Validation Interceptor
Every gRPC call must include a valid token in metadata. The interceptor:
- Extracts the token from gRPC metadata
- Verifies the cryptographic signature (Ed25519 or KMS)
- Checks token expiration
- Rejects unsigned/expired/malformed tokens immediately

### Layer 2 — Permission Interceptor
Each service defines required permissions per RPC method:
- ContextBrain requires `brain:read` for `QueryMemory`, `brain:write` for `Upsert`
- ContextRouter requires `router:dispatch` for `Route`
- The interceptor validates `token.permissions` contains the required scope

### Layer 3 — Database Row-Level Security
PostgreSQL RLS ensures data isolation even if application logic is bypassed:

```sql
-- Every query is scoped by tenant
SET LOCAL app.current_tenant = '{tenant_id}';

-- RLS policy on all tenant tables
CREATE POLICY tenant_isolation ON knowledge
    USING (tenant_id = current_setting('app.current_tenant', true));
```

## Token in gRPC Calls

Tokens are transmitted via gRPC metadata:

```python
from contextcore import ContextToken, create_channel_sync

# Create token
token = ContextToken(
    allowed_tenants=["my_project"],
    permissions=("brain:read",),
)

# Attach to gRPC call
metadata = [("authorization", f"Bearer {token.serialize()}")]
response = stub.QueryMemory(request, metadata=metadata)
```

## Signing Backends

| Backend | Use Case | Key Storage |
|---------|----------|-------------|
| **Ed25519** | Development, self-hosted | Local file / env var |
| **Unsigned** | Testing only | N/A |
| **Cloud KMS** | Production (via ContextShield) | Google Cloud KMS, AWS KMS, HSM |

:::caution
The `UnsignedBackend` should **never** be used in production. It accepts any token without verification.
:::

## Multi-Tenant Isolation

Tokens enforce tenant boundaries:

```python
# Token scoped to specific tenants
token = TokenBuilder(
    allowed_tenants=["project_alpha", "project_beta"],
    permissions=("brain:read",),
).build()

# This call will succeed (tenant matches)
response = stub.QueryMemory(QueryMemoryRequest(
    tenant_id="project_alpha",
    query="...",
))

# This call will fail (tenant not in allowed_tenants)
response = stub.QueryMemory(QueryMemoryRequest(
    tenant_id="project_gamma",  # ❌ Not allowed
    query="...",
))
```
