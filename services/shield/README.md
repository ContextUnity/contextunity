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

### contextctl CLI

```bash
# Generate Ed25519 keypair
python -m contextunity.shield keygen --out keys/ --kid key-001

# Mint a token
python -m contextunity.shield mint --permissions "brain:read,brain:write" --ttl 3600

# Key rotation
python -m contextunity.shield rotate --out keys/ --old-kid key-001 --new-kid key-002

# Check configuration status
python -m contextunity.shield status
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
├── delegation.py          # Delegation chain (attenuation)
├── policy.py              # Declarative policy engine
├── revocation.py          # Redis-backed revocation
├── middleware.py           # Router pre-LLM guard
├── audit.py               # Structured event logging
├── compliance.py          # Enterprise compliance checker
├── telemetry.py           # OpenTelemetry integration
├── tls.py                 # gRPC TLS helpers
├── cli.py                 # contextctl CLI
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
- `ContextZero` — PII masking (re-exported for backward compat)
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
| `SHIELD_MASTER_KEY` | — | Master key for Shield's internal crypto operations |
| `SHIELD_DB_PATH` | `data/shield.db` | Path to Shield's local database |
| `SHIELD_SIGNING_KEY_ID` | `ed25519-001` | Active key identifier |
| `SHIELD_PRIVATE_KEY_PATH` | — | Path to Ed25519 private key |
| `SHIELD_PUBLIC_KEY_PATH` | — | Path to Ed25519 public key |
| `SHIELD_AUDIT_LOG_PATH` | — | Path for JSON-lines audit log |
| `SHIELD_ENCRYPTION_KEY` | — | Encryption key for PII store |
| `CU_SHIELD_GRPC_URL` | — | Shield gRPC service address |
| `GRPC_TLS_ENABLED` | `false` | Enable TLS for gRPC channels |
| `GRPC_TLS_CA_CERT` | — | CA certificate path |
| `GRPC_TLS_CLIENT_CERT` | — | Client cert for mTLS |
| `GRPC_TLS_CLIENT_KEY` | — | Client key for mTLS |

## Testing

```bash
cd services/shield
uv run pytest tests/ -v
```

All 180 tests pass (8 skipped: Redis async, pandas).

---

*ContextShield v0.3.0 — February 2026*
