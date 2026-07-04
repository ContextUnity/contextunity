# ContextShield Service Architecture

This document describes the design, directory layout, and contract invariants of the ContextShield service (`services/shield`).

ContextShield provides the security layer for the ContextUnity platform: AI Firewall, Policy Engine, PKI & token signing, compliance auditing, gRPC service, and secret management.

---

## Directory Layout

```
services/shield/src/contextunity/shield/
├── __main__.py              # CLI entrypoint
├── cli.py                   # contextshield CLI commands
├── config.py                # ShieldConfig (Pydantic)
├── schemas.py               # Request/response schemas
│
├── firewall/                # AI Firewall subsystem (heuristic pre-filter)
│   ├── shield.py            # Shield orchestrator + ShieldResult
│   ├── normalize.py         # Evasion-resistant input normalization
│   ├── validators.py        # InjectionValidator, JailbreakValidator
│   ├── pii.py               # PIIValidator (pattern + Presidio)
│   └── rag.py               # RAGContextValidator (poisoning detection)
│
├── signing/                 # Cryptographic backends
│   ├── __init__.py          # Ed25519Backend re-export
│   └── kms.py               # Cloud KMS/HSM backend
│
├── secrets/                 # Secret management
│   ├── backend.py           # SecretBackend protocol
│   ├── env_store.py         # Environment-based secrets (dev — in-memory, plaintext)
│   ├── sqlite_store.py      # SqliteSecretStore (persistent, Fernet-encrypted — MVP)
│   ├── factory.py           # Backend factory (env | sqlite | postgres | vault)
│   └── models.py            # Secret models
│
├── db/                      # Shield database (SQLite)
│   ├── core.py              # Connection + migrations
│   ├── models.py            # ProjectKeyRecord, ProjectPolicy
│   ├── pki.py               # PKI mixin (project create, admin tokens)
│   └── policy.py            # Policy mixin (get/update policy)
│   # NOTE: no db/revocation.py — token revocation is enforced exclusively via
│   # the Redis-backed RevocationStore below, not local SQLite. See the Token
│   # Revocation Model plan.
│
├── service/                 # gRPC service
│   ├── server.py            # gRPC server setup
│   ├── shield_service.py    # ShieldServiceServicer
│   ├── interceptors.py      # ShieldPermissionInterceptor
│   └── handlers/
│       ├── pki.py           # PKI gRPC handler (project-create, admin tokens)
│       └── secrets.py       # PutSecret/GetSecret handler
│
├── policy.py                # PolicyEngine, declarative ABAC
├── delegation.py            # DelegationChain, attenuation
├── revocation.py            # RevocationStore (Redis O(1) lookup)
├── middleware.py            # ShieldMiddleware (Router pre-LLM guard)
├── admin.py                 # AdminClient (remote gRPC policy mgmt)
├── audit.py                 # AuditTrail (JSON-lines events)
├── compliance.py            # SOC 2 / GDPR / HIPAA / PCI DSS
├── telemetry.py             # OpenTelemetry integration
└── tls.py                   # gRPC TLS helpers
```

---

## gRPC Service RPCs

> **On the AI Firewall.** `Scan` is a fast, deterministic **heuristic pre-filter**
> (<2ms, no ML, no network): pattern-based injection/jailbreak/PII detection with
> Unicode normalization (`normalize.py`) to resist zero-width, homoglyph, full-width,
> and single-char-spacing evasions. It raises the cost of the cheapest attacks and
> catches known patterns — it is **not** a complete injection defense and must not
> be treated as a guarantee. Semantic / paraphrase / non-English coverage is the
> ML-classifier track (`R-shield-firewall-ml-classifier.md`); high-assurance flows
> should layer human review and least-privilege tool scoping on top.

| RPC | Description |
|-----|-------------|
| `Scan` | Firewall heuristic pre-filter (injection/jailbreak/PII) |
| `GetStats` | Service statistics |
| `SyncProjectPolicy` | Admin-authenticated policy management |
| `IssueSessionToken` | Project auth → Shield-signed session token |
| `GetProjectPublicKey` | Fetch project Ed25519 public key |
| `RotateProjectKey` | Rotate Ed25519 keypair for project |
| `PutSecret` | Store project secret (API keys) |
| `GetSecret` | Retrieve project secret |
| `ListSecrets` | List stored secrets |
| `RotateSecret` | Rotate a secret |
| `Encrypt` | Planned data encryption RPC — currently `UNIMPLEMENTED` |
| `Decrypt` | Planned data decryption RPC — currently `UNIMPLEMENTED` |

