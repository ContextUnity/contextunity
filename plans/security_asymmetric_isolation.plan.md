---
name: Per-Project Signing & Token Isolation
overview: |
  Перехід від God Key до per-project секретів.
  Open Source: CU_PROJECT_SECRET → HMAC (stdlib, zero deps).
  Enterprise: CONTEXTSHIELD_GRPC_URL → Shield Session Token (Ed25519,
  zero crypto deps in project). Shield issues signed session tokens
  with policy-controlled permissions. Token cached as string,
  auto-refreshed before TTL expiry.
  Composite kid ({project_id}:{key_version}).
  SSH-pattern key binding. Redis encrypted storage (REDIS_SECRET_KEY).
related_plans:
  - plans/unified_project_manifest_66253c21.plan.md
  - plans/shield/done/core_shield_split.md
todos:
  - id: phase-1-core
    content: "Phase 1: Core — remove Unsigned/SIGNING_BACKEND, auto-detect HMAC/Shield, composite kid, rotate CLI"
    status: done
    notes: "signing.py rewritten (AuthBackend, HmacBackend, SessionTokenBackend, get/set/reset_signing_backend singleton). config.py cleaned (SharedSecurityConfig legacy fields removed). interceptors.py updated (EnforcementMode deleted, CU_PROJECT_SECRET fallback). discovery.py Fernet→stdlib HMAC counter-mode. CLI mint.py already correct (hmac + rotate commands). Env vars unified to *_GRPC_URL pattern (CONTEXTROUTER_GRPC_URL, CONTEXTBRAIN_GRPC_URL, etc.) with fallbacks."
  - id: phase-2-sdk
    content: "Phase 2: SDK bootstrap — session token, bundle hash, signing backend"
    status: done
    notes: "SDK clients fixed (BrainClient, WorkerClient, RouterClient pass backend=get_signing_backend()). ProjectBootstrapConfig.get_auth_backend() passes project_id+shield_url. CU_PROJECT_ID removed from env fallbacks. register_and_start() now calls set_signing_backend(backend) after creating backend from config. All env vars unified to *_GRPC_URL."
  - id: phase-3-router
    content: "Phase 3: Router — Redis key registry + encrypted storage + first-reg flow + pubkey rotation"
    status: done
    notes: "discovery.py: _encrypt/_decrypt (HMAC counter-mode, REDIS_SECRET_KEY support), register_project() with project_secret/public_key_b64/public_key_kid, get_project_key() with decrypt, update_project_public_key(), verify_project_owner(). registration.py: bundle.pop('project_secret') → register_project() with encrypted storage. _fetch_public_key_from_shield stub remains (Phase 5 dependency)."
  - id: phase-4-interceptor
    content: "Phase 4: Interceptor per-project verification + kid version check (all services)"
    status: done
    notes: "ServicePermissionInterceptor: shield_url param, _build_verifier_backend() with composite kid parsing → Redis get_project_key() → HmacBackend/Ed25519VerifyBackend. CU_PROJECT_SECRET env fallback for dev/single-project. Kid mismatch auto-refresh from Shield stub (needs Phase 5)."
  - id: phase-5-shield
    content: "Phase 5: Shield — extend existing service with per-project PKI, policy store, session tokens, keygen/rotate/policy CLI, project_keys DB"
    status: done
    notes: "ShieldDB (db.py): SQLite with Fernet-encrypted private keys. Unitary Ed25519Backend handles signature and verification from b64. PKI handler (service/handlers/pki.py): IssueSessionToken, GetProjectPublicKey, RotateProjectKey RPCs. shield.proto: 3 new PKI RPCs. ShieldService wired. 23 PKI tests pass. CLI commands added: project-create, project-list, project-rotate, project-policy."
  - id: phase-6-infra
    content: "Phase 6: Ansible templates + infrastructure (all 7 .env.j2 + project deploys)"
    status: done
    notes: "All 7 service .env.j2 templates updated: removed SECURITY_ENABLED, SECURITY_ENFORCEMENT, SIGNING_BACKEND, SIGNING_SHARED_SECRET, CONTEXTZERO_SECURITY_ENABLED. Added REDIS_SECRET_KEY to Brain/Router/Worker/View. Shield: SHIELD_MASTER_KEY + SHIELD_DB_PATH. Router: CONTEXTSHIELD_GRPC_URL, CONTEXTZERO_GRPC_URL, CONTEXTBRAIN_GRPC_URL. Worker: CONTEXTBRAIN_GRPC_URL. NSZU env.j2 updated with CU_PROJECT_SECRET + CONTEXTROUTER_GRPC_URL."
  - id: phase-7-projects
    content: "Phase 7: Migrate all projects (NSZU, ContextPM, Traverse, PinkPony, Tagrai)"
    status: done
    notes: "All service callers fixed (Commerce, Router, View). NSZU: env.j2 + example.env migrated. ContextView settings.py updated with fallbacks. Infrastructure scripts (start_contextunity_services.sh, project_start_template.sh) migrated. Workshop codegen + compiled template migrated. Commerce test_signals.py migrated. Traverse/PinkPony/Tagrai: verified clean (no legacy env refs). All skills updated (brain_connection, new_project, view_ops, commerce_ops)."
  - id: phase-8-tests
    content: "Phase 8: Tests (core, router, shield, conformance)"
    status: done
    notes: "All legacy code removed: CONTEXT_BRAIN_URL/CONTEXT_ROUTER_URL/CONTEXT_WORKER_URL/CONTEXT_BRAIN_MODE fallbacks deleted from all SDK clients, configs, endpoints, .env.example files. security_enabled toggle removed from Brain/Zero/Router. grpc_utils security logging simplified (always-on). SharedSecurityConfig/shield_status docstrings updated. Shield CLI tests rewritten for project-* commands. Ed25519 test regex fixed. All tests green: 335 passed (root+core), 114 passed (shield). Ruff clean."
  - id: phase-9-docs
    content: "Phase 9: Documentation sweep (fulldocs, website, AGENTS.md, rules, skills, READMEs)"
    status: done
    notes: "All docs updated: AGENTS.md Security section rewritten. All 4 skills updated (brain_connection, new_project, view_ops, commerce_ops). All 4 website docs updated (configuration.md, security-scope.md, deployment.md, contexttoken.md). contextcore-fulldoc.md fully rewritten (Signing, Config sections). contextshield-fulldoc.md and README.md updated (env vars, gRPC URL). contextunity-fulldoc.md recompiled. No legacy SECURITY_ENABLED, SIGNING_BACKEND, SIGNING_SHARED_SECRET, SECURITY_ENFORCEMENT references remain in active code/docs."
isProject: false
---

# Per-Project Signing & Token Isolation

