# Secrets Vault & Encryption Engine for ContextShield

> Created: 2026-02-15
> Priority: HIGH
> Status: PENDING

## Goal

Add a **unified Secrets Management + Encryption** subsystem to ContextShield that:
1. Stores, retrieves, rotates, and audits **encrypted secrets** (API keys, DB creds, signing keys)
2. Provides **gRPC API** via the existing `ShieldService` (ContextUnit envelope)
3. Offers a **pluggable backend architecture** (Postgres → Vault → Cloud Secret Manager)
4. Unifies the existing `EncryptionBackend` Protocol (currently in ContextZero) into a single coherent engine

Supersedes / implements:
- `done/high_secrets_encryption_posture.md` (posture plan — was design only)
- `done/high_enterprise_security_controls.md` § "Secret Manager Integration"


## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                         ContextShield                                 │
│                                                                       │
│  secrets/                          ← NEW subsystem                    │
│  ├── backend.py                    ← SecretBackend Protocol           │
│  ├── pg_store.py                   ← PostgreSQL + EncryptionBackend   │
│  ├── vault_store.py                ← HashiCorp Vault backend (opt)    │
│  ├── env_store.py                  ← EnvVar fallback (dev mode)       │
│  ├── factory.py                    ← create_secret_backend()          │
│  ├── models.py                     ← SecretValue, SecretMeta, etc.    │
│  └── acl.py                        ← Per-service secret ACL           │
│                                                                       │
│  encryption/                       ← PROMOTED from ContextZero        │
│  ├── backend.py                    ← EncryptionBackend Protocol (✓)   │
│  ├── aes256.py                     ← EphemeralAES256Backend (✓)       │
│  ├── fernet.py                     ← FernetBackend (✓)               │
│  ├── age.py                        ← AgeBackend (NEW)                │
│  ├── kms_transit.py                ← KMS Transit encrypt/decrypt (NEW)│
│  └── factory.py                    ← create_encryption_backend()      │
│                                                                       │
│  shield.proto (4 new RPCs):                                           │
│    GetSecret / PutSecret / ListSecrets / RotateSecret                 │
│    Encrypt / Decrypt  (general-purpose envelope encryption)           │
└──────────────────────────────────────────────────────────────────────┘
         │                              │
         ▼ (Phase 1)                    ▼ (Phase 3 — optional)
┌─────────────────────┐        ┌─────────────────────┐
│   PostgreSQL         │        │   HashiCorp Vault    │
│   shield_secrets     │        │   KV v2 engine       │
│   (encrypted values) │        │                     │
└─────────────────────┘        └─────────────────────┘
```

### Data Flow

```
Service (e.g. Router)                        ContextShield
─────────────────────                        ──────────────
1. GetSecret("production/openai/api_key")
   ContextUnit { token, payload }  ───gRPC──►  │
                                               ├─ Verify ContextToken
                                               │  (needs "secrets:read")
                                               ├─ Check ACL (service → path)
                                               ├─ Read from SecretBackend
                                               │  (PgStore: SELECT + decrypt)
                                               ├─ Audit log (secret.read)
                                               └─ Return ContextUnit { value }
                                    ◄──────────
```

## Secret Naming Convention

```
<environment>/<system>/<component>/<name>

Examples:
  production/openai/api_key
  production/tenant_a/db/password
  production/ContextBrain/postgres/connection_string
  staging/pink-pony/telegram/bot_token
  production/ContextShield/signing/ed25519_private_key
  production/contextmed/helsi/api_token
```

**Rules:**
- Only lowercase, `/` as separator, no trailing slash
- Max depth: 4 levels
- `<environment>` is enforced by tenant isolation (cannot cross-read)
- `<system>` maps to a ContextUnity service or project name

## Secret Metadata

```python
@dataclass
class SecretMeta:
    """Metadata about a stored secret (no value)."""
    path: str                          # e.g. "production/openai/api_key"
    version: int                       # monotonic version counter
    created_at: datetime               # when this version was created
    updated_at: datetime               # last update timestamp
    expires_at: datetime | None        # optional TTL-based expiration
    created_by: str                    # service/user identity who wrote it
    tenant_id: str                     # tenant isolation
    tags: dict[str, str]               # arbitrary metadata (rotation_policy, etc.)
    encryption_backend: str            # which backend encrypted it (fernet/aes256/age/kms)

@dataclass
class SecretValue(SecretMeta):
    """Full secret including decrypted value."""
    value: str                         # decrypted plaintext (NEVER logged)
```

## Phase 1 — Secret Backend Protocol + Postgres Store (~3 days)

### 1.1 SecretBackend Protocol

```python
# ContextShield/secrets/backend.py
from typing import Protocol

class SecretBackend(Protocol):
    """Pluggable secret storage backend."""

    async def get(self, path: str, *, version: int = 0, tenant_id: str = "") -> SecretValue | None:
        """Get a secret. version=0 means latest."""
        ...

    async def put(
        self,
        path: str,
        value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        tags: dict[str, str] | None = None,
        ttl_seconds: int = 0,
    ) -> SecretMeta:
        """Store or update a secret. Returns metadata with new version."""
        ...

    async def list(self, prefix: str = "", *, tenant_id: str = "") -> list[SecretMeta]:
        """List secrets (metadata only, no values)."""
        ...

    async def rotate(
        self,
        path: str,
        new_value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        invalidate_previous: bool = False,
    ) -> tuple[int, int]:
        """Rotate a secret. Returns (old_version, new_version)."""
        ...

    async def delete(self, path: str, *, version: int = 0, tenant_id: str = "") -> bool:
        """Soft-delete a secret (or specific version). Returns success."""
        ...

    async def history(self, path: str, *, tenant_id: str = "", limit: int = 10) -> list[SecretMeta]:
        """Get version history for a secret."""
        ...
