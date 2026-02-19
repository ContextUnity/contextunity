# ADR-001: Token-Based Service Mesh Authentication

**Status:** Accepted  
**Date:** 2026-02-19  
**Participants:** ContextUnity team  

---

## Context

ContextUnity is a service mesh with 6+ services communicating via gRPC.
We needed an authentication mechanism that:

1. Works across all service-to-service boundaries
2. Supports fine-grained permission checking
3. Allows tenant isolation
4. Is lightweight (no external auth server dependency)
5. Supports gradual rollout without breaking production

---

## Decision

We chose **ContextToken** — a JSON-serialized, permission-carrying token
embedded in gRPC metadata — over alternatives like JWT, mTLS, or OAuth2.

### Why Not JWT?

| Factor | JWT | ContextToken |
|---|---|---|
| External dependency | Requires JWT library + key management | Self-contained, part of ContextCore |
| Token size | Large (header + payload + signature) | Compact (base64 JSON) |
| Verification | Crypto verification on every call | Permission check + optional signing |
| Custom claims | Must fit JWT standard | Arbitrary fields (permissions, tenants, metadata) |
| Debugging | Opaque base64 | Human-readable JSON |

JWT adds overhead we don't need. Our tokens are service-to-service (trusted network),
not user-facing. Token signing is handled by the `SigningBackend` abstraction:

- **`Ed25519Backend`** (`contextshield/signing/ed25519.py`) — asymmetric, zero-knowledge
  verification. Private key only on signing services, public key on verifiers.
- **`KmsBackend`** (`contextshield/signing/kms.py`) — Cloud KMS/HSM with kid-based
  key rotation.
- **`UnsignedBackend`** (`contextcore/signing.py`) — dev/demo mode fallback.

### Why Not mTLS Alone?

| Factor | mTLS | ContextToken |
|---|---|---|
| Granularity | Certificate = identity only | Token = identity + permissions + tenants |
| Certificate management | Complex (CA, rotation, revocation) | Simple (code-based token creation) |
| Per-request authorization | Not possible | Permission checked per RPC |
| Multi-tenant | Not supported | Built-in tenant scoping |
| Development setup | Requires local CA | No setup needed (security=off) |

mTLS provides transport-level authentication but cannot enforce per-RPC permissions
or tenant isolation. **We use mTLS as the transport layer AND ContextToken for
authorization** — both are implemented:

- `contextshield/tls.py` — `TLSConfig`, `create_secure_channel()`, `create_server_credentials()`
- Env: `GRPC_TLS_ENABLED`, `GRPC_TLS_CA_CERT`, `GRPC_TLS_CLIENT_CERT`, `GRPC_TLS_CLIENT_KEY`
- mTLS = mutual TLS when `client_cert_path + client_key_path` are set

### Why Not OAuth2 / OIDC?

| Factor | OAuth2 | ContextToken |
|---|---|---|
| Infrastructure | Requires auth server (Keycloak, Auth0) | No external dependency |
| Token exchange | Complex flow (client_credentials, refresh) | Direct token creation |
| Latency | Extra network hop for token validation | In-process validation |
| Customization | Limited by OAuth2 spec | Full control over format |

OAuth2 is designed for user → application flows, not service → service.
The complexity of running an auth server outweighs its benefits for our use case.

---

## Architecture

### Token Format

```python
ContextToken(
    token_id="router-brain-service",      # Who is this token for
    permissions=("brain:read", "trace:write"),  # What can they do
    allowed_tenants=("tenant-1",),        # Which tenants can they access
    expires_at=None,                      # Optional expiry
    user_id="router-service",             # Caller identity
    metadata={},                          # Arbitrary metadata
)
```

### Permission Model

- Format: `{domain}:{action}` (e.g. `brain:read`, `worker:execute`)
- Wildcards: `zero:*` expands to all zero operations
- Admin: `admin:all` grants everything
- Fail-closed: unmapped RPCs are denied

### Enforcement Modes

```bash
SECURITY_ENFORCEMENT=off      # Fully silent — no checks at all
SECURITY_ENFORCEMENT=warn     # Log denials but allow through (default)
SECURITY_ENFORCEMENT=enforce  # Production — deny on failure
```

### Interceptor Pattern

```
   Client                  Server
     │                       │
     │ gRPC call + token     │
     │ ─────────────────►    │
     │                  ┌────┴────┐
     │                  │Intercept│
     │                  │ or      │
     │                  ├─────────┤
     │                  │ Extract │
     │                  │ token   │
     │                  ├─────────┤
     │                  │ Check   │
     │                  │ perms   │
     │                  ├─────────┤
     │                  │ Allow / │
     │                  │ Deny    │
     │                  └────┬────┘
     │                       │
     │ Response / Error      │
     │ ◄─────────────────    │
```

---

## Consequences

### Positive

- **Zero external dependencies** — no auth server to deploy/maintain
- **Gradual rollout** — `off → warn → enforce` without code changes
- **CI guard** — `test_token_compliance.py` catches unauthenticated calls
- **Unified pattern** — same interceptor across all services
- **Debuggable** — tokens are readable JSON, easy to inspect

### Negative

- **Trust boundary** — tokens are only as secure as the transport
  - Mitigated by: mTLS in production (`contextshield/tls.py`), internal network isolation

### Implemented Safeguards

- **Instant revocation** — `RevocationStore` (`contextshield/revocation.py`):
  Redis-backed O(1) check via `revocation_id` field on ContextToken.
  Supports `revoke()`, `revoke_batch()`, auto-TTL expiry.
  Shield gRPC API: `RevokeToken` RPC.

- **Delegation chains** — `DelegationChain` (`contextshield/delegation.py`):
  Cryptographic attenuation — each hop can only **restrict** permissions,
  never expand. Chain: `AttenuationBlock[]` signed per-block.
  `ChainToken.effective_permissions` = intersection of all blocks.
  Provenance is tracked in ContextUnit — every SDK call appends to
  `unit.provenance` (e.g. `["sdk:brain_client:search",
  "contextmed:chat"]`), providing full data-journey audit.

### Risks

- Token format changes require coordinated deployment
  - Mitigated by: backward-compatible deserialization
- Wildcard permissions (`admin:all`) are too powerful
  - Mitigated by: minimal permissions per service token

---

## Related

- `docs/security/token-auth.md` — how to create and use tokens
- `docs/security/permissions.md` — permission tree reference
- `docs/security/service-tokens.md` — service token registry
- `tests/test_token_compliance.py` — CI compliance scanner
- `plans/token-enforcement-plan.md` — implementation plan
