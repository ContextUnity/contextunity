# ContextShield

**AI Firewall and security layer** for protecting the ContextUnity ecosystem from prompt injection, PII leakage, jailbreak attacks, and other security threats.

## Overview

ContextShield v0.3.0 is a pure Python security layer providing:

- **Prompt injection detection** — regex-based pattern matching (<1ms latency)
- **Jailbreak prevention** — heuristic detection of bypass attempts
- **PII detection** — pattern + optional Presidio ML scanning
- **RAG context hardening** — poisoning detection in retrieved documents
- **Token signing** — Ed25519 + Cloud KMS/HSM backends
- **Delegation chains** — cryptographic permission attenuation trails
- **Policy engine** — declarative authorization rules
- **Token revocation** — instant Redis-backed invalidation
- **Router middleware** — pre-LLM guard layer
- **Audit trail** — structured JSON-lines security events
- **Compliance checker** — SOC 2, GDPR, HIPAA, PCI DSS posture validation
- **OpenTelemetry** — security event tracing (graceful no-op fallback)
- **gRPC TLS** — secure channel creation helpers
- **contextctl CLI** — key generation, token minting, rotation

## Quick Start

### Firewall

```python
from contextunity.shield.firewall import Shield, ShieldResult

shield = Shield()
result = shield.check(user_input="...", context="...")

if result.blocked:
    print(f"Blocked: {result.reason} (severity: {result.severity.name})")
```

### Middleware (Router Integration)

```python
from contextunity.shield.middleware import ShieldMiddleware, MiddlewareConfig

config = MiddlewareConfig(shield_enabled=True, pii_detection=True)
middleware = ShieldMiddleware(config=config)

result = await middleware.pre_llm_guard(
    user_input="...",
    rag_chunks=[{"text": "...", "source": "doc-1"}],
)
```

### Token Signing

```python
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.token_utils import serialize_token

backend = Ed25519Backend(private_key_path="keys/signing.key")
signed = serialize_token(token, backend=backend)
```

### contextshield CLI

```bash
# Generate Ed25519 keypair for a project
contextshield project-create my-project --permissions "brain:read,brain:write"

# Key rotation
contextshield key-rotate my-project

# Check configuration status
contextshield status
```

### Admin Token Management

Admin tokens decouple project operations from `SHIELD_MASTER_KEY`. They are generated at project creation and can be rotated independently.

```bash
# Generate a new admin token (replaces existing)
contextshield admin-create my-project

# Revoke admin token
contextshield admin-delete my-project
```

### Remote Policy Management (via gRPC)

Operators can manage project permissions remotely using their admin token:

```bash
# Update permissions
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --permissions "brain:read,brain:write,router:execute"

# View current policy
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --action view_policy

# Rotate HMAC secret
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --action reset_hmac
```

### Local Policy Management

With local access to `SHIELD_MASTER_KEY` (auto-loaded from `.env`):

```bash
contextshield project-policy my-project \
  --permissions "brain:read,brain:write"
```

## Module Reference

### Firewall

| Module | Description |
|--------|-------------|
| `Shield` | Unified firewall orchestrating all validators |
| `InjectionValidator` | Prompt injection detection (deterministic patterns) |
| `JailbreakValidator` | Jailbreak attempt detection (DAN, encoding bypass, etc.) |
| `PIIValidator` | PII detection — pattern-based + optional Presidio ML |
| `RAGContextValidator` | RAG context poisoning detection + chunk filtering |

### Signing

| Module | Description |
|--------|-------------|
| `Ed25519Backend` | Asymmetric signing (private key stays on signer) |
| `KmsBackend` | Cloud KMS/HSM — private key never leaves hardware |
| `create_backend(config)` | Factory from `SharedSecurityConfig` |

### Authorization

| Module | Description |
|--------|-------------|
| `PolicyEngine` | Declarative rule-based authorization |
| `DelegationChain` | Cryptographic permission attenuation trails |
| `RevocationStore` | Redis-backed O(1) token revocation |

### PKI & Admin

| Module | Description |
|--------|-------------|
| `ShieldDBPKIMixin` | Per-project Ed25519 keypairs, admin token management |
| `AdminClient` | gRPC client for remote policy management |
| `_validate_project_id()` | Project ID format enforcement (`[a-z0-9][a-z0-9_-]{0,62}`) |

