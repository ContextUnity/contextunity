---
title: "Admin Auth & Service Tokens"
description: "How ContextView securely authenticates natively with the Router and Brain architectures without exposing human credentials."
---

Historically, Django-based applications like **ContextView** (the administrator dashboard) communicated externally without explicit verification mechanisms. This posed a security gap where internal gRPC API calls from the dashboard appeared "anonymous" to the ContextRouter and ContextBrain.

ContextUnity closes this gap utilizing **Service Tokens** and **mTLS**.

## 1. The ContextView Service Token

To communicate with the backend, ContextView utilizes an implicitly minted service-level `ContextToken` (`view-admin-service`).

This is natively defined in `contextunity/api/admin_token.py`:

```python
@lru_cache(maxsize=1)
def get_view_admin_token() -> ContextToken:
    return ContextToken(
        token_id="view-admin-service",
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.TRACE_READ,
            Permissions.ADMIN_READ,
        ),
    )
```

Instead of sending human administrative credentials directly over the wire, ContextView utilizes this token during all API handshakes with internal Microservices array (especially ContextRouter and ContextBrain).

### Security Model Scope

Following the Three-Layer Security paradigm, the `AdminClient` token holds unique scopes:

- **Layer A (Tenant Scope)**: The View token is intentionally unbounded by a specific `tenant_id` allowing global cross-tenant visibility (administrative mode).
- **Layer B (Permissions)**: The token rigidly binds to `read` variants (`brain:read`, `trace:read`, `admin:read`). It cannot perform destructive system-wide updates unilaterally without invoking distinct operations.
- **Layer C (Tool Security)**: Irrelevant, as ContextView acts as a Brain Consumer, not a LangGraph LLM Execution Agent.

## 2. Integration with External Libraries
This ContextToken is automatically converted into verified gRPC Metadata inside `AdminClient._metadata()` headers for every individual gRPC Call (25+ administrative calls mapped across ContextUnity). ContextBrain parses these headers instantaneously and processes requests dynamically based on the associated Admin Session permissions validation.
