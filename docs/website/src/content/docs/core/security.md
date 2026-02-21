# ContextUnity Security Architecture

> Unified security, signing, and secrets management strategy.

updated: 2026-02-19
status: active

> **Risk mitigation strategy:** `plans/security/SECURITY_MITIGATION_MASTER_PLAN.md`
> **Compliance tracker:** `plans/token-enforcement-plan.md`

## Overview

ContextUnity uses a **capability-based access control** model via the **ContextUnit Protocol** (ContextToken + ContextUnit). Security is split between three packages:

| Layer | Package | Visibility | Purpose |
|-------|---------|------------|---------|
| **Protocol** | `contextcore` | Public (Apache 2.0) | Token types, signing interfaces, UnsignedBackend, token_utils |
| **Privacy** | `contextzero` | Public (Apache 2.0) | PII masking, anonymization, persona engine, mapping store |
| **Enforcement** | `contextshield` | Private (Commercial) | Ed25519, KMS, DelegationChain, PolicyEngine, Revocation, AI Firewall |

### Package Boundaries

```
contextcore (PUBLIC)                 contextzero (PUBLIC)            contextshield (COMMERCIAL)
────────────────────────────         ────────────────────────        ────────────────────────────
SigningBackend Protocol              ZeroConfig (pydantic-settings)  Ed25519Backend (signing)
SignedPayload (wire format)          anonymizer (pattern scanner)    KmsBackend (Cloud KMS)
UnsignedBackend (dev mode)           masking/ (masker, unmasker,     DelegationChain (attenuation)
ContextToken + TokenBuilder            scanner, store, tokens,       PolicyEngine (authorization)
token_utils (serialize/parse,          encryption, config)           RevocationStore (async Redis)
  gRPC/HTTP extract/create)          middleware (Router integration)  AI Firewall (Shield)
SharedSecurityConfig                 persona (template injection)      InjectionValidator
get_signing_backend() factory        proxy (anonymize/deanonymize)     JailbreakValidator
permissions (defaults)               graph (LangGraph subgraph)        RAGContextValidator
                                     qa (quality checks)               PIIValidator
                                     service/ (gRPC interceptors)    ShieldMiddleware
                                                                     AuditTrail
                                                                     ComplianceChecker
                                                                     TLS utilities
                                                                     contextctl CLI
```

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
    allowed_tenants=["commerce"],       # Tenant isolation (empty = admin, all tenants)
    user_id="u-001",                    # Human user identity (source of truth)
    agent_id="rag-agent",               # Executing agent identity
    user_namespace="pro",               # Access tier: "free", "pro", "admin", "system"
)

# Auto-generated fields:
# token.token_id      = "abc123..."      # Unique ID (secrets.token_urlsafe)
# token.revocation_id = "rev-XYZ789"     # For instant revocation via RevocationStore
# token.exp_unix      = 1739523600.0     # time.time() + ttl_s
```

**ContextToken fields:**

| Field | Type | Description |
|-------|------|-------------|
| `token_id` | `str` | Unique identifier (auto-generated) |
| `permissions` | `tuple[str, ...]` | Capability strings (e.g., `"brain:read"`, `"product:write"`) |
| `allowed_tenants` | `tuple[str, ...]` | Tenant IDs this token can access. Empty = admin (all) |
| `exp_unix` | `float \| None` | Expiration timestamp. `None` = no expiration |
| `revocation_id` | `str \| None` | For instant revocation via `RevocationStore` |
| `user_id` | `str \| None` | Human user identity. Agents cannot override |
| `agent_id` | `str \| None` | Executing agent identity. Changed during delegation |
| `user_namespace` | `str` | Access tier: `"default"`, `"free"`, `"pro"`, `"admin"`, `"system"` |

**Key methods:** `is_expired()`, `has_permission(perm)`, `can_access_tenant(tenant_id)`, `can_read(scopes)`, `can_write(scopes)`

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

Auto-discovery: if `contextshield` is installed and `SECURITY_ENABLED=true`, `get_signing_backend()` automatically creates the appropriate backend. If `contextshield` is not installed, falls back to `UnsignedBackend` with a warning.

### 3. Delegation Chain

Cryptographic attenuation trail — each hop adds a signed restriction block:

```python
from contextshield.delegation import DelegationChain

