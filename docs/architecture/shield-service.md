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
| Firewall | Bounded input scanning (`Scan`) with prompt-injection and jailbreak rules (see [Firewall scans](#firewall-scans)) | `firewall/` |
| Encryption keys | One derived key per encryption purpose (see [Encryption keys](#encryption-keys)) | `key_derivation.py`, `admin.py` |

`signing/kms.py` (`KmsBackend`) and the library validators `PIIValidator` and `RAGContextValidator` exist in the package but are not on the request path of `ShieldService`.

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

`SyncProjectPolicy` authenticates a `shield-admin:{project}` admin token and is attenuation-only for policy ceilings: [`sync_project_policy`](../../services/shield/src/contextunity/shield/service/handlers/pki_policy.py) lets `set_permissions` and `set_tenants` preserve or narrow the stored sets (the project's own tenant is always allowed) and fails with `PERMISSION_DENIED` for any added entry. An unknown project and a wrong admin token give the same `UNAUTHENTICATED` error. Widening a project's permission or tenant ceiling is a platform-operator action: run `contextshield project-policy` without `--admin-token-file` on the Shield host, which writes the Shield database directly with `SHIELD_MASTER_KEY`.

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

## Firewall scans

[`Shield`](../../services/shield/src/contextunity/shield/firewall/shield.py)
checks the request `text` and optional `context` on a worker thread.

- **Size limit**: `SHIELD_SCAN_MAX_CHARS` (default `100000`) limits the combined
  length of text and context, both as received and after Unicode NFKC
  normalization. A longer input is not scanned: `Scan` fails with
  `INVALID_ARGUMENT` and the error code `SHIELD_VALIDATION_ERROR`.
- **Blocking severity**: `SHIELD_SCAN_BLOCK_SEVERITY` (`LOW`, `MEDIUM`, `HIGH`,
  or `CRITICAL`; default `HIGH`) is the lowest finding severity that blocks. A
  finding below it returns `allowed: true` and appears in `threats`. A validator
  that fails internally produces a `CRITICAL` finding, which always blocks.

Router calls `Scan` from the `shield_scan` platform tool
([`register_shield_tools`](../../services/router/src/contextunity/router/cortex/compiler/platform_tools/shield.py)), which scans the `final_output` state value. For an input over the
limit, the SDK client raises `PlatformServiceError` with the message
`Shield Scan failed (INVALID_ARGUMENT): [SHIELD_VALIDATION_ERROR] ...` and
`upstream_error_code` `SHIELD_VALIDATION_ERROR`. The node fails; it does not
return a `safe` result. Shorten the input or raise the limit on the Shield host.

## Secret access boundary

`ShieldPermissionInterceptor` maps secret RPCs to `shield:secrets:read` or `shield:secrets:write`. Each service handler resolves the canonical tenant from the verified token, validates the secret path, and calls `require_secret_access` before accessing its backend. Prompt reads also require the token's project and node identity to match the prompt path. `ListSecrets` returns metadata and does not return secret values.

`SHIELD_SECRET_BACKEND` selects the backend through
[`create_secret_backend`](../../services/shield/src/contextunity/shield/secrets/factory.py),
which implements `sqlite` (the default) and `env`; selecting `postgres` or
`vault` fails. The `sqlite` backend persists secrets in the configured Shield
database, Fernet-encrypted with the secret-store purpose key; it stores
plaintext only in dev mode without a master key. `PutSecret` and `RotateSecret`
each commit the new version in one transaction. The `env` backend is a
process-local in-memory store admitted only in dev mode: it never reads the
Shield process environment, holds values only after `PutSecret`/`RotateSecret`
in the same process, and selecting it outside dev mode raises
`ConfigurationError`.

`PutSecret.ttl_seconds` and `GetSecret.version` are optional. Omit `ttl_seconds`
to store a secret without expiry, and omit `version` to read the latest one. A
present value must be a whole number from `1` to `2147483647`; any other value,
`0` included, fails with `INVALID_ARGUMENT`. The `ttl_seconds` of the
`revoke_token` policy action follows the same rule.

Shield also rejects a present value of the wrong type, before any write, for
`RotateSecret.invalidate_previous` (a boolean) and for these `SyncProjectPolicy`
fields: `hmac_secret` (a string that meets the
[HMAC secret rules](#configuration); an empty string fails), `permissions`, and
`allowed_tenants` (lists of strings). Omit `hmac_secret` to have Shield generate
a secret.

`PutSecret` logs only the path, the tenant, and the length of the value.
`created_by` is stored with the secret and is not logged.

## Encryption keys

`SHIELD_MASTER_KEY` is a root key. Shield does not encrypt with it directly:
[`derive_purpose_fernet`](../../services/shield/src/contextunity/shield/key_derivation.py)
derives one key per purpose and key version with HKDF-SHA256.

| Purpose | Protects | Key version variable |
|---|---|---|
| `secret-store` | Values in the SQLite secret store | `SHIELD_SECRET_STORE_KEY_VERSION` |
| `session-material` | Project signing keys and project HMAC secrets | `SHIELD_SESSION_MATERIAL_KEY_VERSION` |
| `trace-artifact` | Ciphertext and digest of trace artifacts | `SHIELD_TRACE_ARTIFACT_KEY_VERSION` |

Each version starts at `1`. Shield reads only values of the configured version
and never falls back to another version or to the master key. A stored value
that it cannot decrypt fails with `FAILED_PRECONDITION`.

### Migrate a database encrypted with the master key

Shield cannot read a database whose values are encrypted directly with
`SHIELD_MASTER_KEY`. Such a database requires one migration. Only a Shield
version with purpose keys has the `migrate-legacy-keys` command, so install or
build that version first, but do not start it on the database.

> [!WARNING]
> `migrate-legacy-keys` changes only the Shield database. The caller of
> `Encrypt` stores the trace artifact envelopes. Envelopes encrypted before the
> upgrade to purpose keys become unreadable: `Decrypt` rejects them with
> `INVALID_ARGUMENT`. This includes envelopes that a custom caller created. A
> caller that still needs them must decrypt them before the upgrade.

1. Remove the retired settings from the Shield configuration file (`shield.yml`
   or `shield.toml`), if you use one: `shield_encryption_backend`,
   `shield_encryption_key`, `shield_secret_acl_path`, and
   `shield_audit_log_path`. Shield and its key commands do not load a file with
   an unknown setting. Shield ignores the environment variables of the same names.
2. Install or build the new version.
3. Stop Shield.
4. Back up the database file.
5. Run `contextshield migrate-legacy-keys` from the new version with the same
   `SHIELD_MASTER_KEY` and database that Shield uses.
6. Start the new version.

For the Compose stack, run these commands from the checkout of the new version.
`build` replaces the image that `run` and `up` use; without it, they use the old
image:

```bash
docker compose build shield
docker compose stop shield
docker compose cp shield:/data/shield/shield.db ./shield.db.backup
docker compose run --rm --no-deps shield contextshield migrate-legacy-keys
docker compose up -d shield
```

For systemd hosts, see
[Ansible deployment](../runbooks/ansible-deployment.md#shield-key-migration).

The command re-encrypts all values in one transaction. On failure it changes
nothing, prints `legacy key migration failed.` without the cause, and exits with
code `1`. Possible causes:

- The configuration file has a retired setting.
- `SHIELD_MASTER_KEY` is not the key of the database.
- No value is encrypted with the master key itself: the database is new, or the
  migration is complete.

Migrate before you run any rotation command.

### Rotate one purpose key

The rotation command reads the old key version from the configuration, and
refuses a new version that is not greater. Run it while the configuration still
holds the old version, and change the configuration afterwards:

1. Stop Shield.
2. Back up the database file.
3. Run `contextshield rotate-purpose-key secret-store --to-version 2` (or
   `session-material`) with the unchanged configuration.
4. Set the matching key version variable to the new version.
5. Start Shield.

`docker-compose.yml` does not pass the key version or scan variables to the
`shield` container. For the Compose stack, set them in
`docker-compose.override.yml`, which `docker compose` loads without `-f`:

```bash
docker compose stop shield
docker compose cp shield:/data/shield/shield.db ./shield.db.backup
docker compose run --rm --no-deps shield contextshield rotate-purpose-key secret-store --to-version 2
```

```yaml
services:
  shield:
    environment:
      SHIELD_SECRET_STORE_KEY_VERSION: "2"
```

```bash
docker compose up -d shield
```

Keep this setting. Without it, Shield uses version `1` and cannot read the values.

`rotate-purpose-key trace-artifact` fails, because Shield does not store
artifacts. To rotate that key, change `SHIELD_TRACE_ARTIFACT_KEY_VERSION` and
restart Shield; artifacts of the previous version are unreadable under the new one.

### Rotate the master key

`contextshield rotate-master-key` re-encrypts the Shield database for a new
`SHIELD_MASTER_KEY` and keeps the configured key versions. Trace artifacts stay
bound to the old master key and are unreadable under the new one.

1. Generate a new key:
   `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`.
2. Stop Shield and back up the database file.
3. Run `contextshield rotate-master-key` with the unchanged configuration. At the
   first prompt, press Enter to use the configured key. At the second prompt,
   enter the new key.
4. Set `SHIELD_MASTER_KEY` to the new key.
5. Start Shield.

For the Compose stack, run step 3 as
`docker compose run --rm --no-deps shield contextshield rotate-master-key`, and
set `SHIELD_MASTER_KEY` in `.env` in step 4. That value takes precedence over the
generated `/data/shield/master.key`, which still holds the old key.

## Execution trace artifact protection

`ShieldService.Encrypt` and `ShieldService.Decrypt` call `authorize_trace_artifact_binding` to resolve the tenant and require a `ProjectBound` token for the artifact's project. `TraceArtifactProtector` encrypts the typed request with Fernet and adds a keyed `hmac-sha256` content digest; both keys are derived for the `trace-artifact` purpose. The envelope binds purpose, identity, artifact ID, and key epoch (`shield-trace-artifact-v{version}`); decryption validates these values before returning plaintext.

> [!IMPORTANT]
> Invariant: Trace artifact protection requires a verified tenant and the exact project-bound token; a platform-bound token cannot authorize it.

> [!IMPORTANT]
> Invariant: If the trace artifact protector is unavailable, `Encrypt` and `Decrypt` fail with `FAILED_PRECONDITION`; Shield does not return an unprotected artifact.

## Failure behavior

A failed RPC returns a gRPC status code. An OK response never carries an `error`
field.

| Status | Cause |
|---|---|
| `UNAUTHENTICATED` | Missing, invalid, expired, or revoked token; wrong project admin credentials |
| `PERMISSION_DENIED` | Tenant, project, or permission mismatch; policy widening with an admin token |
| `INVALID_ARGUMENT` | Missing or malformed field, invalid secret path, scan input over the size limit, or an artifact envelope that does not validate |
| `NOT_FOUND` | Unknown, deleted, or expired secret; unknown project or policy |
| `FAILED_PRECONDITION` | Trace artifact protector unavailable, or a stored value that the configured key cannot decrypt |
| `UNAVAILABLE` | Revocation state cannot be read or written during renewal, key rotation, or a revocation action |

A typed handler error also sets the `error-code` trailing metadata, for example
`SHIELD_NOT_FOUND`. A call rejected by the interceptor, or an artifact request
that fails model validation, can carry the status only. For a denial raised in a
handler, the client receives `[SECURITY_ERROR] Security request denied` without
the reason.
[`get_grpc_status_code`](../../packages/core/src/contextunity/core/grpc_error_classification.py)
owns the code mapping.

- Invalid secret paths are rejected before backend access. Secret backend errors do not bypass path and tenant checks.
- Missing `SHIELD_MASTER_KEY` outside dev mode prevents service initialization. In dev mode without a master key, trace artifact protection is unavailable and the related RPCs fail with `FAILED_PRECONDITION`.
- Malformed or mismatched artifact envelopes fail validation and are not returned as plaintext.

## Audit events

`AuditTrail` is an opt-in utility that records structured `AuditEvent` values
through a logger and appends JSON Lines when constructed with a log path. No
Shield RPC handler or `ShieldConfig` setting constructs it.

## Configuration

`ShieldConfig` maps the following environment variables:

| Variable | Default | Current use |
|---|---|---|
| `SHIELD_SECRET_BACKEND` | `sqlite` | Selects the secret backend: `sqlite` (persistent) or `env` (in-memory, dev mode only). |
| `SHIELD_SECRET_DSN` | empty | Declared for the PostgreSQL backend, which is not implemented or selected by the current factory. |
| `SHIELD_DB_PATH` | `data/shield.db` (relative to the working directory) | SQLite database path for Shield PKI data and the SQLite secret backend. The `contextshield` CLI falls back to `/opt/contextunity.shield/data/shield.db` only when the configured value is empty. |
| `SHIELD_MASTER_KEY` | empty | Root key for all [purpose keys](#encryption-keys): a canonical Fernet key (32 bytes, urlsafe base64). Required outside dev mode. |
| `SHIELD_SECRET_STORE_KEY_VERSION` | `1` | Key version of stored secret values. Change it only with `rotate-purpose-key`. |
| `SHIELD_SESSION_MATERIAL_KEY_VERSION` | `1` | Key version of project signing keys and HMAC secrets. Change it only with `rotate-purpose-key`. |
| `SHIELD_TRACE_ARTIFACT_KEY_VERSION` | `1` | Key version of trace artifacts; artifacts of another version are unreadable. |
| `SHIELD_SCAN_MAX_CHARS` | `100000` | Largest accepted combined length of scanned text and context. |
| `SHIELD_SCAN_BLOCK_SEVERITY` | `HIGH` | Lowest finding severity that blocks: `LOW`, `MEDIUM`, `HIGH`, or `CRITICAL`. |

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

The CLI reads project admin tokens and HMAC secrets only from a file or standard
input: `--admin-token-file <path>|-` and `--hmac-secret-file <path>|-`. The input
is one line of printable ASCII. A supplied HMAC secret needs at least 32
characters, at least 10 distinct characters, and a distribution that is not
predictable ([`validate_hmac_secret`](../../services/shield/src/contextunity/shield/db/pki.py)).
`infrastructure/docker/shield-cli.sh` does not forward standard input to the
container, so `-` does not work through it.
