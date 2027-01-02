---
title: "ContextShield"
doc_type: guide
---

# ContextShield

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](../../LICENSE)

ContextShield is the **AI Firewall and Security Layer** for the [ContextUnity](https://github.com/ContextUnity) ecosystem — prompt injection and jailbreak scans, an encrypted secret store, and per-project PKI with session tokens, policy ceilings, and revocation.

> **Canonical architecture & invariants:** [ContextShield architecture](../../docs/architecture/shield-service.md), [Security model](../../docs/architecture/security-model.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`ShieldService`](src/contextunity/shield/service/shield_service.py) | Shield gRPC servicer (`Scan`, Secrets, `Encrypt`/`Decrypt`, PKI RPCs) |
| [`PKIHandler`](src/contextunity/shield/service/handlers/pki.py) | Authenticated project PKI/policy RPCs plus unauthenticated `GetProjectPublicKey` lookup |
| [`TraceArtifactProtector`](src/contextunity/shield/trace_artifact_protector.py) | Purpose-bound execution trace artifact encryption (`protect` / `unprotect`) |

---

## What is it for?

- **AI Firewall** — `Scan` checks text for prompt injection and jailbreak attempts, with a size limit and a blocking severity
- **Library validators** — `PIIValidator` (patterns or optional Presidio) and `RAGContextValidator`; `Scan` does not run them
- **Secrets Vault** — tenant-scoped API keys and canonical Router prompts, encrypted at rest
- **Project PKI** — per-project Ed25519 keys, session tokens, permission and tenant ceilings, and revocation
- **Trace Artifact Protection** — identity-bound encryption of execution trace artifacts
- **Audit Trail** — opt-in `AuditTrail` utility for structured JSON-lines events

---

## Quick Start

```bash
# Start gRPC service
export SHIELD_MASTER_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
uv run contextshield serve

# Create a project
uv run contextshield project-create my-project --services "brain,router"

# Run tests
uv run --package contextunity-shield pytest
```

### Firewall

```python
from contextunity.shield.firewall import Shield

shield = Shield()
# Raises ShieldValidationError when the input exceeds the size limit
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
  --admin-token-file ./shield-admin.token \
  --set "brain:read,router:execute"
```

`--admin-token-file` and `--hmac-secret-file` take a file path, or `-` for
standard input. The CLI has no option that takes the value itself, because
other local users can read process arguments.

See [Shield policy sync](../../docs/runbooks/shield-policy-sync.md).

### Encryption Keys

Stop Shield and back up its database before each of these commands.

```bash
# Once, with the new version, before it starts on a database that was encrypted
# directly with SHIELD_MASTER_KEY. Remove retired settings from shield.yml first.
contextshield migrate-legacy-keys

# Re-encrypt one purpose under a new key version. Run it while
# SHIELD_SECRET_STORE_KEY_VERSION still has the old version, then set the new one.
contextshield rotate-purpose-key secret-store --to-version 2
```

See [Encryption keys](../../docs/architecture/shield-service.md#encryption-keys)
for the retired settings, the full procedures, and the effect on trace artifacts.

---

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_MASTER_KEY` | — | Root key from which Shield derives one key per encryption purpose; required outside dev mode |
| `SHIELD_DB_PATH` | `data/shield.db` | SQLite database for project keys, policies, and secrets |
| `SHIELD_SCAN_MAX_CHARS` | `100000` | Largest accepted combined length of scanned text and context |
| `SHIELD_SCAN_BLOCK_SEVERITY` | `HIGH` | Lowest finding severity that blocks a scanned request |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | Service address used by `--admin-token-file` commands |

All variables: [Shield configuration](../../docs/architecture/shield-service.md#configuration).

Production: `systemd-creds` for secret provisioning (checks `CREDENTIALS_DIRECTORY` first, falls back to `.env`).

---

## Further Reading

- **Full Documentation**: [ContextShield Docs](../../docs/architecture/shield-service.md)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under the Apache License 2.0 — see [LICENSE](../../LICENSE).
