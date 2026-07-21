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
| `PutSecret` | Store a currently tenant-scoped secret; project scope is planned separately |
| `GetSecret` | Retrieve a currently tenant-scoped secret |
| `ListSecrets` | List stored secrets |
| `RotateSecret` | Rotate a secret |
| `Encrypt` | Historical loose encryption scaffold — currently `UNIMPLEMENTED`; Phase 6 must replace/refine it into the ADR-0015 external-object protection contract |
| `Decrypt` | Historical loose decryption scaffold — currently `UNIMPLEMENTED`; Phase 6 protected reads are scoped to an `EncryptedExternalObjectRef` |

> **Current proto reality:** only `Encrypt` and `Decrypt` in the table above are
> defined but return `UNIMPLEMENTED`. `EvaluatePolicy`, `CheckCompliance`,
> `RecordAudit`, `MintToken`, `VerifyToken`, and `RevokeToken` are **not** current
> `shield.proto` RPCs. Router exposes only the live `Scan` contract; policy,
> compliance, and audit capabilities need dedicated typed contracts before they
> can become Router tools.
>
> **Token revocation IS implemented**, just not as a separate RPC: Shield writes
> `revoke_token`/`revoke_all` actions through admin-token-gated
> `SyncProjectPolicy`, and Core service interceptors enforce the shared
> revocation state when they verify a token. See
> `docs/runbooks/shield-policy-sync.md` § Incident: Revoking a Compromised Session Token.
>
> **Security note**: `_validate_tenant_access()` is **fail-closed** and MUST be awaited. Missing token → `UNAUTHENTICATED`; missing or unauthorized `tenant_id` → `PERMISSION_DENIED`.

---

## Encrypted External-Object Boundary (Phase 6 target)

[ADR-0015](../adr/0015-encrypted-external-object-offload.md) narrows the
application payload-encryption contract to bytes crossing into external
S3/R2-compatible object storage. This section is target architecture, not a
claim that the current `Encrypt`/`Decrypt` stubs implement it.

```text
Brain/domain owner
  TrustedLocalObjectRef + ExternalOffloadCandidate
        |
        v
Worker PATH L/T -- bounded read/stream/write only --> external object store
        |                  ^                            (ciphertext only)
        v                  |
ShieldCipher/Vault: crypto approval, key epoch, protected stream/session,
                     verification and signed protection receipt
        |
        v
Brain/domain owner verifies receipt and compare-and-swaps its logical pointer to the
EncryptedExternalObjectRef
```

Authority is deliberately split:

| Authority | Owner | Must not do |
|-----------|-------|-------------|
| Payload policy, retention and durable logical pointer/compare-and-swap | Originating Brain/domain service | Export plaintext externally or delegate pointer commit to Shield/Worker |
| Long-lived keys, algorithm/key-epoch approval, crypto verification and signed protection receipt | ShieldVault/ShieldCipher/ShieldSigner | Expose key material, perform object-store placement, or own domain records |
| Bounded streaming and object-store I/O in both runtimes | Worker | Select crypto policy, persist keys, or commit the domain pointer |
| Immutable ciphertext object | External S3/R2-compatible store | Become metadata, policy, key, or pointer authority |

The durable `EncryptedExternalObjectRef` and protection receipt are
metadata-only and signed. They identify the object and verification material
(for example hashes, algorithm and key epoch), but never carry plaintext or key
material. AtomicShadowSwap writes and verifies a new immutable ciphertext
object before the domain owner performs an optimistic-CAS pointer change; the
old object remains available for bounded rollback until cleanup is authorized.

This contract does **not** mandate blanket application-level encryption of Flat
Memory/Postgres rows. Engram View remains a disposable projection and has no
special encryption lifecycle; only its payload bytes, if externalized, use the
same generic external-object contract.

---

## Secrets Access Control

The accepted target uses coarse operation permissions plus protected namespace
rules. Current code has an important gap: the strict rules live in
`service/handlers/secrets.py`, while the live `ShieldService` secret RPCs access
the backend directly. Tests against the helper alone therefore do not prove the
runtime authorization boundary. Phase 6 must route the live service through one
shared validator before these rules can be claimed as enforced end to end.

