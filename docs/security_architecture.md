# ContextUnity Security Architecture

> Unified security, signing, and secrets management strategy.

## Overview

ContextUnity uses a **capability-based access control** model via the **ContextUnit Protocol** (ContextToken + ContextUnit). Security is split between three packages:

| Layer | Package | Visibility | Purpose |
|-------|---------|------------|---------|
| **Protocol** | `contextcore` | Public (MIT) | Token types, signing interfaces, UnsignedBackend |
| **Privacy** | `contextzero` | Private | PII masking, anonymization, mapping store |
| **Enforcement** | `contextshield` | Private (Pro) | Ed25519, KMS, DelegationChain, PolicyEngine, Revocation, AI Firewall |

---

## Token Lifecycle

```
 ┌────────────────────────────────────────────────────────────────────┐
 │                     TOKEN LIFECYCLE                                │
 │                                                                    │
 │  1. MINT ──► 2. SIGN ──► 3. ATTENUATE ──► 4. VERIFY ──► 5. REVOKE│
 │  (Router)   (Ed25519)   (DelegationChain) (any service) (instant) │
 └────────────────────────────────────────────────────────────────────┘
```

### 1. Token Minting

```python
from contextcore.tokens import TokenBuilder

builder = TokenBuilder(enabled=True)
token = builder.mint_root(
    user_ctx={"user_id": "u-001"},
    permissions=["brain:read", "brain:write", "commerce:read"],
    ttl_s=3600,
    allowed_tenants=["traverse"],
)
# token.revocation_id = "rev-XYZ789"  # Auto-generated
```

#### Agent-Aware Minting (Router)

When an `agent_id` is known, Router intersects the agent's max permissions (from ContextView) with default permissions:

```python
from contextrouter.core.agent_config_cache import get_agent_config_cache, intersect_permissions

cache = get_agent_config_cache()
profile = await cache.get_agent_permissions("rag-agent", default_permissions=defaults)
effective = intersect_permissions(agent_max=profile.permissions, request_permissions=defaults)
# effective = only permissions present in BOTH sets
token = builder.mint_root(user_ctx=ctx, permissions=effective, ttl_s=300)
```

This ensures no agent can exceed its configured permission ceiling, even if default permissions are broader.

### 2. Signing (contextshield)

```python
from contextshield.signing.ed25519 import Ed25519Backend
from contextcore.token_utils import serialize_token

backend = Ed25519Backend(private_key_path="keys/signing.key")
signed_str = serialize_token(token, backend=backend)
# "ed25519-001.eyJ0b2tlbl9pZ...==.SIG=="
```

### 3. Delegation Chain

Cryptographic attenuation trail — each hop adds a signed restriction block:

```python
from contextshield.delegation import DelegationChain

chain = DelegationChain(signer=backend)

# Router mints root
root = chain.mint_root(
    permissions=["dispatcher:execute", "brain:read", "brain:write"],
    allowed_tenants=["traverse"],
    ttl=3600,
)

# Dispatcher attenuates for Brain
brain_token = chain.attenuate(root, permissions=["brain:read", "brain:write"], ttl=300)

# Brain attenuates for Worker
worker_token = chain.attenuate(brain_token, permissions=["brain:read"], ttl=60)

# Worker verifies entire chain
assert chain.verify(worker_token, verifier=Ed25519Backend(public_key_path="keys/signing.pub"))
```

**Properties:**
- Each block can ONLY restrict (never expand) the previous block
- Signatures are chained — removing or reordering blocks invalidates the chain
- No private key needed to verify — only the public key
- Full audit trail: who delegated what, to whom, when

### 4. Verification

```python
from contextcore.token_utils import parse_token_string

verifier = Ed25519Backend(public_key_path="keys/signing.pub")
token = parse_token_string(signed_str, backend=verifier)
# Returns ContextToken or None
```

### 5. Instant Revocation

```python
from contextshield.revocation import RevocationStore

store = RevocationStore(redis_url="redis://localhost:6379/0")

# Revoke a compromised token
await store.revoke(token.revocation_id, ttl=3600, reason="security incident")

# Check on every request (O(1) Redis GET)
if await store.is_revoked(token.revocation_id):
    raise PermissionError("Token revoked")

# Batch revoke (e.g., all tokens for a compromised user)
await store.revoke_batch(["rev-001", "rev-002", "rev-003"], ttl=3600)
```

