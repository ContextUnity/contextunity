# ContextShield — Agent Instructions

Security layer: AI Firewall, Policy Engine, PKI & token signing, compliance auditing, gRPC service, and secret management.

**License**: Paid Commercial Enterprise Service 🔒

## Entry & Execution
- **Workspace**: `services/shield/`
- **Run**: `uv run python -m contextunity.shield`
- **Tests**: `uv run --package contextunity-shield pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/shield/
├── __main__.py              # CLI entrypoint
├── cli.py                   # contextshield CLI commands
├── config.py                # ShieldConfig (Pydantic)
├── schemas.py               # Request/response schemas
│
├── firewall/                # AI Firewall subsystem
│   ├── shield.py            # Shield orchestrator + ShieldResult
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
│   ├── env_store.py         # Environment-based secrets
│   ├── factory.py           # Backend factory
│   └── models.py            # Secret models
│
├── db/                      # Shield database (SQLite)
│   ├── core.py              # Connection + migrations
│   ├── models.py            # ProjectKeyRecord, ProjectPolicy
│   ├── pki.py               # PKI mixin (project create, admin tokens)
│   ├── policy.py            # Policy mixin (get/update policy)
│   └── revocation.py        # Token revocation store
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
├── middleware.py             # ShieldMiddleware (Router pre-LLM guard)
├── admin.py                 # AdminClient (remote gRPC policy mgmt)
├── audit.py                 # AuditTrail (JSON-lines events)
├── compliance.py            # SOC 2 / GDPR / HIPAA / PCI DSS
├── telemetry.py             # OpenTelemetry integration
└── tls.py                   # gRPC TLS helpers
```

## Strict Boundaries
- **Secure by Default**: Default deny, fail-closed. No opt-out.
  - **⚠️ Note**: Router's `shield_check.py` uses **fail-open** when Shield is unreachable (open-source availability trade-off). Enterprise deployments MUST configure fail-closed via project policy.
- **Token-Centric**: ALL authorization flows through `ContextToken`. No payload identity.
- **Declarative Policies**: Rules in YAML/config, not hardcoded logic.
- **Audit Everything**: Every shield check, policy decision, and compliance scan is recorded.
- **Shield DETECTS, Router MASKS**: PII detection → Shield. PII masking → `contextunity.router.cortex.privacy`.
- **Sub-millisecond Regex**: Any change to validators must preserve <1ms latency for regex fallback.
- **PII Rules from YAML**: `firewall/rules/pii.yaml` — no Python deploy needed for rule updates.
- **Project ID Format**: `[a-z0-9][a-z0-9_-]{0,62}` — no colons (admin token delimiter).

## gRPC Service RPCs

| RPC | Description |
|-----|-------------|
| `Scan` | Firewall check (injection/jailbreak/PII) |
| `GetStats` | Service statistics |
| `SyncProjectPolicy` | Admin-authenticated policy management |
| `IssueSessionToken` | Project auth → Shield-signed session token |
| `GetProjectPublicKey` | Fetch project Ed25519 public key |
| `RotateProjectKey` | Rotate Ed25519 keypair for project |
| `PutSecret` | Store project secret (API keys) |
| `GetSecret` | Retrieve project secret |
| `ListSecrets` | List stored secrets |
| `RotateSecret` | Rotate a secret |
| `Encrypt` | Encrypt data |
| `Decrypt` | Decrypt data |

> **Unimplemented RPCs**: `EvaluatePolicy`, `CheckCompliance`, `RecordAudit`, `MintToken`, `VerifyToken`, `RevokeToken` are defined in `shield.proto` but have **no implementation** — gRPC returns `UNIMPLEMENTED`. See [Future Enterprise RPCs](../../docs/plans/shield/low_future_enterprise_rpcs.md).

> **Security note**: `_validate_tenant_access()` is **fail-closed** and MUST be awaited — it is async because `grpc.aio` `context.abort()` returns a coroutine. Missing token → `UNAUTHENTICATED`; missing or unauthorized `tenant_id` → `PERMISSION_DENIED`.

## Admin Token Architecture
Admin tokens decouple project operations from `SHIELD_MASTER_KEY`:
- **Format**: `shield-admin:{project_id}:{base64_secret}` → stored as SHA-256 hash
- **Generated**: at `project-create` or `admin-create`
- **Remote use**: `--admin-token` flag on `contextshield project-policy`
- **Local use**: auto-loads `SHIELD_MASTER_KEY` from `.env`

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_MASTER_KEY` | — | Fernet key — encrypts private keys at rest |
| `SHIELD_DB_PATH` | `data/shield.db` | SQLite PKI database path |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key for PII mapping store |
| `SHIELD_SECRET_BACKEND` | `env` | Secret backend: `env`, `postgres`, `vault` |
| `SHIELD_AUDIT_LOG_PATH` | — | JSON-lines audit log path |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | gRPC service address |

Production: `systemd-creds` via `_read_credential()` — checks `CREDENTIALS_DIRECTORY` first, falls back to `.env`.

## Golden Paths

### Adding a Firewall Validator
1. Create `firewall/myvalidator.py` implementing `BaseValidator`
2. Return `ShieldResult` with `blocked`, `reason`, `severity`
3. Register in `Shield.__init__()` validator list
4. Maintain <1ms latency for regex path
5. Add tests in `tests/test_firewall.py`

### Adding a Policy Condition
1. Create condition class in `policy.py` extending `BaseCondition`
2. Implement `evaluate(token, context)` → `bool`
3. Wire into `PolicyEngine` condition registry
4. Add YAML schema support if declarative

### Adding a gRPC RPC
1. Add to `shield.proto` in `packages/core/protos/` — append only
2. Run `uv run python scripts/build_protos.py`
3. Implement handler in `service/shield_service.py` or `service/handlers/`
4. Add to `RPC_PERMISSION_MAP` in interceptors
5. Add conformance test

### Managing a Project (CLI)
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

# HMAC-only rotation
contextshield project-reset-hmac my-project

# Delete project
contextshield project-delete my-project

# Rotate master encryption key
contextshield rotate-master-key

# Create special 'contextview' project for Dashboard
contextshield create-view

# Start gRPC service
contextshield serve
```

## Further Reading
- [Astro Docs: ContextShield](../../docs/website/src/content/docs/shield/)
- [Shield Policy Skill](../../.agents/skills/enforce-security-model/SKILL.md)
- [Security Model Skill](../../.agents/skills/enforce-security-model/SKILL.md)
