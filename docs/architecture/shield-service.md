---
title: "ContextShield Service Architecture"
doc_type: architecture
---

# ContextShield Service Architecture

`services/shield` owns the Shield gRPC service, project key operations, secret access, firewall checks, and execution trace artifact protection.

## Current responsibilities

| Area | Current implementation | Modules |
|---|---|---|
| Secret custody | `GetSecret`/`PutSecret`/`ListSecrets`/`RotateSecret` over the backend selected by `create_secret_backend` (see [Secret access boundary](#secret-access-boundary)) | `secrets/`, `service/handlers/secrets.py` |
| Payload protection | `TraceArtifactProtector`: Fernet encryption of typed execution trace artifacts with a keyed digest | `trace_artifact_protector.py` |
| Project PKI and sessions | Per-project Ed25519 signing keys, session token issuance, key rotation, project policy sync, and Redis-backed revocation | `service/handlers/pki*.py`, `revocation.py`, `db/` |
| Firewall | Input scanning (`Scan`) with prompt-injection, jailbreak, and PII rules | `firewall/` |

`signing/kms.py` (`KmsBackend`), `policy.py`, and `delegation.py` exist in the package but are not on the request path of `ShieldService`.

Platform security separates mechanisms that never substitute for one another:
1. **`ContextToken` attenuation**: coarse per-node/per-call tenant, project, and permission envelope.
2. **`Agentic Ethos` (`AgenticGuidanceEnvelope`)**: Router-injected behavioral prompt guidance on classified agentic model calls only — never cited as action permission.

> [!IMPORTANT]
> - INV-SHIELD-SERVICE-ISOLATION: [`ShieldService`](../../services/shield/src/contextunity/shield/service/shield_service.py) owns secret custody, firewall scanning, project PKI ([`PKIHandler`](../../services/shield/src/contextunity/shield/service/handlers/pki.py)), and artifact encryption ([`TraceArtifactProtector`](../../services/shield/src/contextunity/shield/trace_artifact_protector.py)) without importing peer service implementations (enforced by `ARCH-SHIELD-ISOLATION`).

### Planned (S-001 and S-002, 0.7; S-101 and S-202, 0.10; S-201, 0.11): Shield actors and effect gates

The following actor split and gates are planned and not implemented:

| Planned actor / mechanism | Planned responsibility | Milestone |
|---|---|---|
| **`ShieldVault`** | Multi-instance PostgreSQL secret custody with project/tenant/path isolation and `SecurityAudit` records | [S-001](../specs/shield/S-001-shieldvault-pg-auth-parity-and-audit.md) (0.7) |
| **`ShieldSigner`** | Ed25519/KMS signer with key epochs, revocation generations, and `platform-admin` cross-tenant grants | [S-002](../specs/shield/S-002-signer-cross-tenant-policy-and-recovery.md) (0.7) |
| **`ShieldCipher`** | `ADR-0015` envelope encryption with KEK-wrapped per-object DEKs | [S-101](../specs/shield/S-101-effect-authorization-and-encrypted-offload.md) (0.10) |
| **`Effect Authorization`** | Pre-provider `EffectAuthorizationDecision` + `SecurityAuditRecord` before external side effects (offload PUT, sandbox launch, tenant erasure); model confidence, guidance envelopes, Forge review, or AOT compilation never substitute for it | [S-101](../specs/shield/S-101-effect-authorization-and-encrypted-offload.md) (0.10) |
| **`Constitution`** | Deterministic rule/AST classification of autonomous candidates (`allow_sandbox \| require_human_review \| deny`) | [S-202](../specs/shield/S-202-constitution-lab-artifact-gate.md) (0.10) |
| **`AtomicShadowSwap`** | O(1) KEK epoch re-wrap rotation | [S-201](../specs/shield/S-201-atomic-shadow-swap-and-security-evidence.md) (0.11) |


## Key symbols and inputs/outputs

```mermaid
flowchart LR
  Callers["Router / Worker / CLI / SDK"] --> Interceptor["ShieldPermissionInterceptor"]
  Interceptor --> Service["ShieldService"]
  Service --> Firewall["firewall/ (Scan)"]
  Service --> Secrets["SecretsHandler (Vault)"]
  Service --> PKI["PKIHandler (Auth + Public Key Lookup)"]
  Service --> Protector["TraceArtifactProtector (Encrypt/Decrypt)"]
  PKI --> DB["ShieldDB (SQLite; Postgres planned S-001)"]
```

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`ShieldService`](../../services/shield/src/contextunity/shield/service/shield_service.py) | Shield gRPC servicer | `Scan`, `GetSecret`/`PutSecret`/`ListSecrets`/`RotateSecret`, `Encrypt`/`Decrypt`, PKI RPCs -> `ContextUnit` responses |
| [`PKIHandler`](../../services/shield/src/contextunity/shield/service/handlers/pki.py) | Per-project PKI & policy handler | Authenticated project/admin requests (`IssueSessionToken`, `RotateProjectKey`, `SyncProjectPolicy`) plus unauthenticated public verifier lookup (`GetProjectPublicKey`, validates `project_id` without caller token check) |
| [`TraceArtifactProtector`](../../services/shield/src/contextunity/shield/trace_artifact_protector.py) | Purpose-bound trace artifact cipher | `protect(ProtectExecutionTraceArtifactRequest) -> ProtectedExecutionTraceArtifactEnvelope`; `unprotect(UnprotectExecutionTraceArtifactRequest) -> UnprotectedExecutionTraceArtifact` |

## Entrypoint and request flow

`contextunity.shield.__main__` starts the Typer application in `contextunity.shield.cli`. The `serve` command starts `contextunity.shield.service.server.serve`, which loads `ShieldConfig`, installs `ShieldPermissionInterceptor`, constructs `ShieldService`, and registers it with gRPC.

For RPCs covered by the permission map, the interceptor verifies the ContextToken and required permission before dispatch. The project PKI methods `IssueSessionToken`, `RotateProjectKey`, and `SyncProjectPolicy` bypass that interceptor and perform their own project or admin-token checks in `PKIHandler`; `GetProjectPublicKey` also bypasses the interceptor and validates `project_id` to return public verifier key metadata without a caller token check.

`SyncProjectPolicy` authenticates a `shield-admin:{project}` admin token and is attenuation-only for policy ceilings: [`sync_project_policy`](../../services/shield/src/contextunity/shield/service/handlers/pki_policy.py) lets `set_permissions` and `set_tenants` preserve or narrow the stored sets (the project's own tenant is always allowed) and returns `forbidden` for any added entry. Widening a project's permission or tenant ceiling is a platform-operator action: run `contextshield project-policy` without `--admin-token` on the Shield host, which writes the Shield database directly with `SHIELD_MASTER_KEY`.

`ShieldService` composes the firewall, `SecretsHandler`, `PKIHandler`, `ShieldDB`, and an optional `TraceArtifactProtector`. The firewall is configured to fail closed. Outside dev mode, service initialization requires `SHIELD_MASTER_KEY` so project private keys are encrypted at rest.

## Current gRPC surface

`ShieldService` in `packages/core/protos/shield.proto` declares these RPCs:

| RPC | Current responsibility |
|---|---|
| `Scan` | Scan input with the Shield firewall. |
| `GetStats` | Return service status and project count. |
| `GetSecret` | Read one secret value by path and tenant. |
| `PutSecret` | Store a secret value by path and tenant. |
| `ListSecrets` | List secret metadata for a tenant and optional path prefix. |
| `RotateSecret` | Store a new secret version for a tenant. |
| `Encrypt` | Protect one typed execution trace artifact. |
| `Decrypt` | Unprotect one typed execution trace artifact. |
| `SyncProjectPolicy` | Apply project policy through the PKI handler. |
| `IssueSessionToken` | Authenticate a project and issue a session token. |
| `GetProjectPublicKey` | Return a project's public signing key. |
| `RotateProjectKey` | Rotate a project's signing key. |

The `Encrypt` and `Decrypt` service methods do not accept arbitrary plaintext requests. They validate `ProtectExecutionTraceArtifactRequest` and `UnprotectExecutionTraceArtifactRequest` from `contextunity.core.sdk.execution_trace_artifacts`.

## Secret access boundary

`ShieldPermissionInterceptor` maps secret RPCs to `shield:secrets:read` or `shield:secrets:write`. Each service handler resolves the canonical tenant from the verified token, validates the secret path, and calls `require_secret_access` before accessing its backend. Prompt reads also require the token's project and node identity to match the prompt path. `ListSecrets` returns metadata and does not return secret values.

`SHIELD_SECRET_BACKEND` selects the backend through
[`create_secret_backend`](../../services/shield/src/contextunity/shield/secrets/factory.py),
which implements `sqlite` (the default) and `env`; selecting `postgres` or
`vault` fails. The `sqlite` backend persists secrets in the configured Shield
database, Fernet-encrypted under `SHIELD_MASTER_KEY`; it stores plaintext only
in dev mode without a master key. The `env` backend is a
process-local in-memory store admitted only in dev mode: it never reads the
Shield process environment, holds values only after `PutSecret`/`RotateSecret`
in the same process, and selecting it outside dev mode raises
`ConfigurationError`.

## Execution trace artifact protection

`ShieldService.Encrypt` and `ShieldService.Decrypt` call `authorize_trace_artifact_binding` to resolve the tenant and require a `ProjectBound` token for the artifact's project. `TraceArtifactProtector` encrypts the typed request with Fernet and adds a keyed `hmac-sha256` content digest. The envelope binds purpose, identity, artifact ID, and key epoch; decryption validates these values before returning plaintext.

> [!IMPORTANT]
> Invariant: Trace artifact protection requires a verified tenant and the exact project-bound token; a platform-bound token cannot authorize it.

> [!IMPORTANT]
> Invariant: If the trace artifact protector is unavailable, `Encrypt` and `Decrypt` fail with `FAILED_PRECONDITION`; Shield does not return an unprotected artifact.

## Failure behavior

- Missing or invalid ContextToken fails authentication. Tenant, project, or permission mismatches fail authorization.
- Invalid secret paths are rejected before backend access. Secret backend errors do not bypass path and tenant checks.
- Missing `SHIELD_MASTER_KEY` outside dev mode prevents service initialization. In dev mode without a master key, trace artifact protection is unavailable and the related RPCs fail with `FAILED_PRECONDITION`.
- Malformed or mismatched artifact envelopes fail validation and are not returned as plaintext.

## Audit events

`AuditTrail` is an opt-in utility that records structured `AuditEvent` values
through a logger and appends JSON Lines when constructed with a log path.
Compliance reporting checks `SHIELD_AUDIT_LOG_PATH`.

## Configuration

`ShieldConfig` maps the following environment variables:

| Variable | Default | Current use |
|---|---|---|
| `SHIELD_SECRET_BACKEND` | `sqlite` | Selects the secret backend: `sqlite` (persistent) or `env` (in-memory, dev mode only). |
| `SHIELD_SECRET_DSN` | empty | Declared for the PostgreSQL backend, which is not implemented or selected by the current factory. |
| `SHIELD_DB_PATH` | `data/shield.db` (relative to the working directory) | SQLite database path for Shield PKI data and the SQLite secret backend. The `contextshield` CLI falls back to `/opt/contextunity.shield/data/shield.db` only when the configured value is empty. |
| `SHIELD_MASTER_KEY` | empty | Fernet key for private keys at rest and trace artifact protection; required outside dev mode. |
| `SHIELD_ENCRYPTION_BACKEND` | `fernet` | Accepted by configuration and reported in startup logs; it does not select the trace artifact protector, which uses Fernet directly. |
| `SHIELD_ENCRYPTION_KEY` | empty | Checked by compliance reporting; it does not select the trace artifact key. |
| `SHIELD_SECRET_ACL_PATH` | empty | Accepted by configuration; the current secret access path does not load an ACL file. |
| `SHIELD_AUDIT_LOG_PATH` | empty | Checked by compliance reporting; it is not passed to `AuditTrail` by Shield RPC handlers. |

`SHIELD_MASTER_KEY_FILE` is not a `ShieldConfig` field. The Docker image
entrypoint (`infrastructure/docker/shield/entrypoint.sh`) and
`infrastructure/docker/shield-cli.sh` read it (default
`/data/shield/master.key`): when `SHIELD_MASTER_KEY` is unset, the entrypoint
loads the key from that file or generates it once, then exports
`SHIELD_MASTER_KEY` before starting `contextshield`.

Every value also resolves through `read_credential`, so a systemd credential
file `$CREDENTIALS_DIRECTORY/<lowercase name>` takes precedence over the
environment variable.

The service defaults to gRPC port `50054`. `contextshield --help` (or `python -m contextunity.shield --help`) lists the CLI commands available in the active environment.