### Operational

| Module | Description |
|--------|-------------|
| `ShieldMiddleware` | Pre-LLM guard for Router integration |
| `AuditTrail` | Structured JSON-lines security event logging |
| `ComplianceChecker` | SOC 2 / GDPR / HIPAA / PCI DSS posture validation |
| `InstrumentedShield` | Shield wrapper with OTEL tracing |
| `TLSConfig` | gRPC TLS configuration helpers |

## Architecture

```
ContextShield/
├── firewall/
│   ├── shield.py          # Shield orchestrator
│   ├── validators.py      # Injection + Jailbreak validators
│   ├── pii.py             # PII detection (pattern + Presidio)
│   └── rag.py             # RAG poisoning detection
├── signing/
│   ├── ed25519.py         # Asymmetric signing
│   ├── kms.py             # Cloud KMS/HSM
│   └── factory.py         # Backend factory
├── db/
│   ├── core.py            # SQLite connection + migrations
│   ├── models.py          # ProjectKeyRecord, ProjectPolicy
│   ├── pki.py             # PKI mixin (create_project, admin tokens)
│   └── policy.py          # Policy mixin (get/update policy)
├── admin.py               # AdminClient (remote gRPC policy management)
├── delegation.py          # Delegation chain (attenuation)
├── policy.py              # Declarative policy engine
├── revocation.py          # Redis-backed revocation
├── middleware.py           # Router pre-LLM guard
├── audit.py               # Structured event logging
├── compliance.py          # Enterprise compliance checker
├── telemetry.py           # OpenTelemetry integration
├── tls.py                 # gRPC TLS helpers
├── cli.py                 # contextshield CLI
└── masking/               # backward-compat → ContextZero
```

## Integration with ContextUnity

### ContextRouter
- **ShieldMiddleware** — pre-LLM guard layer in the dispatcher graph
- **RAGContextValidator** — scan retrieved chunks before sending to LLM
- **AuditTrail** — log all security decisions

### ContextZero
- **PII masking** lives in `contextunity.zero.masking` (Shield detects, Zero masks)
- Shield answers: "should this be blocked?"
- Zero answers: "how to mask/anonymize?"

### ContextBrain
- **RAG hardening** — validate retrieved context for poisoning attacks
- **Token verification** — verify delegation chain from Router

## Dependencies

### Required
- `ContextCore` — token types, signing protocol
- `cryptography>=42.0` — Ed25519 signing
- `pydantic>=2.0` — configuration models

### Optional
- `google-cloud-kms>=2.0` — Cloud KMS backend (`pip install 'contextunity.shield[kms]'`)
- `presidio-analyzer>=2.2` — ML-based PII detection (`pip install 'contextunity.shield[presidio]'`)
- `opentelemetry-sdk>=1.20` — OTEL tracing (`pip install 'contextunity.shield[telemetry]'`)
- `redis[async]>=5.0` — token revocation (`pip install 'contextunity.shield[redis]'`)

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_MASTER_KEY` | — | Fernet key — encrypts private keys at rest |
| `SHIELD_DB_PATH` | `data/shield.db` | Path to Shield's SQLite PKI database |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store |
| `SHIELD_SECRET_BACKEND` | `env` | Secret backend: `env`, `postgres`, `vault` |
| `SHIELD_AUDIT_LOG_PATH` | — | Path for JSON-lines audit log |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | Shield gRPC service address |
| `GRPC_TLS_ENABLED` | `false` | Enable TLS for gRPC channels |

### Systemd Credentials (Production)

Critical secrets can optionally be provisioned via `systemd-creds` for production hardening:

```ini
LoadCredentialEncrypted=shield_master_key:/etc/credstore.encrypted/shield_shield_master_key
LoadCredentialEncrypted=shield_encryption_key:/etc/credstore.encrypted/shield_shield_encryption_key
```

Config loading uses `_read_credential()` from `contextunity.core` — checks `CREDENTIALS_DIRECTORY` first, falls back to `.env`. No code changes needed.

## Testing

```bash
cd services/shield
uv run pytest tests/ -v
```

172 tests pass (6 skipped: Redis async).

---

*ContextShield v0.4.0 — April 2026*