chain = DelegationChain(signer=backend)

# Router mints root
root = chain.mint_root(
    permissions=["dispatcher:execute", "brain:read", "brain:write"],
    allowed_tenants=["tenant_a"],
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
- Each `AttenuationBlock` can ONLY restrict (never expand) the previous block
- Signatures are chained — removing or reordering blocks invalidates the chain
- No private key needed to verify — only the public key
- Full audit trail: who delegated what, to whom, when
- Effective permissions = intersection of ALL blocks in the chain

### 4. Verification

```python
from contextcore.token_utils import parse_token_string

verifier = Ed25519Backend(public_key_path="keys/signing.pub")
token = parse_token_string(signed_str, backend=verifier)
# Returns ContextToken or None
```

Wire format: `kid.payload_b64.signature_b64` (always 3 parts).
Also supports legacy 2-part format for backward compatibility.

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

# Audit: retrieve reason
reason = await store.get_reason("rev-001")
```

> Note: all RevocationStore methods are `async` (requires `redis[async]`).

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
    "tenant_id": "tenant_a",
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
| `ContextCondition` | Custom context field equals/in_list check (supports `token.*` refs) |

**Evaluation Rules:**
- Policies sorted by priority (descending), then insertion order
- First matching policy wins
- Default: **DENY** (secure by default, configurable via `default_effect`)
- `deny` always overrides `allow` at same priority

---

## Multi-Layer Tenant Isolation

ContextUnity enforces tenant isolation at **five complementary layers**. Each layer operates
independently — compromising one layer does NOT bypass the others.

```
Layer 5: DATABASE ───── PostgreSQL RLS (app.current_tenant)
Layer 4: STORAGE ────── tenant_connection() context manager
Layer 3: TOOL ──────── SecureTool.bound_tenant enforcement
Layer 2: SERVICE ────── gRPC interceptor (token.allowed_tenants)
Layer 1: REGISTRATION ─ Three-layer project ownership verification
```

### Layer 1: Registration Security (Three Sub-Layers)

When a project registers tools via `RegisterTools`, three checks run sequentially:

| Sub-Layer | What it checks | Implementation |
|-----------|---------------|----------------|
| **A: Token tenant binding** | `params.project_id ∈ token.allowed_tenants` | `registration.py` |
| **B: Granular permission** | Token has `tools:register:{project_id}` or generic `tools:register` | `has_registration_access()` |
| **C: Redis project registry** | Server-side ownership record confirms caller is the rightful owner | `verify_project_owner()` / `register_project()` |

```python
# Client-side (e.g., project apps.py)
token = ContextToken(
    token_id="acme-service",
    permissions=("tools:register:acme",),   # B: project-specific permission
    allowed_tenants=("acme",),               # A: tenant binding
)

# Server-side (Router registration.py) — all three must pass:
# A: params.project_id in token.allowed_tenants → ✅
# B: has_registration_access(perms, "acme") → ✅ (matches tools:register:acme)
# C: verify_project_owner("acme", "acme") → ✅ (Redis says acme owns acme)
```

**Permission hierarchy:**
- `tools:register` — generic, allows registration for ANY project (admin use)
- `tools:register:acme` — project-specific, allows only `acme` registration
- `admin:all` — superadmin, bypasses all checks

**Project Registry (Redis):**
- Key: `contextunity:projects:{project_id}`
- Value: `{"project_id": "acme", "owner_tenant": "acme", "tools": ["execute_analytics_sql"]}`
- No TTL — projects are permanent until explicitly deregistered
- First registration succeeds; subsequent registrations by a different owner are REJECTED

### Layer 2: gRPC Service Boundary

Every gRPC call passes through `TokenValidationInterceptor`:
- Parses `ContextToken` from gRPC metadata
- Verifies signature (Ed25519 or UnsignedBackend)
- Checks `token.allowed_tenants` includes the request's tenant
- Checks `token.has_permission()` for the requested operation

Service-specific interceptors add domain checks:
- **BrainPermissionInterceptor**: verifies `brain:read`/`brain:write` for each method
- **Router**: verifies `dispatcher:execute` at the dispatcher boundary

### Layer 3: Tool Execution (SecureTool)

Every tool in Router is wrapped in `SecureTool`:
- `bound_tenant`: tool only executes for its owning tenant
- `required_permission`: token must have `tool:{name}` permission
- `skip_auth=False` by default — only `mark_infra()` can bypass

### Layer 4: Storage Tenant Context

Brain's `PostgresStoreBase.tenant_connection()`:
- Sets `SET LOCAL app.current_tenant = '{tenant_id}'` on connection entry
- Scopes all queries to the current tenant within the transaction
- Fails closed — empty `tenant_id` raises `ValueError`

### Layer 5: Database RLS

PostgreSQL Row-Level Security on all tenant-scoped tables:

```sql
-- Role separation
CREATE ROLE brain_app NOLOGIN;   -- RLS enforced
CREATE ROLE brain_admin NOLOGIN; -- BYPASSRLS (dashboard)

-- Policy on every tenant table
CREATE POLICY tenant_isolation ON knowledge_nodes
    USING (tenant_id = current_setting('app.current_tenant', true)
           OR current_setting('app.current_tenant', true) = '*')
    WITH CHECK (tenant_id = current_setting('app.current_tenant', true));
```

Tables covered (10):
`knowledge_nodes`, `knowledge_edges`, `knowledge_aliases`,
`episodic_events`, `user_facts`, `agent_traces`,
`catalog_taxonomy`, `news_raw`, `news_facts`, `news_posts`

---

## AI Firewall

Multi-layered prompt security:

```python
from contextshield.firewall import Shield

# Basic firewall check
shield = Shield(injection_enabled=True, jailbreak_enabled=True, fail_closed=True)
result = shield.check(user_input="...", context="...")

if result.blocked:
    print(result.reason)     # Human-readable reason
    print(result.severity)   # LOW, MEDIUM, HIGH, CRITICAL
    print(result.latency_ms) # Processing time
    print(result.flags)      # List of ValidatorResult

# Convenience: raises ShieldBlockedError if blocked
result = shield.filter_or_raise(user_input="...", context="...")
```

**Validators:**
- `InjectionValidator` — prompt injection detection (pattern-based)
- `JailbreakValidator` — jailbreak attempt detection
- `PIIValidator` — PII detection (pattern-based + optional Presidio ML)
- `RAGContextValidator` — RAG context poisoning detection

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

## ContextZero — Privacy Layer

PII anonymization with reversible masking per session. Runs as a gRPC service
(port 50053) with built-in Ukrainian + international entity patterns.

### Server Defaults + Project-Specific Rules

Zero ships with `DEFAULT_MASKING_CONFIG` (defined in `contextzero.masking.defaults`):
- `PER` — Ukrainian (Прізвище Ім'я По-батькові) and Latin names
- `PHN` — Ukrainian +380 and international phone numbers
- `EML` — Email addresses
- `RNO` — РНОКПП (10-digit national ID)

Projects can pass **additional** entity rules via the `entity_rules` payload field.
These are merged with server defaults for the session:

```python
# gRPC Anonymize call with project-specific rules
from contextcore import ContextUnit, context_unit_pb2, zero_pb2_grpc
from contextcore.grpc_utils import create_channel_sync

channel = create_channel_sync("localhost:50053")
stub = zero_pb2_grpc.ZeroServiceStub(channel)

unit = ContextUnit(
    payload={
        "prompt": "Пацієнт Іванов Іван, паспорт АА 123456",
        "session_id": "sess-001",
        # Project rules (merged with server defaults)
        "entity_rules": [
            {"entity_type": "passport", "prefix": "PSP", "pattern": r"[А-ЯІЇЄҐ]{2}\s?\d{6}"},
        ],
    },
)
resp = stub.Anonymize(unit.to_protobuf(context_unit_pb2))
# anonymized_prompt → "Пацієнт PER_d283, паспорт PSP_12ef"
```

### Session Lifecycle

```
Anonymize(prompt, session_id, entity_rules?) → anonymized_prompt, session_id
    ↓  (LLM sees only tokens)
Deanonymize(text, session_id) → restored_text
    ↓
DestroySession(session_id) → keys wiped from RAM
```

### Library Mode

```python
from contextzero.proxy import ProxyService, ProxyRequest, DeanonymizeRequest
from contextzero.masking import DEFAULT_MASKING_CONFIG, EntityRule

proxy = ProxyService.create(masking_config=DEFAULT_MASKING_CONFIG)

resp = proxy.anonymize(ProxyRequest(
    prompt="Тел +380501234567",
    session_id="sess-001",
    entity_rules=[EntityRule(entity_type="passport", prefix="PSP", pattern=r"...")],
))

restored = proxy.deanonymize(DeanonymizeRequest(text=llm_response, session_id="sess-001"))
proxy.destroy_session("sess-001")
```

**Masking pipeline:**
- `defaults` — named entity rules (`UKRAINIAN_NAME`, `EMAIL`, etc.) + `DEFAULT_MASKING_CONFIG`
- `masker` — replace PII with placeholder tokens (reversible via session)
- `unmasker` — restore original values from tokens
- `store` — AES-256 encrypted mapping store for token↔value pairs (ephemeral, RAM-only)

**Persona engine:** inject custom personality into prompts without exposing user identity.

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

**Event Types:** `shield.check`, `shield.block`, `token.mint`, `token.verify`, `token.verify_fail`, `token.revoke`, `policy.evaluate`, `policy.deny`, `delegation.create`, `delegation.attenuate`, `key.rotate`, `key.generate`, `pii.mask`, `pii.unmask`, `pii.leak_detected`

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

Checks include: encryption key presence, signing backend configuration, audit log path, key permissions, TLS status, and more.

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

Default when `SECURITY_ENABLED=false` or `contextshield` not installed. Tokens are base64-encoded but NOT cryptographically signed.

---

## gRPC TLS

```python
from contextcore.grpc_utils import create_channel_sync, create_server_credentials

# Client — auto-detects TLS config from env
channel = create_channel_sync("brain:50051")

# Server — TLS + optional mTLS
creds = create_server_credentials()
if creds:
    server.add_secure_port("[::]:50051", creds)
else:
    server.add_insecure_port("[::]:50051")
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
2. Deploy new public key to all verifiers first
3. Switch signer to new kid: `SIGNING_KEY_ID=ed25519-002`
4. After all tokens signed with old kid expire, remove old key

### Storage

| Environment | Private Key | Public Key |
|-------------|-------------|------------|
| Development | Local file | Local file |
| Staging | Google Secret Manager | ConfigMap |
| Production | Google Secret Manager | ConfigMap |

---

## Environment Variables

### Core Security (SharedSecurityConfig)

These env vars are read by `contextcore.config.load_shared_config_from_env()` and used by ALL services:

| Variable | Default | Description |
|----------|---------|-------------|
| `SECURITY_ENABLED` | `false` | Legacy token verification switch. Use SECURITY_ENFORCEMENT instead. |
| `SECURITY_ENFORCEMENT` | `enforce` | Enforcement mode: `off` (disabled), `warn` (log violations but allow), or `enforce` (block). |
| `SIGNING_BACKEND` | `ed25519` | Backend: `ed25519` or `kms` |
| `SIGNING_KEY_ID` | `ed25519-001` | Active key identifier (kid) |
| `SIGNING_ALLOWED_KIDS` | — | Comma-separated kid allowlist (rotation support) |
| `SIGNING_PRIVATE_KEY_PATH` | — | Ed25519 private key path (signer only) |
| `SIGNING_PUBLIC_KEY_PATH` | — | Ed25519 public key path (verifier) |
| `KMS_KEY_RESOURCE` | — | Google Cloud KMS key resource name |
| `TOKEN_TTL_SECONDS` | `3600` | Default token TTL in seconds |
| `TOKEN_ISSUER` | — | Token issuer identifier |

### ContextShield-Specific

Used by Shield CLI (`contextctl`) and compliance checker:

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_PRIVATE_KEY_PATH` | — | Alias for key path (used by CLI output) |
| `SHIELD_PUBLIC_KEY_PATH` | — | Alias for key path (used by CLI output) |
| `SHIELD_SIGNING_KEY_ID` | — | Alias for kid (used by CLI and rotation) |
| `SHIELD_AUDIT_LOG_PATH` | — | Audit log file path (JSON-lines) |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store encryption |
| `CONTEXTSHIELD_ENABLED` | `true` | Middleware master toggle |

### gRPC TLS

| Variable | Default | Description |
|----------|---------|-------------|
| `GRPC_TLS_ENABLED` | `false` | Enable TLS for gRPC channels |
| `GRPC_TLS_CA_CERT` | — | CA certificate path |
| `GRPC_TLS_CLIENT_CERT` | — | Client certificate for mTLS |
| `GRPC_TLS_CLIENT_KEY` | — | Client private key for mTLS |
| `GRPC_TLS_SERVER_CERT` | — | Server certificate path |
| `GRPC_TLS_SERVER_KEY` | — | Server private key path |

### ContextZero

| Variable | Default | Description |
|----------|---------|-------------|
| `CONTEXTZERO_ENABLED` | `false` | Enable privacy proxy |
| `CONTEXTZERO_ANONYMIZE_OUTBOUND` | `true` | Mask PII before LLM calls |
| `CONTEXTZERO_RESTORE_INBOUND` | `true` | Unmask PII in LLM responses |
| `CONTEXTZERO_PERSONA_ENABLED` | `false` | Enable persona injection |
| `CONTEXTZERO_DEFAULT_PERSONA` | `neutral` | Default persona template |
| `CONTEXTZERO_TOKEN_TTL_SECONDS` | `3600` | Ephemeral masking token TTL |
| `CONTEXTZERO_SECURITY_ENABLED` | `false` | Enforce gRPC token permissions |
| `CONTEXTZERO_AUDIT_ENABLED` | `true` | Log anonymization events |

### Per-Service Overrides

Services can override core security vars with prefixed versions:

| Variable | Used by | Description |
|----------|---------|-------------|
| `CONTEXTROUTER_SECURITY_ENABLED` | Router | Token enforcement override (default: `true`) |
| `CONTEXTROUTER_PRIVATE_KEY_PATH` | Router | Private key for signing (overrides `SIGNING_PRIVATE_KEY_PATH`) |
| `CONTEXTBRAIN_SECURITY_ENABLED` | Brain | Token verification override |
| `CONTEXTBRAIN_PRIVATE_KEY_PATH` | Brain | Key path for verifying (overrides `SIGNING_*_KEY_PATH`) |

---

## Recent Resolutions (2026-02-19)

As of the completion of the `token-enforcement-plan.md`, the following long-standing auth/token gaps have been resolved:

| # | GAP | Status |
|---|-----|--------|
| GAP-2 | ContextView `admin_client.py` — no token on Brain calls | ✅ Resolved (`view-brain-service` token) |
| GAP-3 | Router has no gRPC interceptor | ✅ Resolved (`RouterPermissionInterceptor`) |
| GAP-4 | Worker→Brain/Router — no token | ✅ Resolved (`worker-brain-service` token) |
| GAP-5 | Zero fail-open bug | ✅ Resolved (Unmapped RPCs now auto-deny) |

### Unified Enforcement Modes
All core services (Brain, Router, Worker, Zero, Shield) now standardize on the `EnforcementMode` enum instead of the legacy `bool` flags:
- `off`: Fast-paths the security checks, allowing backward-compatible access.
- `warn`: Computes all signatures and ACLs. If an access violation occurs, it is emitted to the logger but the gRPC request continues. (Great for debugging new permission scopes).
- `enforce`: Hard block (`PERMISSION_DENIED`) on any ACL or signature failure. This is the **default**.

Full tracking: `plans/unity/done/token-enforcement-plan.md`

---

## References

- Architecture: `docs/architecture.md`
- Deployment: `docs/deployment.md`
- Risk mitigation: `plans/security/SECURITY_MITIGATION_MASTER_PLAN.md`
- Token enforcement: `plans/token-enforcement-plan.md`
- Shield .env: `services/contextshield/.env.example`
- Zero .env: `services/contextzero/.env.example`

*Last updated: February 2026*
