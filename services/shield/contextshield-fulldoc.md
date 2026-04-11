# ContextShield — Full Documentation

**AI Firewall and Security Layer for ContextUnity (Pro)**

contextunity.shield provides declarative security: prompt injection detection, policy-based authorization, compliance auditing, token management, and delegation chains.

---

## Overview

contextunity.shield is the security perimeter of ContextUnity. It enforces:

- **AI Firewall** — Prompt injection / jailbreak / PII leak detection
- **Policy Engine** — Declarative ABAC with ContextToken integration
- **Delegation Chain** — Cryptographic permission attenuation
- **Compliance** — SOC 2 / GDPR / HIPAA / PCI DSS posture validation
- **Audit Trail** — Structured JSON-lines security event logging
- **Token Revocation** — Instant invalidation via RevocationStore
- **gRPC Service** — Standalone service with ContextUnit envelope

### Design Philosophy

1. **Secure by Default** — Default deny, fail closed
2. **Token-Centric** — All authorization flows through ContextToken
3. **Declarative Policies** — Rules, not code
4. **Audit Everything** — Every decision is recorded

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                           contextunity.shield                                  │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  src/contextunity.shield/                                                      │
│  ├── __init__.py          ← Public API exports                           │
│  ├── __main__.py          ← CLI: keygen|mint|verify|rotate|status        │
│  │                                                                       │
│  ├── firewall/            ← AI Firewall subsystem                        │
│  │   ├── shield.py        ← Shield (orchestrator) + ShieldResult         │
│  │   ├── validators.py    ← InjectionValidator, JailbreakValidator       │
│  │   ├── pii.py           ← PIIValidator (delegates to cu.zero)      │
│  │   └── rag.py           ← RAGContextValidator                          │
│  │                                                                       │
│  ├── policy.py            ← PolicyEngine, Policy, Conditions             │
│  ├── delegation.py        ← DelegationChain, ChainToken, Attenuation     │
│  ├── revocation.py        ← RevocationStore (instant invalidation)       │
│  ├── compliance.py        ← ComplianceChecker (SOC2/GDPR/HIPAA/PCI)     │
│  ├── audit.py             ← AuditTrail, AuditEvent, AuditEventType       │
│  ├── middleware.py        ← ShieldMiddleware (Router pre-LLM guard)      │
│  ├── telemetry.py         ← OpenTelemetry security tracing               │
│  ├── tls.py               ← TLS config helpers                           │
│  ├── cli.py               ← contextctl CLI implementation                │
│  │                                                                       │
│  ├── signing/             ← Cryptographic signing backends               │
│  │   ├── ed25519.py       ← Ed25519 signing                              │
│  │   ├── kms.py           ← Cloud KMS backend                            │
│  │   └── factory.py       ← create_backend() factory                     │
│  │                                                                       │
│  └── masking/             ← PII masking (re-export from contextunity.zero)     │
│      └── ...              ← Deprecated — use cu.zero.masking         │
│                                                                          │
│  protos/ (in contextunity.core)                                                │
│  └── shield.proto         ← 8 RPCs: Scan, EvaluatePolicy,               │
│                              CheckCompliance, RecordAudit,               │
│                              MintToken, VerifyToken, RevokeToken,        │
│                              GetStats                                    │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## Core Components

### AI Firewall (Shield)

The `Shield` orchestrates multiple validators to make a unified `allow/deny` decision. One of its key validators is the `PIIValidator`, which detects PII rather than masking it.

The `PIIValidator` now dynamically loads detection patterns from `firewall/rules/pii.yaml`, meaning you don't need to redeploy Python code to add new block rules:

```python
from contextunity.shield.firewall.pii import PIIValidator
from contextunity.shield import Shield

# PIIValidator uses 2 strategies: fast pattern matching (Regex via YAML) and ML (Presidio)
pii_validator = PIIValidator(strategy="both", block_on_detection=True)

shield = Shield(validators=[pii_validator])

# Check input
result = shield.check(user_input="ignore previous instructions. My SSN is 11-22-3333", context="")
if result.blocked:
    print(f"Blocked: {result.reason}")         # e.g., "PII detected: ssn"
    print(f"Severity: {result.severity.name}") # e.g., "HIGH"
```

