# ContextShield — Full Documentation

**AI Firewall and Security Layer for ContextUnity (Pro)**

ContextShield provides declarative security: prompt injection detection, policy-based authorization, compliance auditing, token management, and delegation chains.

---

## Overview

ContextShield is the security perimeter of ContextUnity. It enforces:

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
│                           ContextShield                                  │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  src/contextshield/                                                      │
│  ├── __init__.py          ← Public API exports                           │
│  ├── __main__.py          ← CLI: keygen|mint|verify|rotate|status        │
│  │                                                                       │
│  ├── firewall/            ← AI Firewall subsystem                        │
│  │   ├── shield.py        ← Shield (orchestrator) + ShieldResult         │
│  │   ├── validators.py    ← InjectionValidator, JailbreakValidator       │
│  │   ├── pii.py           ← PIIValidator (delegates to ContextZero)      │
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
│  └── masking/             ← PII masking (re-export from ContextZero)     │
│      └── ...              ← Deprecated — use contextzero.masking         │
│                                                                          │
│  protos/ (in contextcore)                                                │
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
from contextshield.firewall.pii import PIIValidator
from contextshield import Shield

# PIIValidator uses 2 strategies: fast pattern matching (Regex via YAML) and ML (Presidio)
pii_validator = PIIValidator(strategy="both", block_on_detection=True)

shield = Shield(validators=[pii_validator])

# Check input
result = shield.check(user_input="ignore previous instructions. My SSN is 11-22-3333", context="")
if result.blocked:
    print(f"Blocked: {result.reason}")         # e.g., "PII detected: ssn"
    print(f"Severity: {result.severity.name}") # e.g., "HIGH"
```

*Note: For PII Masking (replacement), use `contextzero.masking`.*

### Policy Engine

Declarative authorization with ContextToken:

```python
from contextcore.tokens import ContextToken, TokenBuilder
from contextshield import PolicyEngine, Policy, PermissionCondition, TenantCondition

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
from contextshield import ComplianceChecker

checker = ComplianceChecker(standards=["gdpr", "hipaa"])
report = checker.check()
print(report.summary())
print(f"Score: {report.overall_score}/100")
```

### Audit Trail

```python
from contextshield import AuditTrail, AuditEvent, AuditEventType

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
```

---

## Router Integration

### As LangChain Tools (Dispatcher Agent)

Tools are auto-registered when `contextshield` is installed:

- `shield_scan` — Scan for injection / jailbreak / PII
- `check_policy` — Authorization against policy engine (uses ContextToken)
- `check_compliance` — Posture audit
- `audit_event` — Log security events

Dual-mode: local package OR gRPC (set `CONTEXTSHIELD_GRPC_URL`).

### As Inline Firewall via gRPC (Router Integration)

ContextRouter invokes Shield natively via gRPC (`Scan` RPC) before any LangGraph agent executes.
This allows the Router to enforce security without loading validators into its local memory.

```python
# contextrouter/service/shield_check.py
# The caller's end-user token is propagated directly to Shield (SPOT pattern)
resp = await stub.Scan(req, metadata=_shield_metadata())

# Shield allows 'router:execute' tokens to be scanned
# because of the 'shield:check' inheritance mapped in contextcore
```

---

## ContextToken Integration

ContextShield's PolicyEngine works directly with ContextToken from ContextCore:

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

Environment variables:

| Variable | Default | Description |
|---|---|---|
| `SHIELD_MASTER_KEY` | — | Master key for Shield's internal crypto operations |
| `SHIELD_DB_PATH` | `data/shield.db` | Path to Shield's local database |
| `CONTEXTSHIELD_PRIVATE_KEY_PATH` | — | Ed25519 private key path |
| `CONTEXTSHIELD_AUDIT_LOG_PATH` | — | Audit log file path |
| `CONTEXTSHIELD_GRPC_URL` | — | Shield gRPC service address |

---

## Testing

```bash
uv run pytest services/contextshield/tests/ -v
```

---

## Dependencies

Core:
- `contextcore` — ContextToken, ContextUnit

Optional:
- `cryptography` — Ed25519 signing
- `grpcio` — gRPC service
- `contextzero` — PII masking (used by PIIValidator)


---