> **Unimplemented RPCs**: `Encrypt`, `Decrypt`, `EvaluatePolicy`, `CheckCompliance`, `RecordAudit`, `MintToken`, `VerifyToken`, `RevokeToken` are defined in `shield.proto` but have **no implementation** — gRPC returns `UNIMPLEMENTED`. See `docs/plans/shield/low_future_enterprise_rpcs.md`.
>
> **Token revocation IS implemented**, just not as the `RevokeToken` proto stub above: it is exposed as `revoke_token`/`revoke_all` actions on the existing `SyncProjectPolicy` RPC (admin-token gated), backed by `contextunity.shield.revocation.RevocationStore` (Redis). See `docs/runbooks/shield-policy-sync.md` § Incident: Revoking a Compromised Session Token.
>
> **Security note**: `_validate_tenant_access()` is **fail-closed** and MUST be awaited. Missing token → `UNAUTHENTICATED`; missing or unauthorized `tenant_id` → `PERMISSION_DENIED`.

---

## Secrets Access Control

Shield Secrets use coarse operation permissions plus protected namespace rules inside `service/handlers/secrets.py`.

| Namespace | Write/List Contract | Read Contract |
|-----------|---------------------|---------------|
| `{tenant}/api_keys/{suffix}` | `shield:secrets:write` + tenant scope | `shield:secrets:read` + tenant scope + exact `shield:secrets:read:{tenant}/api_keys/{suffix}` |
| `{project}/prompts/{node}` | `shield:secrets:write` + tenant scope | `shield:secrets:read` + tenant scope + verified `project_id == project` + `agent_id == node:{project}:{node}` |
| Other paths | `shield:secrets:{operation}` + tenant scope | `shield:secrets:read` + tenant scope |

Prompt access intentionally has no prompt-specific read or write permission. The permission to invoke an LLM node grants use of that node's Shield-backed prompt through Router token attenuation; Shield then validates the project-qualified node identity and tenant scope. Do not introduce per-path prompt scopes such as `shield:secrets:read:{project}/prompts/{node}` or per-path write scopes for bootstrap.

---

## Admin Token Architecture
Admin tokens decouple project operations from `SHIELD_MASTER_KEY` by proving that the client is authorized to perform operations (like updating policy settings) on a specific project or domain.

---

## Configuration Settings

ContextShield reads settings via `ShieldConfig` mapped to the following environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_MASTER_KEY` | — | Fernet key — encrypts private keys at rest |
| `SHIELD_DB_PATH` | `data/shield.db` | SQLite PKI database path |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store |
| `SHIELD_SECRET_BACKEND` | `env` | Secret backend: `env` (dev, in-memory), `sqlite` (persistent, Fernet-encrypted — MVP), `postgres`/`vault` (not yet implemented, see the Secrets Vault plan) |
| `SHIELD_AUDIT_LOG_PATH` | — | JSON-lines audit log path |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | gRPC service address |

Production deployments prioritize `systemd-creds` via `_read_credential()`, which checks `CREDENTIALS_DIRECTORY` before falling back to `.env` or system environment variables.

---

## Golden Paths & Runbooks

### 1. Adding a Firewall Validator
1. Create `firewall/myvalidator.py` implementing `BaseValidator`.
2. Return `ShieldResult` with `blocked`, `reason`, and `severity`.
3. Register in `Shield.__init__()` validator list.
4. Maintain <1ms latency for regex path to avoid blocking pipelines.
5. Add validator tests in `tests/test_firewall.py`.

### 2. Adding a Policy Condition
1. Create condition class in `policy.py` extending `BaseCondition`.
2. Implement `evaluate(token, context)` → `bool`.
3. Wire into `PolicyEngine` condition registry.
4. Add YAML schema support if declarative.

### 3. Adding a gRPC RPC
1. Add to `shield.proto` in `packages/core/protos/` (append-only).
2. Run `uv run python scripts/build_protos.py`.
3. Implement handler in `service/shield_service.py` or `service/handlers/`.
4. Add to `RPC_PERMISSION_MAP` in interceptors.
5. Add conformance test.

### 4. CLI Commands (`contextshield`)

```bash
# Create project (generates Ed25519 keypair + admin token)
contextshield project-create my-project --services "brain,router"

# List all projects
contextshield project-list

# Policy management (remote — with admin token)
contextshield project-policy my-project \
  --admin-token "shield-admin:my-project:Token..." \
  --set "brain:read,brain:write,router:execute"

# Policy management (local — auto-loads SHIELD_MASTER_KEY from .env)
contextshield project-policy my-project --set "brain:read,brain:write"

# Admin token rotation
contextshield admin-create my-project

# Admin token revocation
contextshield admin-delete my-project

# Key rotation (Ed25519 keypair)
contextshield project-rotate my-project

# HMAC-only rotation (local DB mode)
contextshield project-reset-hmac my-project

# HMAC-only rotation (remote admin-token mode, incident response)
contextshield project-reset-hmac my-project --admin-token shield-admin:my-project:...

# Delete project
contextshield project-delete my-project

# Rotate master encryption key
contextshield rotate-master-key

# Create special 'contextview' project for Dashboard
contextshield create-view

# Start gRPC service
contextshield serve
```