```

### 1.2 PostgreSQL Schema

```sql
-- In ContextShield's database (or shared Brain postgres with schema isolation)
CREATE SCHEMA IF NOT EXISTS shield;

CREATE TABLE shield.secrets (
    id              BIGSERIAL PRIMARY KEY,
    path            TEXT NOT NULL,              -- "production/openai/api_key"
    version         INTEGER NOT NULL DEFAULT 1,
    value_encrypted BYTEA NOT NULL,             -- encrypted by EncryptionBackend
    encryption_kid  TEXT NOT NULL,              -- which key ID was used
    encryption_algo TEXT NOT NULL DEFAULT 'fernet', -- fernet/aes256/age/kms_transit
    tenant_id       TEXT NOT NULL DEFAULT 'default',
    created_by      TEXT NOT NULL DEFAULT '',
    tags            JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at      TIMESTAMPTZ,               -- NULL = no expiry
    deleted_at      TIMESTAMPTZ,               -- soft delete
    UNIQUE (path, version, tenant_id)
);

CREATE INDEX idx_secrets_path_tenant ON shield.secrets(path, tenant_id) WHERE deleted_at IS NULL;
CREATE INDEX idx_secrets_expires ON shield.secrets(expires_at) WHERE expires_at IS NOT NULL AND deleted_at IS NULL;
```

### 1.3 PgSecretStore Implementation

```python
# ContextShield/secrets/pg_store.py
class PgSecretStore:
    """PostgreSQL-backed secret store with app-level encryption."""

    def __init__(
        self,
        dsn: str,
        encryption: EncryptionBackend,
        encryption_kid: str = "default",
    ) -> None: ...
```

**Key design:**
- Encrypts values **before** INSERT (app-level encryption)
- Postgres has transparent encryption at rest (provider-managed), this is defense-in-depth
- `encryption_kid` tracks which key encrypted the value (supports rotation)
- Soft-delete only — hard-delete requires explicit admin action
- Version counter is per (path, tenant_id) — auto-incremented on put/rotate

### 1.4 EnvSecretStore (Dev Fallback)

```python
# ContextShield/secrets/env_store.py
class EnvSecretStore:
    """Environment variable fallback for development.

    Reads secrets from env vars using the path convention:
    "production/openai/api_key" → PRODUCTION_OPENAI_API_KEY
    """
```

### 1.5 Factory

```python
# ContextShield/secrets/factory.py
def create_secret_backend(config: SecretStoreConfig) -> SecretBackend:
    match config.backend_type:
        case "postgres":
            return PgSecretStore(dsn=config.dsn, encryption=create_encryption_backend(config.encryption))
        case "vault":
            return VaultSecretStore(url=config.vault_url, token=config.vault_token)
        case "env":
            return EnvSecretStore()
        case _:
            raise ValueError(f"Unknown secret backend: {config.backend_type}")
```

### 1.6 Files to Create

| File | LOC | Description |
|------|-----|-------------|
| `secrets/__init__.py` | ~20 | Exports |
| `secrets/backend.py` | ~60 | SecretBackend Protocol |
| `secrets/models.py` | ~60 | SecretValue, SecretMeta, SecretStoreConfig |
| `secrets/pg_store.py` | ~200 | PostgreSQL implementation |
| `secrets/env_store.py` | ~60 | Env var fallback |
| `secrets/factory.py` | ~40 | Factory function |
| `secrets/acl.py` | ~80 | Per-service access control rules |
| `tests/test_secrets_pg.py` | ~200 | PgSecretStore tests |
| `tests/test_secrets_env.py` | ~60 | EnvSecretStore tests |
| **Total Phase 1** | **~780** | |

---

## Phase 2 — Encryption Engine Promotion (~2 days)

### Problem

`EncryptionBackend` Protocol + backends (AES-256, Fernet, Plaintext) live in `ContextZero.masking.encryption`.
That's fine for PII masking, but the **Secrets Vault** needs the same backends for encrypting stored values.
We need a way for both subsystems to share the same encryption primitives.

### Solution: Shared Protocol, Two Consumers

The `EncryptionBackend` Protocol stays in ContextZero (it's the canonical owner), but Shield
imports and extends it. No code duplication:

```
ContextZero.masking.encryption    →  EncryptionBackend Protocol (canonical)
                                      EphemeralAES256Backend
                                      FernetBackend
                                      PlaintextBackend

ContextShield.encryption          →  NEW: AgeBackend
                                      NEW: KmsTransitBackend
                                      NEW: create_encryption_backend() factory
                                      Re-exports all backends from ContextZero
```

### 2.1 AgeBackend (NEW)

The [age](https://age-encryption.org/) encryption tool — modern replacement for GPG:

```python
# ContextShield/encryption/age.py
class AgeBackend:
    """age (Actually Good Encryption) backend.

    Uses age X25519 key pairs for encrypting secrets at rest.
    Simpler than GPG, no key server, no web-of-trust.

    Key features:
    - X25519 key pairs (modern, audited by Filippo Valsorda)
    - Optional passphrase-based keys (scrypt)
    - Composable: encrypt to multiple recipients
    - Small, audited codebase (pyrage Python binding)

    Usage:
        from pyrage import x25519
        identity = x25519.Identity.generate()
        backend = AgeBackend(identity=identity)
    """

    def __init__(self, *, identity_path: str | None = None, recipients: list[str] | None = None) -> None:
        ...

    def encrypt(self, plaintext: str) -> bytes: ...
    def decrypt(self, ciphertext: bytes) -> str: ...