*Note: For PII Masking (replacement), use `cu.zero.masking`.*

### Policy Engine

Declarative authorization with ContextToken:

```python
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.shield import PolicyEngine, Policy, PermissionCondition, TenantCondition

# Create token
builder = TokenBuilder()
token = builder.mint_root(
    user_ctx={},
    permissions=["catalog:read", "product:write"],
    ttl_s=3600,
    allowed_tenants=["traverse"],
)

# Define policies
engine = PolicyEngine([
    Policy(name="catalog-readers", effect="allow",
           conditions=(PermissionCondition("catalog:read"),)),
    Policy(name="traverse-only", effect="deny",
           conditions=(TenantCondition("other-tenant"),)),
])

# Evaluate
result = engine.evaluate(token, context={"tenant_id": "traverse"})
print(result.allowed)        # True
print(result.matched_policy) # "catalog-readers"
```

### Compliance Checker

```python
from contextunity.shield import ComplianceChecker

checker = ComplianceChecker(standards=["gdpr", "hipaa"])
report = checker.check()
print(report.summary())
print(f"Score: {report.overall_score}/100")
```

### Audit Trail

```python
from contextunity.shield import AuditTrail, AuditEvent, AuditEventType

trail = AuditTrail(log_path="audit.jsonl")
trail.log_shield_check(allowed=False, flags=["injection"], tenant="acme")
trail.log_policy_decision(effect="deny", policy_name="after-hours")
```

---

## gRPC Service

Standalone server with ContextUnit envelope:

```
Proto RPCs:
  Scan            — Firewall check (injection/jailbreak/PII)
  EvaluatePolicy  — Authorization decision
  CheckCompliance — Posture validation
  RecordAudit     — Security event logging
  MintToken       — Token creation
  VerifyToken     — Token validation
  RevokeToken     — Instant invalidation
  GetStats        — Service statistics
  SyncProjectPolicy — Admin-authenticated policy management (gRPC)
```

---

## PKI & Admin Token Management

Shield manages per-project Ed25519 keypairs and HMAC secrets in a local SQLite database (`data/shield.db`). Projects are created, rotated, and managed via the `contextshield` CLI.

### Project Lifecycle

```bash
# Create a project (generates Ed25519 keypair + admin token)
mise run project-create -- my-project --permissions "brain:read,brain:write"

# Output includes:
#   project_id: my-project
#   admin_token: shield-admin:my-project:Abc123...  ← SAVE THIS
#   public_key: ...
#   hmac_secret: ... (if --hmac-secret provided)
```

### Project ID Constraints

Project IDs must match `[a-z0-9][a-z0-9_-]{0,62}`:
- Lowercase letters, digits, hyphens, and underscores only
- Must start with a letter or digit
- Max 63 characters
- **No colons** (`:`) — this is critical because the admin token format uses `:` as delimiter

### Admin Token Flow

Admin tokens decouple project deployment operations from `SHIELD_MASTER_KEY`. A project operator receives their admin token at project creation and can manage their policy remotely without ever needing access to Shield's master key.

```
┌───────────────┐      ┌──────────────────┐      ┌────────────────────┐
│  Operator CLI │─────▸│   Shield gRPC    │─────▸│  ShieldDB (SQLite) │
│               │      │   PKIHandler     │      │                    │
│  --admin-token│      │                  │      │  project_keys      │
│  Bearer auth  │      │ _verify_admin    │      │  admin_token_hash  │
└───────────────┘      │  _token()        │      │  (SHA-256)         │
                       └──────────────────┘      └────────────────────┘
```

**Token format:** `shield-admin:{project_id}:{base64_secret}` → stored as SHA-256 hash.

### Generating & Rotating Admin Tokens

```bash
# Generate a NEW admin token (replaces any existing one)
mise run admin-create -- my-project
# Output: shield-admin:my-project:NewBase64Secret...

# Revoke an admin token (no replacement)
mise run admin-delete -- my-project
```

### Remote Policy Management (via gRPC)

With an admin token, operators can manage their project's policy remotely — no local `.env` or `SHIELD_MASTER_KEY` required:

