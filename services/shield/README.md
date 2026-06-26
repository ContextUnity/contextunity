# ContextShield

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Commercial-red.svg)](LICENSE.md)

ContextShield is the **AI Firewall and Security Layer** for the [ContextUnity](https://github.com/ContextUnity) ecosystem — prompt injection detection, policy engine, compliance auditing, token management, and per-project admin PKI.

> **Enterprise Service** — requires a commercial license.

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

### Remote Policy Management

```bash
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --permissions "brain:read,brain:write,router:execute"
```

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

- **Full Documentation**: [ContextShield on Astro Site](../../website/src/content/docs/shield.mdx)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under a commercial license.