```

**Why age over GPG:**
- ✅ Zero config — no GPG keyring, no agent
- ✅ Modern crypto (X25519 + ChaCha20-Poly1305)
- ✅ Audited, single-purpose tool
- ✅ Python bindings via `pyrage`
- ✅ Composable recipients (team key rotation)

### 2.2 KmsTransitBackend (NEW)

```python
# ContextShield/encryption/kms_transit.py
class KmsTransitBackend:
    """Google Cloud KMS Transit encryption for secrets at rest.

    Does NOT store keys locally — KMS handles key material.
    Envelope encryption pattern:
    1. Generate local DEK (Data Encryption Key)
    2. Encrypt plaintext with DEK (AES-256-GCM)
    3. Encrypt DEK with KMS (wrapped DEK)
    4. Store: wrapped_DEK + ciphertext

    Decryption:
    1. Unwrap DEK via KMS API
    2. Decrypt ciphertext with DEK
    """
```

### 2.3 Encryption Factory

```python
# ContextShield/encryption/factory.py
def create_encryption_backend(config: EncryptionConfig) -> EncryptionBackend:
    match config.backend:
        case "aes256":
            return EphemeralAES256Backend(key_ttl_seconds=config.key_ttl_seconds)
        case "fernet":
            return FernetBackend(key=config.encryption_key)
        case "age":
            return AgeBackend(identity_path=config.age_identity_path)
        case "kms_transit":
            return KmsTransitBackend(key_resource=config.kms_key_resource)
        case "plaintext":
            return PlaintextBackend()
        case _:
            raise ValueError(f"Unknown encryption backend: {config.backend}")
```

### 2.4 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `encryption/__init__.py` | ~30 | Exports (re-export Zero + new backends) |
| `encryption/age.py` | ~100 | AgeBackend |
| `encryption/kms_transit.py` | ~120 | KMS Transit (envelope encryption) |
| `encryption/factory.py` | ~40 | Factory function |
| `encryption/config.py` | ~40 | EncryptionConfig (Pydantic) |
| `tests/test_encryption_age.py` | ~80 | AgeBackend tests |
| `tests/test_encryption_kms.py` | ~80 | KmsTransitBackend tests (mock) |
| **Total Phase 2** | **~490** | |

---

## Phase 3 — gRPC API (4 new RPCs) (~2 days)

### 3.1 Proto Additions to `shield.proto`

```protobuf
// =====================================================
// Secret Management RPCs
// =====================================================
// All operations require ContextToken with appropriate
// "secrets:read" or "secrets:write" permission.
// Secret values are NEVER logged or traced.
// =====================================================