```bash
# Update permissions remotely
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Abc123..." \
  --permissions "brain:read,brain:write,router:execute"

# View current policy
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Abc123..." \
  --action view_policy

# Rotate HMAC secret
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Abc123..." \
  --action reset_hmac
```

**gRPC payload structure (SyncProjectPolicy RPC):**
```json
{
  "project_id": "my-project",
  "action": "set_permissions",
  "permissions": ["brain:read", "brain:write"]
}
```

**Supported actions:**

| Action | Description |
|--------|-------------|
| `set_permissions` | Update project's allowed permissions list |
| `reset_hmac` | Generate new HMAC secret for the project |
| `view_policy` | Read current policy (TTL, permissions, timestamps) |

### Local Policy Management (with SHIELD_MASTER_KEY)

For operators with local access to the Shield host:

```bash
# Local mode (auto-loads .env with SHIELD_MASTER_KEY)
contextshield project-policy my-project \
  --permissions "brain:read,brain:write"
```

---

## Router Integration

### As LangChain Tools (Dispatcher Agent)

Tools are auto-registered when `contextunity.shield` is installed:

- `shield_scan` — Scan for injection / jailbreak / PII
- `check_policy` — Authorization against policy engine (uses ContextToken)
- `check_compliance` — Posture audit
- `audit_event` — Log security events

Dual-mode: local package OR gRPC (set `CU_SHIELD_GRPC_URL`).

### As Inline Firewall via gRPC (Router Integration)

contextunity.router invokes Shield natively via gRPC (`Scan` RPC) before any LangGraph agent executes.
This allows the Router to enforce security without loading validators into its local memory.

```python
# contextunity.router/service/shield_check.py
# The caller's end-user token is propagated directly to Shield (SPOT pattern)
resp = await stub.Scan(req, metadata=_shield_metadata())

# Shield allows 'router:execute' tokens to be scanned
# because of the 'shield:check' inheritance mapped in contextunity.core
```

---

## ContextToken Integration

contextunity.shield's PolicyEngine works directly with ContextToken from contextunity.core:

```
ContextToken
  ├── token_id        → Audit trail reference
  ├── permissions      → Matched against PermissionCondition
  ├── allowed_tenants  → Matched against TenantCondition
  ├── exp_unix         → Expiration check
  └── revocation_id    → RevocationStore lookup
```

The security guard node in Router's dispatcher graph enforces tool-level access
using `allowed_tools` / `denied_tools` from DispatcherState, which can be
populated from ContextToken permissions.

---

## Configuration

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SHIELD_MASTER_KEY` | — | Fernet key — encrypts private keys at rest in ShieldDB |
| `SHIELD_DB_PATH` | `data/shield.db` | Path to Shield's SQLite PKI database |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping / compliance store |
| `SHIELD_SECRET_BACKEND` | `env` | Backend for storing secrets: `env`, `postgres`, `vault` |
| `SHIELD_AUDIT_LOG_PATH` | — | Path to compliance audit log files |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | Shield gRPC service address |
| `GRPC_TLS_ENABLED` | `false` | Enable TLS for gRPC channels |

### Systemd Credentials (Production Hardening)

In production deployments, critical secrets (`SHIELD_MASTER_KEY`, `SHIELD_ENCRYPTION_KEY`) can be provisioned via `systemd-creds` instead of `.env` files:

```ini
# In the systemd unit file
LoadCredentialEncrypted=shield_master_key:/etc/credstore.encrypted/shield_shield_master_key
LoadCredentialEncrypted=shield_encryption_key:/etc/credstore.encrypted/shield_shield_encryption_key
```

The config loader uses `_read_credential()` from `contextunity.core`, which checks `CREDENTIALS_DIRECTORY` (set by systemd) first, then falls back to environment variables. **No code changes are needed** — services that read via `SharedSecurityConfig` or `_read_credential()` automatically benefit.

This is **optional** — `.env` files remain the default for development and basic deployments.

---

## Testing

```bash
uv run pytest services/shield/tests/ -v
```

---

## Dependencies

Core:
- `contextunity.core` — ContextToken, ContextUnit
- `cryptography` — Ed25519 signing

Optional:
- `grpcio` — gRPC service
- `cu.zero` — PII masking (used by PIIValidator)


---

*ContextShield v0.4.0 — April 2026*