---

## Policy Engine

Declarative authorization rules with full audit trails:

```python
from contextshield.policy import PolicyEngine, Policy
from contextshield.policy import PermissionCondition, TenantCondition, OperationCondition, TimeCondition

engine = PolicyEngine([
    # Editors can write to their own tenant only
    Policy(name="editor-write-own-tenant", effect="allow",
           conditions=(PermissionCondition("data:write"),
                       TenantCondition("context.tenant_id"))),

    # Deny production writes after hours
    Policy(name="deny-prod-writes-after-hours", effect="deny",
           conditions=(OperationCondition("write"),
                       TenantCondition("production"),
                       TimeCondition(after_hour=18, before_hour=9))),

    # Admin can do everything
    Policy(name="admin-allow-all", effect="allow",
           conditions=(PermissionCondition("admin:*"),)),
])

result = engine.evaluate(token, context={
    "resource": "/api/v2/products",
    "operation": "write",
    "tenant_id": "traverse",
})
# result.allowed = True
# result.matched_policy = "editor-write-own-tenant"
# result.evaluation_ms = 0.02
```

**Condition Types:**

| Condition | Description |
|-----------|-------------|
| `PermissionCondition` | Token has permission (supports wildcards: `admin:*`) |
| `TenantCondition` | Token can access tenant (supports context refs: `context.tenant_id`) |
| `OperationCondition` | Request operation matches (read, write, etc.) |
| `TimeCondition` | Current time within window (wraps midnight) |
| `ContextCondition` | Custom context field equals/in_list check |

**Evaluation Rules:**
- Policies evaluated in priority order (higher first), then insertion order
- First matching policy wins
- Default: **DENY** (secure by default)
- `deny` always overrides `allow` at same priority

---

## AI Firewall

Multi-layered prompt security with <1ms latency (Python), planned Rust/PyO3 acceleration:

```python
from contextshield.firewall import Shield, PIIValidator, RAGContextValidator

# Basic firewall check
shield = Shield()
result = shield.check(user_input="...", context="...")

# PII detection (pattern-based + optional Presidio ML)
pii = PIIValidator(strategy="pattern")
pii_result = pii.check("Phone: +380501234567")

# RAG context validation (poisoning detection)
rag = RAGContextValidator()
safe_chunks, flagged = rag.filter_chunks(retrieved_chunks)
```

### Router Middleware

Orchestrates all security checks in a single async call:

```python
from contextshield.middleware import ShieldMiddleware, MiddlewareConfig

middleware = ShieldMiddleware(config=MiddlewareConfig())
result = await middleware.pre_llm_guard(
    user_input="...",
    rag_chunks=[{"text": "...", "source": "doc-1"}],
)
```

---

## Audit Trail

Structured JSON-lines security event logging:

```python
from contextshield.audit import AuditTrail

trail = AuditTrail(log_path="audit/shield.jsonl")

trail.log_shield_check(allowed=True, request_id="req-001", latency_ms=0.3)
trail.log_token_operation("mint", token_id="tok-xyz", actor="admin")
trail.log_policy_decision(effect="deny", policy_name="admin-only")
```

**Event Types:** `shield.check`, `shield.block`, `token.mint`, `token.verify`, `token.revoke`, `policy.allow`, `policy.deny`

---

## Compliance Checker

Automated security posture validation:

```python
from contextshield.compliance import ComplianceChecker

checker = ComplianceChecker(standards=["soc2", "gdpr", "hipaa", "pci_dss"])
report = checker.check()
print(report.summary())
# Compliance Report (✅ PASSED)
# Standards: soc2, gdpr, hipaa, pci_dss
# Score: 80% (8/10 checks passed)
# Critical: 0, Warnings: 2
```

---

## Signing Backends

### Ed25519 (Production Default)

Asymmetric signing — private key stays on Router, public key distributed:

```
Router (SIGNER)             Brain / Worker / Commerce (VERIFIER)
┌───────────────┐           ┌──────────────────────────────┐
│ signing.key   │ ──sign──► │ signing.pub (can only verify)│
│ (NEVER leaves │           │ Zero-knowledge: compromise   │
│  Router)      │           │ doesn't allow forging tokens │
└───────────────┘           └──────────────────────────────┘
```

### Cloud KMS (Enterprise / HIPAA)

```python
from contextshield.signing.kms import KmsBackend
backend = KmsBackend(
    key_resource="projects/my-project/locations/global/keyRings/contextunity/cryptoKeys/signing"
)
```

### UnsignedBackend (Development)

Default when `SECURITY_ENABLED=false`. Tokens are not signed.

---

## gRPC TLS

```python
from contextshield.tls import create_secure_channel, TLSConfig

# Client — auto-detects TLS config from env
channel = create_secure_channel("brain:50051")

# Server — TLS + optional mTLS
from contextshield.tls import create_server_credentials
creds = create_server_credentials(
    cert_path="/certs/server.pem",
    key_path="/certs/server.key",
    require_client_cert=True,
)
```

---

## Key Management

### Generation (contextctl CLI)

```bash
python -m contextshield keygen --out keys/ --kid key-001
python -m contextshield rotate --out keys/ --old-kid key-001 --new-kid key-002
```

### Rotation

1. Generate new keypair with new kid (e.g., `ed25519-002`)
2. Add new kid to `SIGNING_ALLOWED_KIDS=ed25519-001,ed25519-002`
3. Deploy public key to all verifiers
4. Switch signer to new kid: `SIGNING_KEY_ID=ed25519-002`
5. After all tokens signed with old kid expire, remove old kid from allowlist

### Storage

| Environment | Private Key | Public Key |
|-------------|-------------|------------|
| Development | Local file | Local file |
| Staging | Google Secret Manager | ConfigMap |
| Production | Google Secret Manager | ConfigMap |

---

## Architecture Summary

```
contextcore (PUBLIC)                 contextzero (PRIVATE)          contextshield (PRIVATE Pro)
────────────────────────────         ────────────────────────       ────────────────────────────
SigningBackend Protocol              PIIMasker (tokenize/mask)      Ed25519Backend (signing)
UnsignedBackend (dev mode)           PIIUnmasker (restore)          KmsBackend (Cloud KMS)
ContextToken + TokenBuilder          MappingStore (encrypted)       DelegationChain (attenuation)
token_utils (serialize/parse)        FernetBackend (AES)            PolicyEngine (authorization)
SharedSecurityConfig                                                RevocationStore (Redis)
                                                                    AI Firewall (Shield)
                                                                    PIIValidator (detect/block)
                                                                    RAGContextValidator
                                                                    ShieldMiddleware
                                                                    AuditTrail
                                                                    ComplianceChecker
                                                                    contextctl CLI
```

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SECURITY_ENABLED` | `false` | Master switch for security enforcement |
| `SECURITY_SIGNING_BACKEND` | `ed25519` | Backend: `ed25519` or `kms` |
| `SHIELD_SIGNING_KEY_ID` | `ed25519-001` | Active key identifier |
| `SHIELD_PRIVATE_KEY_PATH` | — | Path to Ed25519 private key (signer only) |
| `SHIELD_PUBLIC_KEY_PATH` | — | Path to Ed25519 public key (verifier) |
| `KMS_KEY_RESOURCE` | — | Google Cloud KMS key resource name |
| `REVOCATION_KEY_PREFIX` | `contextunity:revoked` | Redis key prefix for revoked tokens |
| `SHIELD_AUDIT_LOG_PATH` | — | Path for audit log file (JSON-lines) |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store |
| `GRPC_TLS_ENABLED` | `false` | Enable TLS for gRPC channels |
| `GRPC_TLS_CA_CERT` | — | CA certificate path |
| `GRPC_TLS_CLIENT_CERT` | — | Client certificate for mTLS |
| `GRPC_TLS_CLIENT_KEY` | — | Client private key for mTLS |
| `CONTEXTSHIELD_ENABLED` | `true` | Middleware master toggle |

---

*Last updated: February 2026*