**Related Plans:**
- [Unified Project Manifest](file:///home/oleksii/Projects/contextunity/plans/unified_project_manifest_66253c21.plan.md)
- [Core/Shield Split (done)](file:///home/oleksii/Projects/contextunity/plans/shield/done/core_shield_split.md)

---

### Cross-Plan Dependencies

| This plan's phase | Depends on (Manifest plan) | Nature |
|---|---|---|
| Phase 7: Project migration | Manifest Phase 5 (NSZU pilot) | Same `.env`, bootstrap files |
| Phase 7: Project migration | Manifest Phase 6 (PinkPony/Tagrai) | Same files, must coordinate |

| Manifest plan's phase | Depends on (this plan) | Nature |
|---|---|---|
| Manifest Phase 5: NSZU pilot | This plan Phases 1-4 | NSZU needs per-project signing before bootstrap |

**Execution order:** This plan Phases 1-4 → Manifest Phase 5 → This plan Phase 7 + Manifest Phase 6

---

## 1. Problem & Goal

### Current State — God Key

One `SIGNING_SHARED_SECRET` shared by all projects and services.
Anyone with this secret can forge tokens for any `tenant_id`.
Projects self-declare permissions (no enforcement of what they claim).

### Target State — Per-Project Isolation, Policy-Controlled Permissions

| Mode | Env var | Signing | Permissions | Deps |
|---|---|---|---|---|
| **Open Source** | `CU_PROJECT_SECRET` | HMAC (local, stdlib) | Self-declared by project | None |
| **Enterprise** | `CONTEXTSHIELD_GRPC_URL` | Ed25519 (Shield signs) | **Shield policy controls** | None |
| Both set | ← Enterprise wins | ← Shield signs | ← Shield policy | None |
| Neither | ❌ Startup error | — | — | — |

**Removed:** `SIGNING_BACKEND`, `SECURITY_ENABLED`, `SECURITY_ENFORCEMENT`,
`SIGNING_SHARED_SECRET`, `CONTEXTUNITY_ROUTER_TOKEN`, `UnsignedBackend`,
`EnforcementMode`, `TokenValidationInterceptor`.

**Security always enforced** — no `off`/`warn` modes. Invalid token = `PERMISSION_DENIED`.
Use `REDIS_SECRET_KEY=false` for dev Redis, but signing is always mandatory.

---

## 2. Architectural Decisions

### AD-1: Composite `kid`

Wire format: `kid.payload_b64.signature_b64`

**New kid format:** `{project_id}:{key_version}`

Example: `nszu:hmac-001.eyJ0b2tlbi...Qg==.sig_b64`

Router verification:
1. Split by `.` → extract kid `"nszu:hmac-001"`.
2. Split kid by `:` → `project_id="nszu"`, `key_version="hmac-001"`.
3. Lookup project key from Redis (decrypted with `REDIS_SECRET_KEY`).
4. Verify signature with project-specific backend.
5. Only then decode payload.

### AD-2: SSH-pattern Key Binding

1. First `RegisterManifest` → Router stores project's key material in Redis.
2. Subsequent `RegisterManifest` for same project_id → must match stored key.
3. Different → REJECTED.
4. Reset: `python -m contextcore.cli.rotate <project_id>` (admin).

### AD-3: Redis Encryption + Integrity Protection

All project keys stored in Redis via `discovery.py`.
Encrypted at rest with `REDIS_SECRET_KEY` using encrypt-then-MAC.

```
REDIS_SECRET_KEY=false             # ← No encryption (dev/testing) + WARNING
REDIS_SECRET_KEY=<32 bytes b64>    # ← Encrypt + integrity-protect
```

**Behavior:**
- `REDIS_SECRET_KEY=false` or not set / empty → plaintext storage + log WARNING
- `REDIS_SECRET_KEY=<base64 key>` → encrypt + MAC sensitive fields

> **Note:** Encrypt-then-MAC is standard cryptographic practice. The MAC tag
> provides integrity verification — `_decrypt()` rejects tampered values
> before attempting decryption.

Encryption: HMAC counter-mode keystream + encrypt-then-MAC (stdlib-only, zero deps):
```python
_REDIS_SECRET_KEY = os.environ.get("REDIS_SECRET_KEY", "")
_ENCRYPTION_DISABLED = _REDIS_SECRET_KEY.lower() == "false"

def _should_encrypt() -> bool:
    return bool(_REDIS_SECRET_KEY) and not _ENCRYPTION_DISABLED

def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    """HMAC counter-mode keystream — supports arbitrary length.
    Each 32-byte block = HMAC(key, nonce || counter)."""
    stream = b""
    ctr = 0
    while len(stream) < length:
        stream += hmac.new(key, nonce + ctr.to_bytes(4, "big"), hashlib.sha256).digest()
        ctr += 1
    return stream[:length]

def _encrypt(plaintext: str) -> str:
    if not _should_encrypt():
        return plaintext
    key = base64.b64decode(_REDIS_SECRET_KEY)
    nonce = os.urandom(16)
    data = plaintext.encode()

    # Derive separate keys for encryption and MAC
    enc_key = hmac.new(key, b"encrypt" + nonce, hashlib.sha256).digest()
    mac_key = hmac.new(key, b"mac" + nonce, hashlib.sha256).digest()

    # Encrypt
    ks = _keystream(enc_key, nonce, len(data))
    ct = bytes(a ^ b for a, b in zip(data, ks))

    # MAC over nonce + ciphertext (encrypt-then-MAC)
    tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()

    return "enc:" + base64.b64encode(nonce + ct + tag).decode()

def _decrypt(ciphertext: str) -> str:
    if not ciphertext.startswith("enc:"):
        return ciphertext  # Plaintext (dev or legacy)
    key = base64.b64decode(_REDIS_SECRET_KEY)
    raw = base64.b64decode(ciphertext[4:])
    nonce, ct, tag = raw[:16], raw[16:-32], raw[-32:]

    # Verify MAC FIRST (before decryption)
    mac_key = hmac.new(key, b"mac" + nonce, hashlib.sha256).digest()
    expected_tag = hmac.new(mac_key, nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError(
            "Redis integrity check failed — stored value was tampered. "
            "Project key binding may be compromised."
        )

    # Decrypt only after MAC verification passes
    enc_key = hmac.new(key, b"encrypt" + nonce, hashlib.sha256).digest()
    ks = _keystream(enc_key, nonce, len(ct))
    return bytes(a ^ b for a, b in zip(ct, ks)).decode()
```

**Startup log:**
```python
if _should_encrypt():
    logger.info("Redis encryption + integrity protection enabled")
else:
    logger.warning(
        "REDIS_SECRET_KEY not set (or 'false'). Project secrets stored UNENCRYPTED in Redis. "
        "Set REDIS_SECRET_KEY=<base64 key> for production use."
    )
```

### AD-4: Registration RPCs — Verification Without Per-Project Interceptor

Registration RPCs (`RegisterManifest`, `RegisterTools`, `DeregisterTools`)
bypass the **standard per-project interceptor** (which looks up project keys
from Redis). This is necessary because during first registration the project
key is not yet stored.

However, registration RPCs are **NOT unverified**. Token claims used for
security decisions (tenant binding, permissions, ownership) must be
cryptographically verified before being trusted.

**First registration (project key not yet in Redis):**

- **HMAC mode:** Registration bundle includes `project_secret`. Router uses
  this secret to verify the token signature embedded in gRPC metadata
  **during the registration RPC itself**. If verification passes, Router
  stores the secret in Redis for future use.
- **Enterprise mode:** Token is already signed by Shield (Ed25519). Router
  fetches Shield's public key via `GetProjectPublicKey()` and verifies
  the token before processing registration claims.

**Subsequent registration (project key already in Redis):**

- Standard per-project verification: Router loads the stored key from Redis,
  verifies token signature, then processes registration.
- SSH-pattern binding: key material must match what's stored.

**Hard rule:** 
1. `parse_token_string()` must NEVER be used for security decisions (interceptors, registration, permission checks). It is strictly for unsafe/descriptive parsing (e.g., logging or error messages).
2. The registration handler, interceptor, and any authorization logic must use `verify_token_string()` or `extract_and_verify_token_from_grpc_metadata(...)`.

**New API additions:**
- `verify_token_string(token_str, verifier_key) -> ContextToken`
- `extract_and_verify_token_from_grpc_metadata(context, verifier_key) -> ContextToken`

This ensures that:
- Extracting the token also enforces verification in one step.
- Registration RPCs can bypass the standard service interceptor, but they CANNOT bypass the cryptographic verification of the bootstrap identity.

> **Design note: chicken-and-egg problem.** During first registration,
> Router cannot do standard per-project verification because the key isn't
> stored yet. The solution is to verify using credentials that arrive WITH
> the registration request (bundle secret or Shield token), not to skip
> verification entirely. This preserves the SSH-pattern trust model while
> ensuring no unverified claims reach authorization logic.

### AD-5: Two Signing Models

#### Open Source — HMAC (Project Signs Locally)

```
.env: CU_PROJECT_SECRET=<32 bytes base64>
Deps: none (stdlib)

1. SDK reads CU_PROJECT_SECRET → HmacBackend(project_secret=...)
2. SDK creates ContextToken → signs locally → composite kid
3. Every gRPC call: signed token in metadata
4. Router: reads HMAC secret from Redis → verifies

Project self-declares permissions in token. Router enforces via
rpc_permission_map. If token claims unauthorized permission → REJECTED.
```

#### Enterprise — Shield Session Token (Shield Signs, Controls Permissions)

```
.env: 
  CU_PROJECT_SECRET=<32 bytes base64>           # Used as bootstrap secret
  CONTEXTSHIELD_GRPC_URL=shield.internal:50054  # Triggers Shield flow
Deps: none (!)

1. SDK detects CONTEXTSHIELD_GRPC_URL & CU_PROJECT_SECRET → Enterprise mode
2. SDK → Shield gRPC: IssueSessionToken(project_id)
   - Authenticated using HMAC(CU_PROJECT_SECRET)
3. Shield:
   a. Verifies HMAC against Redis/KMS project_secret
   b. Looks up project policy (permissions, tenants, TTL)
   c. Creates ContextToken with POLICY-controlled fields
   d. Signs with Ed25519 private key from PKI
   e. Returns signed token STRING
4. SDK caches the TOKEN STRING
5. Every gRPC call: 
   - AuthMetadataPlugin checks token expiration (Lazy Refresh)
   - If TTL < 5 mins → synchronously calls IssueSessionToken for a new token
   - Attaches cached/new session token in metadata
6. Router: reads Ed25519 public key from Redis → verifies

Project does NOT decide permissions. Shield policy decides.
Authentication to Shield is strictly zero-trust via HMAC bootstrap secret.
Lazy Refresh guarantees fork-safety (works securely in Gunicorn/Uvicorn pre-fork).
```

**What's in project memory:**
- HMAC: `CU_PROJECT_SECRET` (used for local token signing)
- Enterprise: `CU_PROJECT_SECRET` (used ONLY for Shield authentication/token refresh)
  + cached session token string

**What's in Router/service memory (per project):**
- HMAC: project HMAC secret (for token verification)
- Enterprise: Ed25519 public key ONLY (for token verification).
  Bootstrap secret **never** crosses into Router.

> **Trust boundaries (Enterprise):**
> `Project ↔ Shield` = bootstrap HMAC secret.
> `Shield → Project` = signed Ed25519 session token.
> `Project → Router/Brain/Worker` = session token in Bearer header.
> `Router/Brain/Worker` = public-key verification only, zero secrets.

### AD-6: Shield Policy Store

Shield maintains per-project policies in its encrypted database.

#### Policy Structure
```json
{
  "project_id": "nszu",
  "project_secret": "<32 bytes base64>",
  "keypair": {
    "private_key_b64": "...",
    "public_key_b64": "...",
    "algorithm": "ed25519",
    "kid": "ed25519-001",
    "created_at": "2026-03-17T19:00:00Z"
  },
  "policy": {
    "permissions": [
      "tools:register", "tools:execute",
      "dispatch:execute", "dispatch:stream",
      "brain:read", "brain:write"
    ],
    "allowed_tenants": ["nszu"],
    "session_ttl": 3600,
    "max_ttl": 86400
  }
}
```

#### How Permissions Are Determined

**Step 1: Manifest-driven defaults.**
`shield keygen <project_id>` creates a policy with ALL common permissions:

| Service used | Default permissions derived |
|---|---|
| Router (tools) | `tools:register`, `tools:execute` |
| Router (graph) | `dispatch:execute`, `dispatch:stream` |
| Brain | `brain:read`, `brain:write` |
| Worker | `worker:submit`, `worker:status` |
| Commerce | `commerce:read`, `commerce:write` |

**Step 2: Admin customization (optional).**
```bash
shield keygen nszu                                # auto-generates both Ed25519 AND new HMAC secret
shield keygen nszu --secret <existing_secret>     # bind existing OpenSource HMAC secret to Enterprise policy
shield policy set nszu --ttl 28800                # override TTL (8h)
shield policy set nszu --deny brain:write         # restrict: brain read-only
shield policy set nszu --deny commerce:*          # no commerce access
shield policy set nszu --only tools:register,dispatch:execute  # whitelist
shield policy show nszu                           # view current policy
```

**Step 3: Request-time enforcement.**
`IssueSessionToken(project_id)` → Shield creates token with ONLY
policy-allowed permissions. Project CANNOT escalate.

#### Shield Storage

Shield's encrypted database (`SHIELD_DB_PATH`, default: `shield.db`):
- **Format:** SQLite + Fernet symmetric encryption (`cryptography`)
- **Master key:** `SHIELD_MASTER_KEY` env var (32 bytes base64)
- **Tables:**
  - `project_keys`: project_id, project_secret (HMAC), encrypted keypair, algorithm, kid, created_at
  - `project_policies`: project_id, permissions JSON, allowed_tenants JSON,
    session_ttl, max_ttl, updated_at
  - `revoked_tokens`: token_id, revoked_at, reason
  - `audit_log`: project_id, action, details, timestamp
- **Enterprise:** KMS-backed (SHIELD_MASTER_KEY from cloud KMS)

### AD-7: Key Flow — No Manual Key Management

**No public key in manifest. No private key in project `.env`.**
Shield is the PKI. Keys flow automatically.

#### HMAC Flow (Open Source)
```
1. Admin: python -m contextcore.cli.mint hmac → CU_PROJECT_SECRET
2. Add to project .env → done.
3. Project signs locally. Router reads secret from Redis.
```

#### Ed25519 Flow (Enterprise)
```
1. Admin: shield keygen nszu
   → keypair + policy stored in Shield DB (encrypted)
2. Admin: add CONTEXTSHIELD_GRPC_URL to project .env → done.
3. Project startup: SDK → Shield: IssueSessionToken → gets signed token
4. Router: → Shield: GetProjectPublicKey → stores pubkey in Redis
5. Everything automatic. No keys in env, no pubkeys in manifest.
```

### AD-8: Public Key Rotation (kid versioning)

When Shield rotates an Ed25519 key, Router automatically picks up the
new public key — zero downtime, zero manual steps.

**Flow:**
```
BEFORE ROTATION:
  Shield DB:    nszu → kid: ed25519-001, keypair_v1
  Redis:        nszu → public_key: v1, public_key_kid: ed25519-001
  Project:      session token signed with v1, kid: "nszu:ed25519-001"
  Router:       verifies with v1 ✅

ADMIN: shield rotate nszu
  Shield DB:    nszu → kid: ed25519-002, keypair_v2 (v1 archived)

BETWEEN (old session tokens still valid until TTL expiry):
  Project:      old token, kid: "nszu:ed25519-001"
  Router:       Redis has v1 → verifies ✅ (old key not compromised)

SESSION TOKEN REFRESHES (or project restart):
  Project → Shield: IssueSessionToken("nszu")
  Shield:  signs with v2 → kid: "nszu:ed25519-002"
  Project → Router: request with kid "nszu:ed25519-002"

ROUTER INTERCEPTOR:
  1. kid = "nszu:ed25519-002"
  2. Redis: stored kid = "ed25519-001" ← MISMATCH
  3. Ask Shield: GetProjectPublicKey("nszu") → public_key_v2, kid: "002"
  4. Update Redis: nszu → public_key: v2, kid: "ed25519-002"
  5. Verify with v2 → ✅

ALL SUBSEQUENT REQUESTS:
  Redis has v2 → verify instantly ✅
```

**Redis data structure with kid tracking:**
```json
{
  "project_id": "nszu",
  "owner_tenant": "nszu",
  "project_secret": "enc:...",
  "public_key_b64": "base64-pubkey...",
  "public_key_kid": "ed25519-001"
}
```

### AD-9: Bundle Hash Idempotency

SDK generates `sha256(bundle)` and includes in `RegisterManifest` payload.
Router's `_check_manifest_hash()` already implemented. If match → skip
re-registration. Near-instant reconnects after Router restart.

### AD-10: Core vs Shield — Final Boundary

| Concern | `contextcore` (Open Source) | `contextshield` (Enterprise) |
|---------|---------------------------|------------------------------|
| HMAC sign/verify (per-project) | ✅ (stdlib) | N/A |
| Ed25519 sign | ❌ | ✅ Shield signs session tokens |
| Ed25519 verify | ✅ All services via shared interceptor | ✅ Shield issues, all services verify |
| Key generation | ❌ | ✅ `shield keygen` |
| Key storage (HMAC) | Redis (optionally encrypted) | N/A |
| Key storage (Ed25519) | N/A | Shield DB (Fernet) |
| Permission control | Self-declared | ✅ Shield policy |
| Session tokens | ❌ | ✅ `IssueSessionToken` |
| Token revocation | ❌ | ✅ Blocklists |
| Key rotation (HMAC) | `mint rotate` | N/A |
| Key rotation (Ed25519) | N/A | ✅ `shield rotate` (+ kid auto-update) |
| KMS/HSM | ❌ | ✅ Cloud KMS |

**Zero crypto libraries in core. Zero crypto libraries in project.**

### AD-11: Restart Scenarios

**Router restart:** Redis has keys → SDK reconnect → hash check → instant.
**Project restart:** Bootstrap → SSH-pattern validates → session token refreshed.
**Both restart:** Redis alive → order doesn't matter.
**Multiple Routers:** Redis = shared state.

**Redis data loss (Open Source):** Projects must re-register. Redis AOF persistence
is **REQUIRED** in production to prevent binding loss. If Redis is cold, registration
works as initial bootstrap — same SSH-pattern trust on first registration.

**Redis data loss (Enterprise):** Router re-fetches public keys from Shield via
`GetProjectPublicKey`. No security impact — Shield DB is the authoritative store.

> **Design note: why Redis is the binding store in Open Source mode.**
> Adding a separate persistent store (SQLite/PostgreSQL) to Router would
> complicate multi-Router sync (each instance would need its own DB or a
> shared RDBMS dependency). The "first registration trust after data loss"
> scenario requires both Redis data loss AND an attacker with internal
> network access racing to register before the real project — an extremely
> unlikely combination in typical deployments where Router gRPC is not
> publicly exposed. For deployments that need stronger guarantees,
> Enterprise mode with Shield provides a dedicated authoritative key store.
> Redis AOF persistence eliminates this concern operationally.

### AD-12: Security Always Enforced — No Toggle

**Removed:** `SECURITY_ENFORCEMENT` env var, `EnforcementMode` enum,
`TokenValidationInterceptor` legacy class.

Security is **always enforced**. Every gRPC request must carry a signed token
(HMAC or Shield session token). Invalid or missing token → `PERMISSION_DENIED`.

There is no `off`, `warn`, or `enforce` mode. The only exception is
registration RPCs (AD-4) which bypass per-project verification for
first-time registration.

During migration from old God Key model:
1. Deploy new Router with per-project verification
2. Migrate projects one by one (`CU_PROJECT_SECRET` or Shield)
3. Each project works immediately after `.env` update
4. No grace period needed — old unsigned tokens will fail, but each
   project only needs to restart with the new signing config

### AD-13: Enterprise Session Tokens Are Platform-Wide

Shield-issued Ed25519 session tokens are valid across **all** direct
project-to-service gRPC boundaries, not only Router.

All services that accept project-originated calls must verify both:
- HMAC project tokens (Open Source mode)
- Shield-issued Ed25519 session tokens (Enterprise mode)

`ServicePermissionInterceptor` in `contextcore` handles both token families.
All services pass `shield_url` to the interceptor constructor when enterprise
mode is configured — Router, Brain, Worker, Commerce, Zero alike.

> **Design note:** Making Router the sole enterprise-aware gateway would create
> an artificial bottleneck and contradict the manifest architecture where
> `services.brain.enabled`, `services.worker.enabled` etc. are first-class
> service bindings. Projects must be able to call Brain/Worker directly with
> the same verified token model.

---

## 3. Implementation Plan — File-by-File

### Phase 1: Core — Remove Legacy, Auto-Detect, Composite Kid

#### 1.1 `services/contextcore/src/contextcore/signing.py`

**DELETE:** `UnsignedBackend` class.

**MODIFY `HmacBackend`:**
- `shared_secret` → `project_secret`, add `project_id`, composite kid.
- `sign()` produces composite kid: `{project_id}:{kid}.payload_b64.sig_b64`

**REPLACE `SigningBackend` protocol with `AuthBackend`:**

The old `SigningBackend` protocol (with `sign`/`verify`) assumed all backends
sign payloads locally. Enterprise mode doesn't — it uses pre-signed session
tokens from Shield. Instead of keeping a fake `sign()`, split into two
clean abstractions:

```python
@runtime_checkable
class AuthBackend(Protocol):
    """Primary protocol — how SDK attaches auth to gRPC calls.
    Both HMAC and Enterprise implement this."""

    def get_auth_metadata(self) -> list[tuple[str, str]]:
        """Return gRPC metadata for authenticating requests."""
        ...

    @property
    def project_id(self) -> str: ...

    @property
    def active_kid(self) -> str: ...
```

`HmacBackend` implements `AuthBackend` AND has `sign()`/`verify()`:
```python
class HmacBackend:
    """HMAC — signs locally, verifiable by Router."""
    def get_auth_metadata(self) -> list[tuple[str, str]]:
        token = self._build_context_token()
        signed = self.sign(serialize_token_bytes(token))
        return [("authorization", f"Bearer {signed.serialize()}")]

    def sign(self, payload: bytes) -> SignedPayload: ...
    def verify(self, token_str: str) -> bytes | None: ...
```

**ADD `SessionTokenBackend` (NEW):**
```python
class SessionTokenBackend:
    """Enterprise backend. Holds pre-signed session token from Shield.
    No local crypto. No sign(). No verify()."""

    def __init__(self, project_id: str, session_token: str, kid: str, expires_at: float, shield_url: str, hmac_backend: HmacBackend):
        self._project_id = project_id
        self._token = session_token
        self._kid = kid
        self._expires_at = expires_at
        self._shield_url = shield_url
        self._hmac_backend = hmac_backend

    def get_auth_metadata(self) -> list[tuple[str, str]]:
        """Return Shield's pre-signed session token. Lazy refresh if TTL < 5 min."""
        if time.time() > self._expires_at - 300:
            token, kid, expires_at = _request_session_token(self._project_id, self._shield_url, self._hmac_backend)
            self.update_token(token, kid, expires_at)
            
        return [("authorization", f"Bearer {self._token}")]

    def update_token(self, new_token: str, new_kid: str, expires_at: float) -> None:
        """Called by get_auth_metadata when token is lazily renewed."""
        self._token = new_token
        self._kid = new_kid
        self._expires_at = expires_at
```

**Router-side verification** does NOT use `AuthBackend` — it builds
its own `HmacBackend` or `Ed25519VerifyBackend` from Redis-stored keys.
SDK only needs `get_auth_metadata()` — that's the single protocol method.

**REWRITE `get_signing_backend()`:**
```python
def get_signing_backend(*, project_id, project_secret="", shield_url=""):
    if not project_secret:
        raise RuntimeError("CU_PROJECT_SECRET is required for both modes")
        
    if shield_url:
        # Enterprise Mode (Hybrid): Use HMAC secret to authenticate to Shield
        # Shield verifies secret, then issues an Ed25519-signed Session Token
        hmac_backend = HmacBackend(project_id, project_secret)
        token, kid, expires_at = _request_session_token(
            project_id, shield_url, auth_backend=hmac_backend
        )
        return SessionTokenBackend(project_id, token, kid, expires_at, shield_url, hmac_backend)
        
    # Open Source Mode: Use HMAC secret directly 
    return HmacBackend(project_id=project_id, project_secret=project_secret)
```

**ADD `_request_session_token()`:**
gRPC call to Shield `IssueSessionToken`. Called at startup and when token is nearing expiration.

#### 1.2 `services/contextcore/src/contextcore/config.py`

- DELETE: `SigningBackendType` enum.
- DELETE: `SharedSecurityConfig` signing fields (`enabled`, `signing_backend`,
  `shared_secret`, `signing_key_id`, `private_key_path`, `public_key_path`).
- DELETE: `SIGNING_BACKEND`, `SIGNING_SHARED_SECRET`, `SECURITY_ENABLED` loading.
- CHECK: keep `tenant_id` and non-signing fields if used elsewhere.

#### 1.3 `services/contextcore/src/contextcore/cli/mint.py`

**Complete rewrite:**
```
python -m contextcore.cli.mint hmac
python -m contextcore.cli.mint rotate <project_id> [--redis-url REDIS_URL]
```

#### 1.4 `services/contextcore/src/contextcore/__init__.py`

- Remove: `UnsignedBackend`, `SigningBackendType`, `SigningBackend` (protocol).
- Add: `AuthBackend`, `SessionTokenBackend`.

#### 1.5 `services/contextcore/src/contextcore/security/guard.py`

- Remove `SECURITY_ENABLED`, `security_enabled` field. Security always on.
- Remove `SecurityConfig` class if only used for `security_enabled` toggle.

#### 1.6 `services/contextcore/src/contextcore/security/interceptors.py`

- `ServicePermissionInterceptor`:
  - `shield_url: str | None` argument added to constructor.
  - Delete `EnforcementMode` enum entirely.
  - Delete `TokenValidationInterceptor` entirely.
  - Require composite kid: `{project_id}:{kid}`.
  - Load project key from Redis (via `discovery.py`).
  - Compare algorithm: `ed25519-session` vs `hmac-sha256`.
  - Mismatch kid: if `shield_url` set, call `_fetch_public_key_from_shield()`.
  All services (Router, Brain, Worker, Commerce, Zero) pass `shield_url`
  when enterprise mode is configured — they all verify both HMAC and
  Ed25519 session tokens via the same shared interceptor logic (AD-13).

---

### Phase 2: SDK Bootstrap — Session Token + Bundle Hash

```python
class ProjectBootstrapConfig:
    project_secret: str = ""   # CU_PROJECT_SECRET
    # shield_url already in service URLs
    def get_auth_backend(self) -> AuthBackend: ...
```

#### 2.2 `services/contextcore/src/contextcore/sdk/bootstrap.py`

**MODIFY `_do_register()`:**
Currently creates unsigned tokens. Fix: use auth backend.

```python
def _do_register(router_url, project_id, payload, *, backend: AuthBackend):
    # Both modes: backend.get_auth_metadata() returns ready metadata
    # HMAC: signs ContextToken locally → Bearer header
    # Enterprise: returns Shield's pre-signed session token → Bearer header
    metadata = backend.get_auth_metadata()
    
    # Mode-dependent secret inclusion:
    if isinstance(backend, HmacBackend):
        # Open Source: Router needs HMAC secret for token verification
        payload["project_secret"] = config.project_secret
    # Enterprise: DO NOT include project_secret in bundle.
    # Router will fetch Ed25519 public key from Shield via GetProjectPublicKey.
    # Bootstrap secret stays within project ↔ Shield trust boundary.
    
    # Include bundle hash for idempotency
    payload["bundle_hash"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()
```

- ADD Lazy Refresh in `SessionTokenBackend` (No daemon threads):
  - `get_auth_metadata()` checks `time.time() > self._expires_at - 300` (5 mins).
  - If nearing expiration, synchronously calls `_request_session_token(self._shield_url, self._hmac_backend)`.
  - Ensures fork-safety in multi-worker deployments (Gunicorn/Uvicorn).

#### 2.3 `services/contextcore/src/contextcore/token_utils.py`

**Explicit Split for Parsing vs Verification:**
- `parse_token_string()`: strictly for unsafe parsing. Does no crypto checks.
- Add `verify_token_string(token_str, verifier_backend)`: performs full cryptographic verification.
- Add `extract_and_verify_token_from_grpc_metadata(context, verifier_backend)`: replaces `extract_token_from_grpc_metadata` for all security decisions.

**Forbidden Usage:**
- Do not use `extract_token_from_grpc_metadata` or `parse_token_string` in `registration.py`, `guard.py`, or `interceptors.py`. They must use the `_verify_` variants.

**Other changes:**
- `create_grpc_metadata_with_token()`: add `backend` param.
- `create_http_headers_with_token()`: add `backend` param.
- `serialize_token()`: remove `_get_default_backend()`.
- `TokenMinter`: add `backend`.

#### 2.4 SDK clients (3 files + stream.py)

Add `backend` param. Enterprise: use `SessionTokenBackend`'s `get_auth_metadata()` directly.

---

### Phase 3: Router — Registry + Encrypted Redis + First-Registration Flow

#### 3.1 `services/contextcore/src/contextcore/discovery.py`

- ADD `_encrypt()` / `_decrypt()` with `REDIS_SECRET_KEY=false` support.
- EXTEND `register_project()`: `project_secret`, `public_key_b64`, `public_key_kid`.
- ADD `update_project_public_key()`: for kid rotation.
- ADD `get_project_key()`: returns decrypted key data.

#### 3.2 `services/contextrouter/.../registration.py`

- HMAC: pop `project_secret` from bundle → store in Redis for token verification.
- Enterprise: bundle does NOT contain `project_secret`.
  Router calls `GetProjectPublicKey()` from Shield → stores public key in Redis.
  If bundle unexpectedly contains `project_secret` in Enterprise mode → log warning, discard.

#### 3.3 Router helper: `_fetch_public_key_from_shield()`

```python
def _fetch_public_key_from_shield(project_id, shield_url) -> dict:
    """Returns {"public_key_b64": ..., "kid": ..., "algorithm": ...}"""
```

---

### Phase 4: Interceptor Per-Project Verification

#### 4.1 `services/contextcore/.../interceptors.py`

**Constructor receives `shield_url` from Router config:**
```python
class ServicePermissionInterceptor(grpc.aio.ServerInterceptor):
    def __init__(
        self,
        rpc_permission_map: dict[str, str],
        *,
        service_name: str = "Service",
        shield_url: str = "",  # Router passes CONTEXTSHIELD_GRPC_URL
        redis_url: str = "",   # For project key lookups
    ): ...
```

Registration RPCs (`_REGISTRATION_RPCS`): bypass per-project verification.
All other RPCs: composite kid → Redis lookup → project-specific backend.

**Token verification flow:**
```python
# 1. Extract token string from metadata
# 2. Split: kid.payload_b64.signature_b64
# 3. Parse kid: project_id:key_version
# 4. Redis: get_project_key(project_id) → {project_secret, public_key_b64, public_key_kid}
# 5. Build backend:
#    - kid starts with "hmac" → HmacBackend(project_secret)
#    - kid starts with "ed25519" → Ed25519VerifyBackend(public_key_b64)
# 6. backend.verify(token_str) → payload bytes → parse ContextToken
# 7. Check permissions + tenant isolation
```

**Kid version mismatch detection (Ed25519 only):**
```python
if key_version.startswith("ed25519") and stored_kid != key_version:
    if not self._shield_url:
        logger.error("Kid mismatch for %s but no Shield URL configured", project_id)
        # reject — cannot auto-update without Shield
    else:
        # Key was rotated — fetch new public key from Shield
        new_key = _fetch_public_key_from_shield(project_id, self._shield_url)
        update_project_public_key(project_id, new_key["public_key_b64"], key_version)
        public_key = new_key["public_key_b64"]
```

**`_build_backend()`:** HMAC or Ed25519 based on kid prefix.

---

### Phase 5: Shield — PKI, Policy Store, Session Tokens

#### 5.1 Shield Database (`contextshield/db/`)

SQLite + Fernet. Tables: `project_keys`, `project_policies`,
`revoked_tokens`, `audit_log`. (See AD-6 for schema.)

#### 5.2 Shield PolicyManager (`contextshield/policy/manager.py`)

DEFAULT_PERMISSIONS, create_project(), get_policy(), update_policy(),
deny_permission(), set_only_permissions().

#### 5.3 Shield gRPC Endpoints

**`IssueSessionToken(project_id) → session_token, kid, expires_at, permissions`**
**`GetProjectPublicKey(project_id) → public_key_b64, algorithm, kid`**
**`RotateProjectKey(project_id) → new_public_key_b64, kid`**

#### 5.4 Shield CLI

```bash
shield keygen <project_id> [--secret SECRET]  # generate keypair + default policy. Optionally bind existing HMAC secret
shield rotate <project_id>                    # rotate Ed25519 keypair (auto kid++)
shield policy show <project_id>               # view policy
shield policy set <project_id> --ttl N        # update TTL
shield policy set <project_id> --deny X       # deny permission
shield policy set <project_id> --only X,Y     # whitelist
shield revoke <project_id>                      # revoke all tokens for project
shield list-keys                              # list all projects
shield cleanup-keys --max-age 90d             # cleanup archived rotated keys
```

#### 5.5 Shield Ed25519Backend — add composite kid + project_id.

#### 5.6 Admin CLI (Option 1: gRPC Registration)

Added `contextcore.cli.admin sync-policy` tool. This runs on the infrastructure operator's machine or CI/CD, dynamically generating an admin token using `SHIELD_MASTER_KEY` and communicating directly with Shield over gRPC (`SyncProjectPolicy`). This replaces legacy Ansible `project-sync` tasks that relied on locally probing the Shield server's SQLite database via SSH.

---

### Phase 6: Infrastructure & Ansible

#### 6.1 Service Ansible templates — ALL 7 files

**`brain.env.j2` (L14-17):**
```diff
-SECURITY_ENABLED=true
-SIGNING_BACKEND={{ signing_backend | default('hmac') }}
-SIGNING_SHARED_SECRET={{ vault_signing_shared_secret | default('CHANGE_ME_IN_PRODUCTION') }}
+REDIS_SECRET_KEY={{ vault_redis_secret_key | default('false') }}
```

**`router.env.j2` (L34-37):**
```diff
-SECURITY_ENABLED=true
-SIGNING_BACKEND={{ signing_backend | default('hmac') }}
-SIGNING_SHARED_SECRET={{ vault_signing_shared_secret | default('CHANGE_ME_IN_PRODUCTION') }}
+REDIS_SECRET_KEY={{ vault_redis_secret_key | default('false') }}
```
Remove: `SECURITY_ENFORCEMENT` (security always enforced).
Keep: `CONTEXTSHIELD_GRPC_HOST`.

**`worker.env.j2` (L19-22):**
Same pattern as brain.

**`view.env.j2` (L24-27):**
Same pattern as brain.

**`shield.env.j2` (L13):**
```diff
-SECURITY_ENABLED=true
+SHIELD_MASTER_KEY={{ vault_shield_master_key }}
+SHIELD_DB_PATH={{ shield_db_path | default('/opt/contextshield/data/shield.db') }}
```
Remove: `SECURITY_ENFORCEMENT` (security always enforced).

**`zero.env.j2` (L18):**
```diff
-CONTEXTZERO_SECURITY_ENABLED=true
```

**`workshop.env.j2`:** CHECK for `SECURITY_ENABLED` refs.

#### 6.2 Project Ansible templates

**`cu-projects/nszu/deploy/ansible/roles/app/templates/env.j2`:**
ADD between L28 and L30:
```jinja2
# -- ContextUnity Security --------------------------------
CU_PROJECT_SECRET={{ vault_cu_project_secret }}
# Enterprise: use CONTEXTSHIELD_GRPC_URL instead of CU_PROJECT_SECRET
# CONTEXTSHIELD_GRPC_URL={{ contextshield_host | default('') }}:{{ service_ports.shield | default('50054') }}
```

#### 6.3 Ansible vault variables

**REMOVE:**
- `vault_signing_shared_secret` (all hosts)

**ADD:**
- `vault_redis_secret_key` (service hosts) — or `false` for dev
- `vault_shield_master_key` (shield host only)
- `vault_cu_project_secret` (each project host — unique per project!)

**CHECK:** group_vars and host_vars for legacy signing refs.

#### 6.4 Project `example.env` files

**`cu-projects/nszu/example.env`:**
ADD in `Security & GRPC` section (L41-44):
```
# -- ContextUnity Security ──────────────────────────────────
# Open Source: generate with `python -m contextcore.cli.mint hmac`
CU_PROJECT_SECRET=
# Enterprise: set Shield URL instead (no CU_PROJECT_SECRET needed)
# CONTEXTSHIELD_GRPC_URL=localhost:50054
```

**`cu-projects/contextpm/example.env`:**
ADD same block. REMOVE: `CONTEXTSHIELD_URL` (legacy naming).

---

### Phase 7: Project Migrations

#### 7.1 NSZU (`cu-projects/nszu`)

**`example.env`:** ADD `CU_PROJECT_SECRET`, docs for Enterprise.
**`src/chat/router_client.py`:** Update standalone clients to pass `backend=get_signing_backend(...)`.
**Bootstrap:** Uses `register_and_start()` (via manifest plan Phase 5) — already handles auth.
**Ansible `env.j2`:** ADD `CU_PROJECT_SECRET`.

#### 7.2 ContextPM (`cu-projects/contextpm`)

**`example.env`:** ADD `CU_PROJECT_SECRET`. REMOVE `CONTEXTSHIELD_URL`.
**Bootstrap:** Ensure it invokes `.sdk.bootstrap` methods correctly with `get_signing_backend()`.
**`src/contextplanesync/main.py`:** Update to pass `backend`.

#### 7.3 Traverse (`cu-projects/traverse`)

**Env changes:**
- ADD `CU_PROJECT_SECRET` to `.env` and `.env.example`
- ADD `CONTEXTSHIELD_GRPC_URL` (commented, for Enterprise)
- REMOVE any `SIGNING_SHARED_SECRET` or `CONTEXTUNITY_ROUTER_TOKEN` refs

**Bootstrap changes:**
- Commerce `pim/apps.py` calls `register_and_start()` at startup —
  update to use `get_signing_backend()` for signed token flow
- `src/mcp/stream_executor.py` — ensure BiDi stream auth uses new backend

**Direct service client changes:**
- Any direct Brain/Worker/Router calls from harvest/sync code → signed token
- `connectors/sync_products.py` → verify token propagation

**Ansible:** ADD `CU_PROJECT_SECRET` to `env.j2` template.

#### 7.4 PinkPony (`cu-projects/pinkpony`)

**Env changes:**
- ADD `CU_PROJECT_SECRET` to `.env.example`
- ADD `CONTEXTSHIELD_GRPC_URL` (commented)

**Bootstrap changes:**
- `src/pinkpony/core/router.py` — uses `get_signing_backend()` for registration
- `src/pinkpony/core/parallel_reporters.py` — deep Router internal imports
  (8 touchpoints); these don't directly affect security migration but will
  fail if interceptor starts rejecting unsigned traffic

**Note:** PinkPony's embedded Router pattern means security migration is
entangled with the broader service boundary migration (manifest plan Phase 6).
Security env changes are simple; the hard migration is structural.

#### 7.5 Tagrai (`cu-projects/tagrai`)

**Env changes:**
- ADD `CU_PROJECT_SECRET` to `.env`
- ADD `CONTEXTSHIELD_GRPC_URL` (commented)
- REMOVE all legacy `SIGNING_*` / `SECURITY_*` env vars

**Bootstrap changes:**
- `apps/api/src/main.py` — uses `Config.load()` and `set_core_config()`
  which embed Router internals directly; update to use `get_signing_backend()`
- All gRPC/service calls from 25+ files with `from contextrouter` imports
  technically go through the embedded Router in-process, so token signing
  is handled internally. But once Tagrai migrates to service-based Router
  (manifest plan Phase 6), every call will need signed tokens.

**Note:** Like PinkPony, Tagrai's security migration is simple for env/config
but structurally entangled with the embedded Router removal in the manifest plan.

#### 7.6 HTTP Token Propagation (all projects)

`create_http_headers_with_token()` currently uses `token.token_id` (L220-221
in `token_utils.py`), not the serialized signed token string. This must be
updated for projects that use HTTP between services:

```diff
-headers["Authorization"] = f"Bearer {token.token_id}"
-headers[HTTP_TOKEN_HEADER] = token.token_id
+token_str = serialize_token(token, backend=backend)
+headers["Authorization"] = f"Bearer {token_str}"
+headers[HTTP_TOKEN_HEADER] = token_str
```

**Files to check across all projects:**
- Django middleware that reads/writes auth tokens
- REST API clients calling ContextUnity services over HTTP
- Telegram bot webhooks → must propagate signed tokens to Router
- Django session-stored tokens → store serialized signed token string

---

### Phase 8: Tests

**Core:**
- `test_auto_detect_hmac`: CU_PROJECT_SECRET → HmacBackend.
- `test_auto_detect_shield`: CONTEXTSHIELD_GRPC_URL → SessionTokenBackend.
- `test_auto_detect_none`: Neither → RuntimeError.
- `test_hmac_per_project_isolation`: A signs → B verify → FAIL.
- `test_composite_kid_roundtrip`: Sign → extract kid → verify project_id.
- `test_session_token_backend`: Pre-signed token returned.
- `test_bundle_hash_idempotency`: Same hash → skip re-registration.
- `test_redis_encryption_false`: REDIS_SECRET_KEY=false → plaintext + WARNING.
- `test_redis_encryption_missing`: Not set → plaintext + WARNING.
- `test_redis_encryption_enabled`: Key set → encrypted, `enc:` prefix.
- `test_redis_encryption_long_value`: >32 byte value encrypts fully (counter mode).

**Router:**
- `test_first_registration_stores_key`.
- `test_ssh_pattern_binding`: Different key → REJECTED.
- `test_key_rotation_hmac`: `mint rotate` → re-register → OK.
- `test_cross_tenant_rejection`.
- `test_redis_encrypted_storage`.
- `test_router_fetches_pubkey_from_shield`.
- `test_kid_mismatch_auto_refresh`: Rotated key → Router auto-fetches new pubkey.

**Shield:**
- `test_issue_session_token`: Returns signed token with policy perms.
- `test_policy_permissions_enforced`: Token has ONLY policy perms.
- `test_policy_deny`: Denied perm absent from token.
- `test_get_project_public_key`.
- `test_rotate_project_key`: New kid, old invalid.
- `test_session_token_ttl`: Token expires after TTL.
- `test_audit_log`: All operations logged.

**Architecture conformance:**
- REMOVE tests for: `SIGNING_BACKEND`, `SECURITY_ENABLED`, `SECURITY_ENFORCEMENT`,
  `UnsignedBackend`, `EnforcementMode`, `TokenValidationInterceptor`.
- ADD: no `UnsignedBackend` imports anywhere in codebase.
- ADD: no `EnforcementMode` imports anywhere in codebase.
- ADD: no `SECURITY_ENFORCEMENT` env var in any Ansible template.

---

### Phase 9: Documentation Sweep

Every file below must be updated to reflect the new security model.

#### 9.1 Service fulldocs (3 files)

**`services/contextcore/contextcore-fulldoc.md`:**
- L62: `signing.py` description → remove `UnsignedBackend`, add `SessionTokenBackend`
- L300: backends list → remove `UnsignedBackend`, add session token model
- L303: `SIGNING_BACKEND=hmac` → `CU_PROJECT_SECRET`
- L310: example command → update signing backend env vars
- L479-480: env var table → remove `SECURITY_ENABLED`, `SIGNING_BACKEND`, add new vars
- L580: file summary → update `signing.py` description

**`services/contextshield/contextshield-fulldoc.md`:**
- L224: `CONTEXTSHIELD_SIGNING_BACKEND` → REMOVE
- ADD: PKI endpoints, policy store, session tokens, DB schema, CLI
- ADD: Explicit documentation for `IssueSessionToken` requiring `CU_PROJECT_SECRET` HMAC validation (Zero-Trust binding).

**`docs/contextunity-fulldoc.md`:**
- L1382: signing.py description → update
- L1610: `UnsignedBackend` → remove
- L1613: `SIGNING_BACKEND=hmac` → `CU_PROJECT_SECRET`
- L1775-1776: env table → replace `SECURITY_ENABLED`, `SIGNING_BACKEND`
- L1869: file table → update
- L3508: Shield env vars → update

#### 9.2 Website docs (Structural Rewrite)

**CRITICAL REQUIREMENT:** The entire website documentation (`docs/website/`) MUST be systematically
reviewed and **restructured** to reflect the new realities of the ContextUnity ecosystem. The 
previous model of "global security toggles" and "unsigned backends" is obsolete. The new 
documentation must prominently feature the **HMAC (Open Source) vs Enterprise (Shield)** 
dichotomy as the core architectural paradigm.

**`docs/website/src/content/docs/core/security.md`:**
- **COMPLETE REWRITE REQUIRED:** Restructure to explain the new dual-model security.
- L111: `UnsignedBackend` import → remove
- L129: backends table → rewrite (HMAC + Shield Session Token)
- ADD: auto-detect, `REDIS_SECRET_KEY` behavior (encrypted vs plaintext)
- ADD: Documentation on HMAC-backed Shield Authentication (Zero-Trust).
- ADD: Instructions on migrating from Open-Source (HMAC) to Enterprise (Shield) using `shield keygen <project_id> --secret <existing_secret>`.

**`docs/website/src/content/docs/core/security-scope.md`:**
- L16: shared secret description → per-project
- L23: "Router assumes any service possessing..." → per-project verification

**`docs/website/src/content/docs/core/configuration.md`:**
- L33: `SECURITY_ENABLED` → remove
- L34: `SIGNING_BACKEND` → remove
- L40: `SIGNING_SHARED_SECRET` → remove
- ADD: `CU_PROJECT_SECRET`, `REDIS_SECRET_KEY`, `CONTEXTSHIELD_GRPC_URL`

**`docs/website/src/content/docs/concepts/contexttoken.md`:**
- L143-146: backends table → rewrite (HMAC + Shield Session Token)
- L149: `SECURITY_ENABLED=false` → remove (security always on)
- REMOVE: any `SECURITY_ENFORCEMENT` refs

**`docs/website/src/content/docs/infra/deployment.md`:**
- L15: `SECURITY_ENABLED=false` → remove, explain dev vs prod
- L22: `SECURITY_ENABLED=true` → security always on, explain enforcement modes
- ADD: `REDIS_SECRET_KEY=false` for dev
- ADD: `CU_PROJECT_SECRET` for projects
- REMOVE: any `SECURITY_ENFORCEMENT` refs

#### 9.3 Service READMEs (2 files)

**`services/contextcore/README.md`:**
- L57: `signing.py` → update description (remove UnsignedBackend)

**`services/contextbrain/README.md`:**
- L241: `UnsignedBackend` → remove ref

**`services/contextshield/README.md`:**
- L175: `SECURITY_ENABLED` → remove
- L176: `SECURITY_SIGNING_BACKEND` → remove
- ADD: `SHIELD_MASTER_KEY`, `SHIELD_DB_PATH`, PKI endpoints

#### 9.4 Root AGENTS.md

**L79:** Remove `SIGNING_BACKEND` from managed settings list.
**L87-91 area:** Rewrite signing description:
```markdown
- **SigningBackend** — auto-detected from env:
  - `CU_PROJECT_SECRET` → HmacBackend (Open Source, stdlib)
  - `CONTEXTSHIELD_GRPC_URL` → Session Token (Enterprise, Shield-signed,
    permissions controlled by Shield policy)
- **Permissions:** Open Source = self-declared. Enterprise = Shield policy.
- Security always on. No `UnsignedBackend`. No `SIGNING_BACKEND`. No `SECURITY_ENFORCEMENT`.
```

#### 9.5 Agent skills (3 files)

**`.agent/skills/security_model/SKILL.md`:**
Full rewrite. New model: auto-detect, session tokens, policy, Redis encryption,
kid versioning, rotation, restart scenarios.

**`.agent/skills/new_project/SKILL.md`:**
Add bootstrap guides:

```markdown
## Security Setup

### HMAC (Open Source) — 2 steps:
1. `python -m contextcore.cli.mint hmac`
2. Add `CU_PROJECT_SECRET=<generated>` to .env

### Enterprise (Shield) — 2 steps:
1. `shield keygen <project_id>`
2. Add `CONTEXTSHIELD_GRPC_URL=<shield url>` to .env

### Development (no encryption):
Add `REDIS_SECRET_KEY=false` to service .env files.
```

**`.agent/skills/contextcore/SKILL.md`:**
Remove UnsignedBackend refs. Add SessionTokenBackend.

**`.agent/skills/service_contracts/SKILL.md`:**
Remove UnsignedBackend refs.

#### 9.6 Shield README & skill

ADD PKI, policy store, session tokens, CLI, DB schema, deployment.

#### 9.7 Related plans (cross-reference)

**`plans/shield/done/core_shield_split.md`:** Add cross-ref to this plan.
**`plans/shield/done/high_kms_hsm_signing_rotation.md` (L40):**
Note: `SIGNING_BACKEND=kms|local` superseded by Shield PKI.
**`plans/router/done/high_contextrouter_rag_security.md` (L75):**
Note: `CONTEXTROUTER_SIGNING_BACKEND=kms|local` superseded.

---

## 4. Removals Checklist

| What | Where | Action |
|------|-------|--------|
| `UnsignedBackend` class | `signing.py` | 🔴 DELETE |
| `SigningBackend` protocol | `signing.py` | 🔴 REPLACE with `AuthBackend` |
| `SigningBackendType` enum | `config.py` | 🔴 DELETE |
| `SharedSecurityConfig` signing fields | `config.py` | 🔴 DELETE |
| `SECURITY_ENABLED` | config, env, 6 Ansible j2, 5 website docs, 3 fulldocs, shield/brain README | 🔴 DELETE everywhere |
| `SIGNING_BACKEND` | config, env, 4 Ansible j2, 3 website docs, 3 fulldocs, root AGENTS.md | 🔴 DELETE everywhere |
| `SIGNING_SHARED_SECRET` | config, env, 4 Ansible j2, 3 website docs, 2 fulldocs | 🔴 DELETE everywhere |
| `CONTEXTUNITY_ROUTER_TOKEN` | cli/mint.py, docs | 🔴 DELETE |
| `_get_default_backend()` | token_utils.py | 🔴 DELETE |
| `_default_backend` cache | token_utils.py | 🔴 DELETE |
| `EnforcementMode.OFF` | interceptors.py | 🔴 DELETE |
| `EnforcementMode` enum (entire) | interceptors.py | 🔴 DELETE |
| `TokenValidationInterceptor` class | interceptors.py | 🔴 DELETE |
| `SECURITY_ENFORCEMENT` env var | all Ansible j2 files, interceptors.py, docs | 🔴 DELETE |
| `vault_signing_shared_secret` | Ansible vault | 🔴 DELETE |
| `CONTEXTSHIELD_URL` | contextpm example.env | 🔴 RENAME to CONTEXTSHIELD_GRPC_URL |

## 5. Additions Checklist

| What | Where |
|------|-------|
| `CU_PROJECT_SECRET` env var | projects, SDK, 2 example.env, 1 Ansible j2, docs |
| `REDIS_SECRET_KEY` env var (supports `false`) | 4 service Ansible j2, discovery.py, docs |
| `SHIELD_MASTER_KEY` env var | shield Ansible j2, shield service, docs |
| `SHIELD_DB_PATH` env var | shield Ansible j2, shield service |
| `AuthBackend` protocol (replaces `SigningBackend`) | signing.py |
| `SessionTokenBackend` class | signing.py (zero deps) |
| `get_auth_metadata()` on `AuthBackend` protocol | signing.py |
| `update_token()` on SessionTokenBackend | signing.py |
| `shield_url` param on interceptor constructor | interceptors.py |
| Composite kid format | signing.py, interceptors.py, docs |
| `_keystream()` counter-mode | discovery.py |
| `_encrypt()` / `_decrypt()` + false opt-out | discovery.py |
| `mint rotate` CLI | cli/mint.py |
| `get_project_key()` | discovery.py |
| `update_project_public_key()` + kid tracking | discovery.py |
| Bundle hash in SDK | bootstrap.py |
| `public_key_kid` field | Redis project data (discovery.py) |
| Kid mismatch → auto-fetch from Shield | interceptors.py |
| Shield `IssueSessionToken` | shield.proto, shield service |
| Shield `GetProjectPublicKey` | shield.proto, shield service |
| Shield `RotateProjectKey` | shield.proto, shield service |
| Shield `PolicyManager` | shield service |
| Shield CLI `keygen/rotate/policy/revoke/cleanup-keys` | shield cli |
| Shield DB (keys, policies, revoked, audit) | shield service |
| Bootstrap guides (HMAC + Enterprise) | new_project skill, security skill |

