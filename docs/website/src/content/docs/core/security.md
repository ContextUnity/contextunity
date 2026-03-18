---
title: Security Integration
description: ContextUnity Security Model, Token Validation, Dual-Model Signing (HMAC vs Shield), and Service Discovery.
---

## Dual-Model Security Architecture

ContextUnity enforces a strict **"Token as Single Point of Truth (SPOT)"** security model. Unlike legacy systems with a shared "God Key" (`SIGNING_SHARED_SECRET`), ContextUnity uses **Per-Project Signing & Token Isolation**.

There are two operation modes, automatically detected at startup:

### 1. Open Source Mode (HMAC Keystream)
Used when deploying independent projects without the centralized Enterprise Shield.
- **Config:** `CU_PROJECT_SECRET` (unique per project).
- **Backend:** `HmacBackend` (stdlib HMAC-SHA256).
- **Flow:** The project's ContextUnity SDK hashes its manifest against `CU_PROJECT_SECRET` to mint an ephemeral registration token. The Router verifies this using its own `CU_PROJECT_SECRET` mapping from Redis. 

### 2. Enterprise Mode (Shield Session Tokens)
Used in large, multi-tenant deployments managed by ContextShield.
- **Config:** `CONTEXTSHIELD_GRPC_URL` is set.
- **Backend:** `SessionTokenBackend` (Ed25519).
- **Flow:** Projects still authenticate to Shield using their `CU_PROJECT_SECRET`. Shield verifies this secret and returns a **short-lived Session Token** signed with Shield's private Ed25519 node key. All services (Brain, Router, Worker) verify the token instantly using Shield's public key, without database lookups. Permissions are strictly controlled by the Shield Policy Engine, not self-declared by the project.

There is no `UnsignedBackend` or `SECURITY_ENFORCEMENT` toggle. **Security is always enforced.**

## Token Handling & Interceptors

gRPC interceptors for automatic token handling protect all boundaries:

```python
from contextcore import (
    ServicePermissionInterceptor,   # Server-side: checks per-RPC permissions
    BrainPermissionInterceptor,     # Server-side: restricts Brain access
    TokenMetadataInterceptor,       # Client-side: injects token into metadata
    get_security_interceptors,      # Factory: creates appropriate interceptors
)

# Server-side setup (Auto-applies Shield Ed25519 or HMAC verification)
interceptors = get_security_interceptors(config)
server = grpc.aio.server(interceptors=interceptors)

# Client-side: auto-inject token into every call
interceptor = TokenMetadataInterceptor(token)
channel = grpc.aio.insecure_channel("brain:50051", interceptors=[interceptor])
```

## Cryptographic Signing Backends

The `ContextToken` uses cryptographic backends to prove its identity and access rights.

```python
from contextcore import (
    SigningBackend,    # Protocol (abstract interface)
    HmacBackend,       # Open Source: basic symmetric HMAC-SHA256
    SessionTokenBackend, # Enterprise: Ed25519 signed by Shield
    get_signing_backend,
    set_signing_backend,
)

# Get backend based on auto-detected environment (Singleton)
backend = get_signing_backend()

# Verify
payload = backend.verify(token_str)  # Returns ContextToken mapping or None
```

| Backend | Package | Mode | Config Trigger |
|---------|---------|----------|----------------|
| `HmacBackend` | `contextcore` | Open Source | Default (Fallback) |
| `SessionTokenBackend` | `contextcore` | Enterprise | `CONTEXTSHIELD_GRPC_URL` |

## Redis Integrity Protection (Encrypt-then-MAC)

ContextUnity uses Redis to store project secrets (HMAC) and public keys (Ed25519) so the Router can verify incoming project registrations. Because Redis might be hosted externally, we never store these secrets in plaintext.

Required Configuration for production services:
```bash
REDIS_SECRET_KEY=yoursecret32bytes...
```

If `REDIS_SECRET_KEY` is present, the Router automatically uses **Encrypt-then-MAC** (AES-GCM + HMAC derivation) to encrypt `CU_PROJECT_SECRET` strings before saving them to Redis, ensuring no extraction is possible even if Redis is compromised. For local development, set `REDIS_SECRET_KEY=false`.

## Migrating from Open-Source (HMAC) to Enterprise (Shield)

To upgrade a project to the ContextShield zero-trust architecture:

1. Deploy the ContextShield service and point `CONTEXTSHIELD_GRPC_URL` in the Router/Brain/Worker templates to it.
2. Bind the existing project's HMAC secret to Shield using the CLI:
   ```bash
   # Run inside the shield container:
   contextshield-cli keygen <project_id> --secret <existing_hmac_secret>
   ```
3. Set `CONTEXTSHIELD_GRPC_URL` in the project's own `.env`.
   
As soon as the SDK detects `CONTEXTSHIELD_GRPC_URL`, it will automatically switch to the `SessionTokenBackend` handshake flow.

## Service Discovery & Project Registry

To prevent tenant spoofing ("Tenant B claiming to be Project A's owner"), ContextUnity uses a centralized Redis registry.

1. **Service Verification (Anti-Spoofing)**: Enforces that the incoming `ContextToken.tenant_id` legally owns the `project_id`.
2. **Service Discovery**: Allows gRPC nodes to find each other dynamically without hardcoded IPs.

For the full implementation guide, fallback mechanisms, and Redis configuration, see [Project Registry & Discovery](./discovery/).

## gRPC TLS

```python
from contextcore.grpc_utils import create_channel_sync, create_channel

# TLS is automatically enabled if GRPC_TLS_ENABLED=true or the URL starts with grpcs://
channel = create_channel_sync("brain.local:50051")
```
