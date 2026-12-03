---
title: "ContextShield"
doc_type: guide
---

# ContextShield

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](../../LICENSE)

ContextShield is the **AI Firewall and Security Layer** for the [ContextUnity](https://github.com/ContextUnity) ecosystem — prompt injection detection, policy engine, compliance auditing, token management, and per-project admin PKI.

> **Canonical architecture & invariants:** [ContextShield architecture](../../docs/architecture/shield-service.md), [Security model](../../docs/architecture/security-model.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`ShieldService`](src/contextunity/shield/service/shield_service.py) | Shield gRPC servicer (`Scan`, Secrets, `Encrypt`/`Decrypt`, PKI RPCs) |
| [`PKIHandler`](src/contextunity/shield/service/handlers/pki.py) | Authenticated project PKI/policy RPCs plus unauthenticated `GetProjectPublicKey` lookup |
| [`TraceArtifactProtector`](src/contextunity/shield/trace_artifact_protector.py) | Purpose-bound execution trace artifact encryption (`protect` / `unprotect`) |

---

## What is it for?

- **AI Firewall** — prompt injection, jailbreak, PII detection (<1ms regex, optional Presidio ML)
- **Policy Engine** — declarative ABAC with ContextToken integration
- **Token Signing** — Ed25519 + Cloud KMS/HSM backends
- **Secrets Vault** — tenant-scoped API keys and canonical Router prompts
- **Delegation Chains** — cryptographic permission attenuation
- **Admin PKI** — per-project keypairs with remote policy management
- **Compliance** — SOC 2 / GDPR / HIPAA / PCI DSS posture validation
- **Audit Trail** — structured JSON-lines security events

---

## Quick Start

```bash
# Start gRPC service
export SHIELD_MASTER_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
uv run python -m contextunity.shield

# Create a project
contextshield project-create my-project --services "brain,router"

# Run tests
uv run --package contextunity-shield pytest
```

### Firewall

```python
from contextunity.shield.firewall import Shield

shield = Shield()
result = shield.check(user_input="...", context="...")
if result.blocked:
    print(f"Blocked: {result.reason} (severity: {result.severity.name})")
```

### Policy Management

```bash
# Platform operator on the Shield host (SHIELD_MASTER_KEY): may widen
contextshield project-policy my-project --set "brain:read,brain:write,router:execute"

# Project admin token over gRPC: may only keep or narrow --set/--tenants
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --set "brain:read,router:execute"
```

See [Shield policy sync](../../docs/runbooks/shield-policy-sync.md).

---

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_MASTER_KEY` | — | Fernet key — encrypts private keys at rest |
| `SHIELD_DB_PATH` | `data/shield.db` | SQLite PKI database path |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | gRPC service address |

Production: `systemd-creds` for secret provisioning (checks `CREDENTIALS_DIRECTORY` first, falls back to `.env`).

---

## Further Reading

- **Full Documentation**: [ContextShield Docs](../../docs/architecture/shield-service.md)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under the Apache License 2.0 — see [LICENSE](../../LICENSE).