// GetSecret — Read a secret value by path
// Request payload:
//   { path: string, version?: int, tenant_id?: string }
// Response payload:
//   { path, value, version, created_at, expires_at, tags, encryption_backend }
// Errors: NOT_FOUND, PERMISSION_DENIED, EXPIRED
rpc GetSecret(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// PutSecret — Store or update a secret
// Request payload:
//   { path: string, value: string, tags?: {}, ttl_seconds?: int, tenant_id?: string }
// Response payload:
//   { path, version, created_at, expires_at }
// Errors: PERMISSION_DENIED, VALIDATION_ERROR
rpc PutSecret(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// ListSecrets — List secret paths and metadata (NO values)
// Request payload:
//   { prefix?: string, tenant_id?: string }
// Response payload:
//   { secrets: [{ path, version, created_at, expires_at, tags }] }
rpc ListSecrets(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// RotateSecret — Create new version, optionally invalidate old
// Request payload:
//   { path: string, new_value: string, invalidate_previous?: bool, tenant_id?: string }
// Response payload:
//   { path, old_version, new_version, created_at }
rpc RotateSecret(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// =====================================================
// General-Purpose Encryption RPCs
// =====================================================
// Allows any service to encrypt/decrypt arbitrary data
// using Shield's encryption backends WITHOUT accessing
// secret store.
// =====================================================

// Encrypt — Encrypt arbitrary data
// Request payload:
//   { plaintext: string, backend?: "fernet"|"aes256"|"age"|"kms_transit" }
// Response payload:
//   { ciphertext_b64: string, encryption_kid: string, algorithm: string }
rpc Encrypt(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);

// Decrypt — Decrypt data encrypted by Shield
// Request payload:
//   { ciphertext_b64: string }
// Response payload:
//   { plaintext: string }
rpc Decrypt(ContextCore.ContextUnit) returns (ContextCore.ContextUnit);
```

### 3.2 gRPC Handler

```python
# ContextShield/service/handlers/secrets.py
class SecretsHandler:
    """gRPC handler for secret management RPCs."""

    def __init__(self, secret_backend: SecretBackend, audit: AuditTrail) -> None: ...

    async def handle_get_secret(self, unit: ContextUnit) -> ContextUnit: ...
    async def handle_put_secret(self, unit: ContextUnit) -> ContextUnit: ...
    async def handle_list_secrets(self, unit: ContextUnit) -> ContextUnit: ...
    async def handle_rotate_secret(self, unit: ContextUnit) -> ContextUnit: ...
```

### 3.3 Audit Events (New Types)

```python
class AuditEventType(str, Enum):
    # ... existing events ...

    # NEW — Secret operations
    SECRET_READ = "secret.read"
    SECRET_WRITE = "secret.write"
    SECRET_ROTATE = "secret.rotate"
    SECRET_DELETE = "secret.delete"
    SECRET_LIST = "secret.list"
    SECRET_EXPIRED = "secret.expired"
    SECRET_ACCESS_DENIED = "secret.access_denied"

    # NEW — Encryption operations
    ENCRYPT = "encrypt"
    DECRYPT = "decrypt"
```

### 3.4 ContextCore SDK Extension

```python
# ContextCore/sdk.py — new client method
class ShieldClient:
    """ContextShield gRPC client."""

    async def get_secret(self, path: str, *, version: int = 0) -> SecretValue | None: ...
    async def put_secret(self, path: str, value: str, **kwargs) -> SecretMeta: ...
    async def list_secrets(self, prefix: str = "") -> list[SecretMeta]: ...
    async def rotate_secret(self, path: str, new_value: str) -> tuple[int, int]: ...
    async def encrypt(self, plaintext: str, backend: str = "fernet") -> str: ...
    async def decrypt(self, ciphertext_b64: str) -> str: ...
```

### 3.5 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `service/handlers/secrets.py` | ~200 | gRPC handlers for 6 new RPCs |
| `service/server.py` (modify) | ~30 | Register new handlers |
| Update `shield.proto` | ~50 | 6 new RPC definitions + comments |
| `ContextCore/sdk.py` (modify) | ~60 | ShieldClient new methods |
| `tests/test_grpc_secrets.py` | ~150 | gRPC integration tests |
| **Total Phase 3** | **~490** | |

---

## Phase 4 — ACL & Tenant Isolation (~1 day)

### 4.1 Per-Service Secret ACL

```python
# ContextShield/secrets/acl.py
class SecretACL:
    """Access control for secrets based on ContextToken.

    Rules:
    1. Token MUST have "secrets:read" or "secrets:write" permission
    2. Token's allowed_tenants MUST include the secret's tenant_id
    3. Service identity (agent_id) MUST be in the allowlist for the path prefix

    Example ACL config:
        acl:
          - prefix: "production/openai/"
            allowed_services: ["ContextRouter", "dispatcher-agent"]
          - prefix: "production/tenant_a/db/"
            allowed_services: ["ContextCommerce", "ContextBrain"]
          - prefix: "production/*/telegram/"
            allowed_services: ["pink-pony-bot"]
    """

    def check(self, token: ContextToken, path: str) -> bool: ...
```

### 4.2 Secret Rotation Policy

```python
# ContextShield/secrets/rotation.py
@dataclass
class RotationPolicy:
    """Automatic rotation rules per secret path pattern."""
    path_pattern: str           # glob: "production/*/db/*"
    max_age_days: int           # rotate if older than N days
    notification_days: int      # warn N days before max_age
    auto_rotate: bool           # if True, call rotation handler automatically
```

---

## Phase 5 — HashiCorp Vault Backend (Optional, ~2 days)

```python
# ContextShield/secrets/vault_store.py
class VaultSecretStore:
    """HashiCorp Vault KV v2 backend.

    Uses hvac (Python Vault SDK) for:
    - KV Secrets Engine v2 (versioned secrets)
    - AppRole auth (service-to-service)
    - Transit engine (envelope encryption)

    Only imported when hvac is installed.
    """

    def __init__(self, url: str, *, token: str = "", role_id: str = "", secret_id: str = "") -> None:
        import hvac
        self._client = hvac.Client(url=url, token=token)
        ...
```

Vault backend is **optional** — the factory selects it only when
`SECRET_STORE_BACKEND=vault` and `hvac` is installed.

---

## Configuration

### New Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SHIELD_SECRET_BACKEND` | `env` | Backend: `env`, `postgres`, `vault` |
| `SHIELD_SECRET_DSN` | — | PostgreSQL DSN for PgSecretStore |
| `SHIELD_ENCRYPTION_BACKEND` | `fernet` | Encryption: `fernet`, `aes256`, `age`, `kms_transit`, `plaintext` |
| `SHIELD_ENCRYPTION_KEY` | — | Fernet key (base64) |
| `SHIELD_AGE_IDENTITY_PATH` | — | Path to age identity file |
| `SHIELD_KMS_TRANSIT_KEY` | — | KMS Transit key resource |
| `SHIELD_VAULT_URL` | — | Vault server URL |
| `SHIELD_VAULT_TOKEN` | — | Vault token (dev only) |
| `SHIELD_VAULT_ROLE_ID` | — | Vault AppRole role_id |
| `SHIELD_VAULT_SECRET_ID` | — | Vault AppRole secret_id |
| `SHIELD_SECRET_ACL_PATH` | — | Path to ACL config YAML |

### Config Model

```python
# ContextShield/secrets/models.py
class SecretStoreConfig(BaseModel):
    """Configuration for the Secret Store subsystem."""

    backend_type: str = Field(default="env", description="Secret backend: env, postgres, vault")
    dsn: str = Field(default="", description="PostgreSQL DSN for postgres backend")

    # Encryption for at-rest values
    encryption: EncryptionConfig = Field(default_factory=EncryptionConfig)

    # Vault (optional)
    vault_url: str = Field(default="", description="Vault server URL")
    vault_token: str = Field(default="", description="Vault token (dev only)")
    vault_role_id: str = Field(default="", description="Vault AppRole role_id")
    vault_secret_id: str = Field(default="", description="Vault AppRole secret_id")

    # ACL
    acl_path: str = Field(default="", description="Path to ACL config YAML")

class EncryptionConfig(BaseModel):
    backend: str = Field(default="fernet", description="fernet | aes256 | age | kms_transit | plaintext")
    encryption_key: str = Field(default="", description="Fernet key")
    key_ttl_seconds: int = Field(default=3600, description="Key rotation TTL for AES256")
    age_identity_path: str = Field(default="", description="Path to age identity file")
    kms_key_resource: str = Field(default="", description="KMS Transit key resource")
```

---

## Master Key Trust Chain

All secrets in Shield are encrypted before being stored in PostgreSQL.
The encryption key itself — the **Master Key** — is the ONE secret that
cannot live inside Shield. It must come from outside the system.

```
SHIELD_ENCRYPTION_KEY  (env var / KMS / Kubernetes Secret)
       │
       ▼  "Root of Trust" — the only secret outside Shield
┌─────────────────────────────────────────────────────┐
│  EncryptionBackend (Fernet / AES-256 / age)         │
│  Uses Master Key to encrypt/decrypt all values      │
└────────────────┬────────────────────────────────────┘
                 │
                 ▼
┌─────────────────────────────────────────────────────┐
│  PgSecretStore (PostgreSQL — shield.secrets table)  │
│                                                     │
│  tenants/contextmed/signing_key      → 0x8A3F... (bytea) │
│  tenants/tenant_a/signing_key  → 0xC1D2... (bytea) │
│  production/openai/api_key     → 0x7B9E... (bytea) │
│                                                     │
│  All values encrypted at app level before INSERT    │
└─────────────────────────────────────────────────────┘
```

### Master Key Format

The Master Key is **NOT an arbitrary password**. It must be a cryptographically
generated key in a format specific to the chosen encryption backend:

| Backend | Format | Generation |
|---|---|---|
| **Fernet** (default) | URL-safe base64, exactly 32 bytes (44 chars) | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| **age** | X25519 identity string (`AGE-SECRET-KEY-1...`) | `age-keygen` or `python -m ContextShield master-keygen --backend age` |
| **KMS Transit** | KMS key resource name (not a raw key) | Created in Cloud Console / Terraform |

```bash
# Generate Master Key via contextctl (recommended):
python -m ContextShield master-keygen
# → SHIELD_ENCRYPTION_KEY=ZTN0cklzMzJieXRlc0tleUZvckZlcm5ldA==

# Or directly via Python:
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

> ⚠️ **`SHIELD_ENCRYPTION_KEY=my-password-123` will FAIL.**
> Fernet requires exactly 32 url-safe base64-encoded bytes — not a human-readable password.

### Where the Master Key comes from

| Environment | Source |
|---|---|
| **Dev** | `SHIELD_ENCRYPTION_KEY=...` in `.env` file (generated once via `master-keygen`) |
| **Staging** | Kubernetes Secret → mounted as env var |
| **Production** | Google Cloud KMS / AWS KMS — Shield calls KMS at startup to unwrap |

> **If the Master Key is lost, all encrypted secrets in PostgreSQL become unrecoverable.**
> Backup the Master Key separately from the database.

---

## Key Distribution: Redis Pub/Sub

Brain, Worker, and Commerce need **public keys** to verify tokens.
These are distributed via Redis — no restarts needed for rotation.

```
Shield (key owner)                     Redis                          Brain/Worker
──────────────────                     ─────                          ───────────
1. Generate/store keypair
   in PgSecretStore
2. Publish public key  ───────►  contextunity:keys:<tenant>:pub
                                 contextunity:keys:_index  ───────►  3. Subscribe / poll
                                                                     4. Update in-memory
                                                                        key cache
                                                                     5. Verify tokens
                                                                        using cached key
```

### Redis key schema

```
contextunity:keys:contextmed:pub       → PEM-encoded public key
contextunity:keys:tenant_a:pub   → PEM-encoded public key
contextunity:keys:_index         → JSON set of all tenant IDs with keys
contextunity:keys:_version       → monotonic counter (incremented on any change)
```

Services poll `_version` periodically (e.g. every 30s). If it changed,
they reload the keys they need. Public keys are NOT secret — no encryption needed in Redis.

---

## Restart Matrix: What Happens When Keys Change

### Master Key Rotation (SHIELD_ENCRYPTION_KEY changed)

| Service | Restart? | Why |
|---------|----------|-----|
| **Shield** | ✅ YES + migration | Must re-encrypt all values in Postgres: old key → new key |
| Router | ❌ NO | Doesn't know about master key. Gets signing keys from Shield via gRPC |
| Brain | ❌ NO | Holds public keys from Redis. Master key is irrelevant |
| Worker | ❌ NO | Same as Brain |

### Signing Key Rotation (per-tenant key rotated)

| Service | Restart? | Why |
|---------|----------|-----|
| Shield | ❌ NO | Writes new keypair to Postgres, publishes new pub key to Redis |
| Router | ❌ NO | Gets new signing key from Shield on next request (or cache TTL) |
| Brain | ❌ NO | Picks up new public key from Redis automatically |
| Worker | ❌ NO | Same as Brain |

**Zero-downtime rotation** — no service restarts in either scenario (except Shield itself for master key migration).

---

## contextctl CLI Extensions

```bash
# Secret management via CLI
python -m ContextShield secret get production/openai/api_key
python -m ContextShield secret put production/openai/api_key --value "sk-..."
python -m ContextShield secret list --prefix production/
python -m ContextShield secret rotate production/openai/api_key --new-value "sk-new..."
python -m ContextShield secret history production/openai/api_key

# Encryption utilities
python -m ContextShield encrypt --input "sensitive data" --backend fernet
python -m ContextShield decrypt --input "gAAAAA..."

# Age key management
python -m ContextShield age keygen --out keys/shield.age
python -m ContextShield age recipients --identity keys/shield.age
```

---

## Dependency Policy

| Package | Phase | Required | Notes |
|---------|-------|----------|-------|
| `asyncpg` | 1 | Yes (postgres backend) | Already used by Brain |
| `cryptography` | 1 | Yes | Already a Shield dep |
| `pyrage` | 2 | Optional | age encryption, ~200KB |
| `google-cloud-kms` | 2 | Optional | KMS Transit, enterprise only |
| `hvac` | 5 | Optional | Vault SDK, enterprise only |
| `pyyaml` | 4 | Optional | ACL config parsing |

---

## Phase 6 — Per-Tenant Trace Encryption + Key Rotation Lifecycle (~4 days)

### Problem

Currently `agent_traces.tool_calls` is stored as **plaintext JSONB** in Brain's PostgreSQL.
Anyone with database access or ContextView access can read full tool arguments, results,
and potentially PII / API keys from any tenant.

### 6.1 Schema Migration: Encrypted Trace Fields

```sql
-- Add encrypted column, keep summary for ContextView
ALTER TABLE agent_traces
    ADD COLUMN tool_calls_encrypted BYTEA,
    ADD COLUMN tool_calls_summary   JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN encryption_kid       TEXT;

-- tool_calls_summary example (safe for ContextView):
-- [{"name": "search", "status": "ok", "timing_ms": 230}]
-- tool_calls_encrypted: full JSON encrypted with tenant's key
```

### 6.2 Encryption Flow (Write Path)

```
Router executes graph for tenant "contextmed"
  ↓
  tool_calls = [{"name": "search", "args": {"query": "patient..."}, "result": "..."}]
  ↓
  tool_calls_summary = [{"name": "search", "status": "ok", "timing_ms": 230}]
  ↓
  Shield.Encrypt(json.dumps(tool_calls), tenant_id="contextmed")
  ↓  Shield uses contextmed's per-tenant encryption key
  tool_calls_encrypted = 0xA3B7C1...
  ↓
  Brain.LogTrace(tool_calls_summary=..., tool_calls_encrypted=..., encryption_kid="contextmed-v2")
```

### 6.3 Decryption Flow (Read Path — ContextView)

```
ContextView                          Shield
───────────                          ──────
1. User logs in as contextmed admin
2. GET /traces/?tenant_id=contextmed
3. SELECT tool_calls_encrypted,
          tool_calls_summary,
          encryption_kid
   FROM agent_traces
   WHERE tenant_id = 'contextmed'

For each trace:
4. Show tool_calls_summary immediately  ← no decryption needed, fast
5. User clicks "Show Details" on a trace
6. Decrypt(blob, kid)  ────────────────►  7. Verify token (tenant=contextmed) ✅
                                          8. Lookup key by kid
                                          9. Decrypt
10. Show full tool_calls  ◄──────────────  ← plaintext

Platform Admin (not contextmed tenant):
5. Clicks "Show Details"  → "🔒 Encrypted — only tenant admin can view"
```

### 6.4 ContextView Authentication

```python
# ContextView/auth/models.py
class ViewUser:
    """ContextView dashboard user."""
    email: str
    tenant_ids: list[str]    # tenants this user can access
    role: Literal["tenant_admin", "platform_admin"]

# ContextView/auth/middleware.py
class TenantAuthMiddleware:
    """Restrict trace detail access to authorized tenants."""
    def check_access(self, user: ViewUser, tenant_id: str, action: str) -> bool:
        if user.role == "platform_admin":
            return action == "view_summary"  # can't decrypt
        return tenant_id in user.tenant_ids
```

### 6.5 BYOK (Bring Your Own Key)

Tenant admin can upload their own signing/encryption key:

```bash
# Via CLI:
python -m ContextShield tenant upload-key contextmed --private-key my-key.pem

# Via ContextView UI:
#   Settings → Security → Upload Private Key (PEM)
#   Shield stores it encrypted in PgSecretStore
```

After upload:
- Shield stores the key as `tenants/contextmed/signing_key_v{N}` (encrypted with Master Key)
- Old key (if exists) transitions to `decrypt-only` status
- Public key is published to Redis
- New traces are encrypted with the new key

### 6.6 Full Key Rotation Lifecycle (Temporal Workflow)

```python
# ContextWorker/workflows/key_rotation.py
class RotateTenantKeyWorkflow:
    """Full key rotation with background re-encryption.

    Steps:
    1. Shield: generate new key_v2, mark v1 as decrypt-only
    2. Shield: publish new public key to Redis
    3. Worker: re-encrypt all old traces from v1 → v2
    4. Shield: destroy v1 after all data migrated
    """
```

```
Timeline:
─────────────────────────────────────────────────────────────────
t=0   key_v1 = active

t=1   Admin triggers rotation
      key_v1 = decrypt-only,  key_v2 = active
      New traces → encrypted with v2
      Old traces → still readable via v1

t=2   Temporal workflow starts: ReEncryptTracesActivity
      For each trace WHERE encryption_kid = 'contextmed-v1':
        Shield.Decrypt(blob, kid='contextmed-v1')
        Shield.Encrypt(plaintext, kid='contextmed-v2')
        UPDATE agent_traces SET ... encryption_kid = 'contextmed-v2'
      Progress: 0% → 25% → 50% → 75% → 100%

t=3   All traces re-encrypted
      Shield: DESTROY key_v1 (wiped from PgSecretStore)
      Audit log: "Key contextmed-v1 destroyed after full re-encryption"

      System now has ONLY key_v2
      Rotation complete ✅
─────────────────────────────────────────────────────────────────
```

### 6.7 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `ContextBrain/migrations/0009_encrypted_traces.py` | ~30 | Schema migration |
| `ContextBrain/storage/postgres/store/traces.py` (modify) | ~40 | Write encrypted fields |
| `ContextShield/secrets/rotation.py` | ~80 | Key lifecycle management |
| `ContextWorker/workflows/key_rotation.py` | ~120 | Temporal re-encryption workflow |
| `ContextView/auth/models.py` | ~40 | ViewUser, tenant bindings |
| `ContextView/auth/middleware.py` | ~60 | Tenant access checks |
| `ContextView/views/traces.py` (modify) | ~50 | Decrypt-on-demand for details |
| `tests/test_trace_encryption.py` | ~100 | Round-trip + rotation tests |
| `tests/test_view_auth.py` | ~80 | Tenant isolation tests for View |
| **Total Phase 6** | **~600** | |

> **Cross-reference**: [Flat Memory Phase H](../brain/high_flat_memory_architecture.md) extends the same per-tenant encryption pattern to `agent_experiences.action_data`, `blackboard_records.content`, and `user_facts.fact_value`. The `RotateTenantKeyWorkflow` must re-encrypt these tables alongside `agent_traces`. See Flat Memory §6.2 for schema changes and §6.4 for key lifecycle integration.

---

## Phase 7 — Service Identity & Threat Mitigation (~2 days)

### Problem: "Who Guards the Guards?"

Even with per-tenant encryption, a malicious actor who controls a service's
process can potentially bypass security. Phase 7 addresses the attack surface
by adding **service identity verification**, **permission scoping**, and
**tamper-visible audit alerting**.

### 7.1 Threat Model

| # | Attacker | Access | Can Do | Mitigation | Residual Risk |
|---|---|---|---|---|---|
| T1 | External hacker | Network only | Nothing without valid token | gRPC TLS, ContextToken | Low |
| T2 | Graph developer (tenant code) | Own graph code, no infra | Call tools within their graph | ACL: tenant-scoped token, no direct DB | Low |
| T3 | DBA (database admin) | Full SELECT on Postgres | Read encrypted blobs (cannot decrypt) | App-level encryption | Low — no Master Key |
| T4 | Rogue ContextView code | View process + env vars | Call Shield gRPC | mTLS: View cert ≠ Router cert, scoped perms | Medium |
| T5 | DevOps with server access | env vars + filesystem | Read `SHIELD_ENCRYPTION_KEY` | Cloud KMS (key never in RAM) | Low with KMS |
| T6 | Platform Admin (full control) | Everything: code, infra, env | Everything | Audit trail + organizational controls | **Accepted** — cannot prevent, only detect |

> **T6 is unsolvable in software.** If one person controls all infrastructure,
> no software can prevent access. The only defenses are: audit trails (detection),
> Cloud KMS (key never on your server), and organizational separation of duties.

### 7.2 mTLS Service Identity

Each service gets its own TLS client certificate. Shield verifies **both**
the ContextToken AND the calling service's certificate identity.

```
Service certificates:
  ContextRouter.pem   → identity: "ContextRouter"
  ContextBrain.pem    → identity: "ContextBrain"
  ContextWorker.pem   → identity: "ContextWorker"
  ContextView.pem     → identity: "ContextView"

Shield gRPC interceptor:
  1. Extract client cert CN from TLS handshake
  2. Map CN to service identity
  3. Check: does this service have permission for this RPC?
```

```python
# ContextShield/service/interceptors/identity.py
class ServiceIdentityInterceptor:
    """gRPC interceptor that verifies calling service identity via mTLS.

    Rejects requests where the client certificate identity
    does not match the expected service for the requested operation.
    """

    # Service → allowed operations
    SERVICE_PERMISSIONS = {
        "ContextRouter": {
            "GetSecret",      # read signing keys for token minting
            "Encrypt",        # encrypt tool_calls before Brain write
            "Sign",           # sign tokens
        },
        "ContextView": {
            "Decrypt",        # decrypt traces for authorized tenant admin ONLY
            # NO GetSecret, NO PutSecret, NO Sign
        },
        "ContextWorker": {
            "Decrypt",        # re-encryption workflow
            "Encrypt",        # re-encryption workflow
        },
        "ContextBrain": set(),  # Brain never calls Shield
    }

    def check(self, service_identity: str, rpc_method: str) -> bool:
        allowed = self.SERVICE_PERMISSIONS.get(service_identity, set())
        return rpc_method in allowed
```

### 7.3 Environment Isolation

`SHIELD_ENCRYPTION_KEY` must be available **only to Shield's process**:

```yaml
# docker-compose.yml / Kubernetes manifests
services:
  shield:
    env:
      SHIELD_ENCRYPTION_KEY: "${SHIELD_ENCRYPTION_KEY}"   # ✅ has it

  router:
    env:
      # NO SHIELD_ENCRYPTION_KEY                          # ✅ doesn't have it
      CU_SHIELD_GRPC_URL: "shield:50055"                  # talks via gRPC

  brain:
    env:
      # NO SHIELD_ENCRYPTION_KEY                          # ✅ doesn't have it

  view:
    env:
      # NO SHIELD_ENCRYPTION_KEY                          # ✅ doesn't have it
      CU_SHIELD_GRPC_URL: "shield:50055"                  # talks via gRPC
```

Even if someone adds `import os; os.environ["SHIELD_ENCRYPTION_KEY"]` in View's code,
it returns `None` — the variable doesn't exist in View's process.

### 7.4 Decrypt Request Scoping

Shield's Decrypt RPC accepts an additional `service_context` that limits what
the caller can do:

```python
# Shield Decrypt handler
async def handle_decrypt(self, unit: ContextUnit, service_identity: str) -> ContextUnit:
    tenant_id = unit.payload["tenant_id"]
    # 1. Service identity check
    if service_identity == "ContextView":
        # View can ONLY decrypt traces for a tenant whose admin is logged in
        # Requires a valid ViewUser session token in the request
        view_session = validate_view_session(unit.payload["view_session_token"])
        if tenant_id not in view_session.tenant_ids:
            audit.record(AuditEvent(
                event_type=AuditEventType.SECRET_ACCESS_DENIED,
                details={"reason": "view_user not authorized for tenant", "tenant": tenant_id},
            ))
            raise PermissionDeniedError("Not authorized for this tenant")

    # 2. Decrypt
    ...
```

### 7.5 Anomaly Detection & Alerting

```python
# ContextShield/audit/alerting.py
class AuditAlerter:
    """Monitor audit stream for suspicious patterns."""

    RULES = [
        # Unusual volume: >100 decrypt calls in 5 minutes from one service
        AnomalyRule(
            name="high_decrypt_volume",
            condition="count(event_type='decrypt') > 100 per 5 min per service",
            severity="high",
        ),
        # Service calling RPCs it shouldn't
        AnomalyRule(
            name="unauthorized_rpc_attempt",
            condition="event_type='secret.access_denied'",
            severity="critical",
            action="alert_immediately",
        ),
        # Cross-tenant probe: same service requesting data for many different tenants
        AnomalyRule(
            name="tenant_scanning",
            condition="distinct(tenant_id) > 10 per 10 min per service",
            severity="critical",
        ),
        # Decrypt without prior read (someone crafting requests)
        AnomalyRule(
            name="orphan_decrypt",
            condition="decrypt without matching trace_read in last 60s",
            severity="medium",
        ),
    ]
```

### 7.6 Defense-in-Depth Summary

```
Layer 1: Network          ── gRPC TLS (encrypted in transit)
Layer 2: Identity         ── mTLS client certs (service identity)
Layer 3: Authorization    ── ContextToken + per-service permission map
Layer 4: Tenant Isolation ── ACL checks (service X → tenant Y → path Z)
Layer 5: Encryption       ── Per-tenant keys (app-level encryption at rest)
Layer 6: Key Protection   ── Master Key in env (self-hosted) or KMS (cloud)
Layer 7: Visibility       ── Audit trail + anomaly alerting (detection)
```

Each layer independently reduces risk. Compromising one layer does NOT
give access — the attacker must breach ALL layers simultaneously.

### 7.7 Files to Create/Modify

| File | LOC | Description |
|------|-----|-------------|
| `ContextShield/service/interceptors/identity.py` | ~80 | mTLS service identity verification |
| `ContextShield/service/interceptors/__init__.py` | ~10 | Exports |
| `ContextShield/audit/alerting.py` | ~100 | Anomaly detection rules |
| `ContextShield/service/server.py` (modify) | ~20 | Register identity interceptor |
| `infrastructure/certs/generate_service_certs.sh` | ~40 | Script to generate mTLS certs |
| `tests/test_service_identity.py` | ~80 | Permission matrix tests |
| `tests/test_anomaly_alerting.py` | ~60 | Alerting rule tests |
| **Total Phase 7** | **~390** | |

---

## Summary Table

| Phase | Scope | Effort | Files | LOC |
|-------|-------|--------|-------|-----|
| **1** | SecretBackend Protocol + PgStore + EnvStore | 3 days | 9 | ~780 |
| **2** | Encryption engine (age + KMS Transit) | 2 days | 7 | ~490 |
| **3** | gRPC API (6 RPCs) + SDK client | 2 days | 5 | ~490 |
| **4** | ACL + tenant isolation + rotation policy | 1 day | 3 | ~200 |
| **5** | Vault backend (optional) | 2 days | 2 | ~250 |
| **6** | Per-tenant trace encryption + BYOK + rotation lifecycle | 4 days | 10 | ~600 |
| **7** | Service identity (mTLS) + threat mitigation + audit alerting | 2 days | 7 | ~390 |
| | **TOTAL** | **~16 days** | **43** | **~3200** |

---

## Testing Strategy

### Unit Tests
- SecretBackend Protocol compliance (all backends)
- Encryption round-trip (encrypt → decrypt = original)
- ACL enforcement (allow/deny by service identity and path)
- Version management (put → put → get latest → get v1)
- TTL expiration (expired secrets → NOT_FOUND)
- Soft-delete (delete → list doesn't show → undelete)

### Integration Tests
- gRPC round-trip (PutSecret → GetSecret via protobuf)
- Cross-tenant isolation (tenant A cannot read tenant B secrets)
- Audit trail completeness (every operation produces audit event)
- Key rotation (encrypted with old key → still decryptable)

### Security Tests
- Secret values never appear in logs (structured log interceptor test)
- Secret values never appear in traces (OpenTelemetry span test)
- Deleted secrets are not recoverable via API
- Expired secrets are rejected at gRPC layer

---

## Success Criteria

- [ ] All production secrets stored encrypted in PgSecretStore (not in env vars)
- [ ] gRPC API allows any service to read/write secrets with token-based auth
- [ ] Every secret access is audited (AuditTrail + structured logs)
- [ ] ACL prevents cross-service secret access
- [ ] Secret values NEVER appear in logs, traces, or error messages
- [ ] Rotation creates new version; old version remains readable until TTL/invalidation
- [ ] `contextctl` CLI provides full secret management capability
- [ ] age encryption available as alternative to Fernet/AES-256

## Risks

| Risk | Mitigation |
|------|------------|
| **🟡 EnvSecretStore loses secrets on Shield restart** — Originally CONTEXTMED stored `DATABASE_URL` via `PutSecret` at startup; Router read via `GetSecret` for SQL queries. If Shield restarted, DSN was lost. **Resolved by BiDi Binding (Phase 1 done)**: CONTEXTMED's DSN now stays in CONTEXTMED's process; Router executes SQL via `ToolExecutorStream` bidi callback. Shield's new role: store **platform infrastructure secrets** (OpenAI keys, Redis passwords), NOT client business secrets. See [`unity/high_federated_tool_execution.md`](../unity/high_federated_tool_execution.md). | **Short term**: PgSecretStore (Phase 1) for platform secrets. **Long term**: ✅ BiDi Binding implemented — client DSNs never touch Shield. |
| PostgreSQL as secret store isn't "enterprise enough" | Phase 5 adds Vault backend. PgStore is defense-in-depth (app-level encryption + DB encryption at rest) |
| age library (`pyrage`) stability | Optional dependency, Fernet is the default |
| Complexity creep | Protocol-based design: start with EnvStore (dev), graduate to PgStore (staging), then Vault (prod) |
| Key management for encryption keys | Encryption keys themselves come from env vars (bootstrap), or KMS in enterprise |

## Related Plans

- `done/high_secrets_encryption_posture.md` — predecessed by this plan
- `done/high_enterprise_security_controls.md` — § B. Secret Manager
- `done/core_shield_split.md` — signing backend architecture (pattern reuse)
- `high_rust_pyo3_performance_core.md` — Rust-accelerated crypto (future)