| Namespace | Write/List Contract | Read Contract |
|-----------|---------------------|---------------|
| `{tenant}/api_keys/{suffix}` | `shield:secrets:write` + tenant scope | `shield:secrets:read` + tenant scope + exact `shield:secrets:read:{tenant}/api_keys/{suffix}` |
| `{project}/prompts/{node}` | `shield:secrets:write` + tenant scope | `shield:secrets:read` + tenant scope + verified `project_id == project` + `agent_id == node:{project}:{node}` |
| Other paths | `shield:secrets:{operation}` + tenant scope | `shield:secrets:read` + tenant scope |

Current `SecretMeta`, `SecretBackend`, SQLite identity, and RPC resolution are
tenant-scoped. Observability exporter credentials require a new closed scope
union rather than tenant fan-out:

```text
SecretScope = TenantSecretScope(tenant_id) | ProjectSecretScope(project_id)
storage key = (scope_kind, scope_id, path, version)
```

The two variants are mutually exclusive. Project identity is derived from the
verified token/context, never trusted from the payload, and `project_id` must not
be placed in `tenant_id` as a compatibility shortcut.

For a project-scoped exporter credential:

- bootstrap Put/Rotate requires coarse `shield:secrets:write` and verified
  ownership of that project;
- Router Get requires coarse `shield:secrets:read`, the exact project-secret
  permission, and a project-bound Router service token;
- Router receives no broad `ListSecrets` authority;
- admitted tenant checks still protect which spans may be exported, but the
  credential is stored once for the project;
- prod-like failure/deny has no fallback to direct/env credentials.

Prompt access intentionally has no prompt-specific read or write permission. The permission to invoke an LLM node grants use of that node's Shield-backed prompt through Router token attenuation; Shield then validates the project-qualified node identity and tenant scope. Do not introduce per-path prompt scopes such as `shield:secrets:read:{project}/prompts/{node}` or per-path write scopes for bootstrap.

---

## Security Audit and Telemetry Boundaries

Shield has three separate contracts:

1. `SecurityAuditRecord` is the planned durable, closed, metadata-only security
   authority. Security operations cannot report committed success until the
   record or its transactionally equivalent Shield outbox entry is durable.
2. Shield technical OpenTelemetry spans describe operational latency/errors.
   The current `telemetry.py` is partial instrumentation without a proven
   production provider/processor/exporter caller and is not an audit store.
3. `ShieldSecurityAuditExporter` is the Phase 6 target for optional direct audit
   delivery: committed records are projected through a Shield-owned outbox into
   OTLP Logs for an operator collector/SIEM. External outage retains local
   evidence and bounded retry state.

The current `AuditTrail` JSONL helper uses open `details` data and has no proven
durable repository/query/outbox integration. `SHIELD_AUDIT_LOG_PATH` existing in
config does not by itself close that runtime slice. Router Execution Trace,
UniversalDebugBus, Shield technical spans, and Shield audit export never replace
one another.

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
| `SHIELD_AUDIT_LOG_PATH` | — | Legacy JSON-lines helper path; not evidence of the planned durable Security Audit/outbox/export slice |
| `CU_SHIELD_GRPC_URL` | `localhost:50054` | gRPC service address |

Production deployments prioritize `systemd-creds` via `_read_credential()`, which checks `CREDENTIALS_DIRECTORY` before falling back to `.env` or system environment variables.

---

## Golden Paths & Runbooks

### 1. Adding a Firewall Validator
1. Add a typed validator/result in `firewall/validators.py` or a focused module.
2. Return `ValidatorResult`; `firewall/shield.py` aggregates the final
   `ShieldResult`.
3. Register the validator explicitly in `Shield.__init__()`.
4. Add success, detection, normalization/evasion, and fail-closed tests under
   `services/shield/tests/firewall/`.
5. Benchmark latency before documenting a performance bound.

### 2. Adding a Policy Condition
1. Create condition class in `policy.py` extending `BaseCondition`.
2. Implement `evaluate(token, context)` → `bool`.
3. Wire into `PolicyEngine` condition registry.
4. Add YAML schema support if declarative.

### 3. Adding a gRPC RPC
1. Add to `shield.proto` in `packages/core/protos/` (append-only).
2. Run `cd packages/core && ./compile_protos.sh`.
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

# Create the ContextForge operator project
contextshield create-forge

# Start gRPC service
contextshield serve
```
